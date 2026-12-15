"""Règles métier des presets."""
from __future__ import annotations

import re
import sqlite3
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Callable

from ..domain.errors import NotFoundError, ValidationError
from ..domain.history import Revision, draft_from_snapshot
from ..domain.models import ATTACHMENT_CATEGORIES, Preset, PresetDraft, PresetFilter
from ..domain.validation import NAME_MAX, normalize_draft
from ..infra.db import Database, fold
from ..infra.diagnostics import measured
from ..repositories.attachment_repo import AttachmentRepository
from ..repositories.catalog_repo import CatalogRepository
from ..repositories.preset_repo import PresetRepository
from ..repositories.revision_repo import RevisionRepository

_COPY_SUFFIX = re.compile(r" \(copie(?: \d+)?\)$")
_ISO = "%Y-%m-%dT%H:%M:%SZ"
TRASH_RETENTION_DAYS = 30


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime(_ISO)


def check_references(conn: sqlite3.Connection, draft: PresetDraft) -> None:
    """Vérifie que l'opérateur et l'arme existent et que l'arme est associée à l'opérateur."""
    catalog = CatalogRepository(conn)
    operator = catalog.get_operator(draft.operator_id) if draft.operator_id is not None else None
    weapon = catalog.get_weapon(draft.weapon_id) if draft.weapon_id is not None else None
    errors = []
    if operator is None:
        errors.append("Opérateur introuvable dans le catalogue.")
    if weapon is None:
        errors.append("Arme introuvable dans le catalogue.")
    if operator and weapon and not catalog.is_linked(operator.id, weapon.id):
        errors.append(f"L'arme {weapon.name} n'est pas associée à {operator.name} dans le catalogue.")
    if errors:
        raise ValidationError(errors)


def attachment_problems(conn: sqlite3.Connection, draft: PresetDraft) -> list[str]:
    """Quand le catalogue donne une liste d'accessoires VÉRIFIÉE (deux sources) pour une catégorie, elle fait foi.
    Une liste « à vérifier » (une seule source, peut-être en retard sur le jeu) n'est qu'une suggestion : elle
    ne bloque rien. Sans liste, la saisie reste libre : aucune compatibilité n'est supposée."""
    if draft.operator_id is None or draft.weapon_id is None:
        return []
    sourced = AttachmentRepository(conn).catalog_names(draft.operator_id, draft.weapon_id, verified_only=True)
    problems = []
    for category, label in ATTACHMENT_CATEGORIES.items():
        value = draft.attachment(category)
        known = {name for cat, name in sourced if cat == category}
        if value and known and fold(value) not in known:
            problems.append(f"{label} : « {value} » n'est pas compatible avec cette arme pour cet opérateur "
                            "selon le catalogue.")
    return problems


def check_attachments(conn: sqlite3.Connection, draft: PresetDraft) -> None:
    problems = attachment_problems(conn, draft)
    if problems:
        raise ValidationError(problems)


def remember_attachments(conn: sqlite3.Connection, draft: PresetDraft, now: str) -> int:
    repo = AttachmentRepository(conn)
    return sum(repo.remember(draft.operator_id, draft.weapon_id, category, draft.attachment(category), now)
               for category in ATTACHMENT_CATEGORIES if draft.attachment(category))


def copy_name(base: str, existing: set[str]) -> str:
    root = _COPY_SUFFIX.sub("", base)
    n = 1
    while True:
        suffix = " (copie)" if n == 1 else f" (copie {n})"
        candidate = root[: NAME_MAX - len(suffix)] + suffix
        if candidate not in existing:
            return candidate
        n += 1


class PresetService:
    def __init__(self, db: Database, clock: Callable[[], str] = utc_now) -> None:
        self.db = db
        self.clock = clock

    def get(self, preset_id: int) -> Preset:
        with self.db.connection() as conn:
            preset = PresetRepository(conn).get(preset_id)
        if preset is None:
            raise NotFoundError(f"Preset {preset_id} introuvable.")
        return preset

    @measured("presets.recherche")
    def search(self, flt: PresetFilter = PresetFilter()) -> list[Preset]:
        with self.db.connection() as conn:
            return PresetRepository(conn).search(flt)

    def count(self) -> int:
        with self.db.connection() as conn:
            return PresetRepository(conn).count()

    def create(self, draft: PresetDraft, remember: bool = False) -> int:
        """remember=True : l'utilisateur confirme que ces accessoires existent pour cet opérateur + arme."""
        clean = normalize_draft(draft)
        now = self.clock()
        with self.db.connection() as conn:
            check_references(conn, clean)
            check_attachments(conn, clean)
            preset_id = PresetRepository(conn).insert(str(uuid.uuid4()), clean, now, now)
            RevisionRepository(conn).record(preset_id, "create", now)
            if remember:
                remember_attachments(conn, clean, now)
            return preset_id

    def update(self, preset_id: int, draft: PresetDraft, remember: bool = False) -> None:
        clean = normalize_draft(draft)
        now = self.clock()
        with self.db.connection() as conn:
            check_references(conn, clean)
            check_attachments(conn, clean)
            self._write_update(conn, preset_id, clean, now, "update")
            if remember:
                remember_attachments(conn, clean, now)

    @staticmethod
    def _write_update(conn: sqlite3.Connection, preset_id: int, clean: PresetDraft, now: str, reason: str) -> None:
        revisions = RevisionRepository(conn)
        revisions.ensure_baseline(preset_id, now)
        if not PresetRepository(conn).update(preset_id, clean, now):
            raise NotFoundError(f"Preset {preset_id} introuvable : il a peut-être été supprimé.")
        revisions.record(preset_id, reason, now)

    def duplicate(self, preset_id: int) -> int:
        now = self.clock()
        with self.db.connection() as conn:
            repo = PresetRepository(conn)
            source = repo.get(preset_id)
            if source is None or source.deleted_at is not None:
                raise NotFoundError(f"Preset {preset_id} introuvable.")
            draft = source.to_draft()
            draft = replace(draft, name=copy_name(draft.name, repo.names()))
            new_id = repo.insert(str(uuid.uuid4()), draft, now, now)
            RevisionRepository(conn).record(new_id, "duplicate", now)
            return new_id

    # --- Historique --------------------------------------------------------------------------

    def history(self, preset_id: int) -> list[Revision]:
        """Versions du preset, la plus récente en premier."""
        with self.db.connection() as conn:
            return RevisionRepository(conn).list(preset_id)

    def restore_revision(self, preset_id: int, revision_id: int) -> None:
        """Remet le contenu d'une ancienne version. Crée elle-même une nouvelle version : rien n'est perdu."""
        now = self.clock()
        with self.db.connection() as conn:
            revision = RevisionRepository(conn).get(revision_id)
            if revision is None or revision.preset_id != preset_id:
                raise NotFoundError("Cette version n'existe plus.")
            clean = normalize_draft(draft_from_snapshot(revision.snapshot))
            check_references(conn, clean)
            check_attachments(conn, clean)
            self._write_update(conn, preset_id, clean, now, "restore")

    # --- Corbeille ---------------------------------------------------------------------------

    def trashed(self) -> list[Preset]:
        with self.db.connection() as conn:
            return PresetRepository(conn).trashed()

    def count_trashed(self) -> int:
        with self.db.connection() as conn:
            return PresetRepository(conn).count_trashed()

    def restore_from_trash(self, preset_id: int) -> None:
        with self.db.connection() as conn:
            if not PresetRepository(conn).restore_from_trash(preset_id):
                raise NotFoundError(f"Preset {preset_id} absent de la corbeille.")

    def purge(self, preset_id: int) -> None:
        with self.db.connection() as conn:
            if not PresetRepository(conn).purge(preset_id):
                raise NotFoundError(f"Preset {preset_id} absent de la corbeille.")

    def empty_trash(self) -> int:
        with self.db.connection() as conn:
            return PresetRepository(conn).purge_trashed_before(None)

    def purge_expired(self, days: int = TRASH_RETENTION_DAYS) -> int:
        """Supprime définitivement ce qui est dans la corbeille depuis plus de `days` jours."""
        cutoff = datetime.strptime(self.clock(), _ISO) - timedelta(days=days)
        with self.db.connection() as conn:
            return PresetRepository(conn).purge_trashed_before(cutoff.strftime(_ISO))

    def set_favorite(self, preset_id: int, value: bool) -> None:
        with self.db.connection() as conn:
            if not PresetRepository(conn).set_favorite(preset_id, value):
                raise NotFoundError(f"Preset {preset_id} introuvable.")

    def tags(self) -> list[tuple[str, int]]:
        """Étiquettes utilisées, avec le nombre de presets qui les portent."""
        with self.db.connection() as conn:
            return PresetRepository(conn).tag_counts()

    def delete(self, preset_id: int) -> None:
        """Met le preset à la corbeille ; il est récupérable pendant TRASH_RETENTION_DAYS jours."""
        with self.db.connection() as conn:
            if not PresetRepository(conn).move_to_trash(preset_id, self.clock()):
                raise NotFoundError(f"Preset {preset_id} introuvable.")
