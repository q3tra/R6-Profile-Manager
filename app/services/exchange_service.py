"""Import / export JSON des presets.

Format v2 (portable) : les presets référencent l'opérateur et l'arme par leur NOM
(et l'emplacement de l'arme), jamais par un identifiant SQLite local.
Chaque preset porte un uuid stable qui sert à détecter les doublons entre machines.

Format v3 : v2 + « favorite » (booléen) et « tags » (liste de textes). Un fichier v2 se lit
comme un v3 sans favori ni étiquette.

Format v1 (V0.2) : lu en compatibilité uniquement ; il contient des identifiants locaux
et n'est donc fiable que sur la base qui l'a produit.

L'import se fait en deux temps : analyze() ne modifie rien et produit un rapport,
apply() écrit le rapport en une seule transaction selon une stratégie explicite.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import tempfile
import uuid
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import Callable

from .. import __version__
from ..domain.errors import DomainError, ValidationError
from ..domain.models import Preset, PresetDraft
from ..domain.validation import normalize_draft
from ..infra.db import Database
from ..infra.diagnostics import measured
from ..repositories.catalog_repo import CatalogRepository
from ..repositories.preset_repo import PresetRepository
from ..repositories.revision_repo import RevisionRepository
from .preset_service import check_attachments, check_references, utc_now

log = logging.getLogger(__name__)

FORMAT_ID = "r6pm-presets"
CURRENT_SCHEMA = 3
SUPPORTED_SCHEMAS = (1, 2, 3)
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_PRESETS = 5000
_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


class ExchangeError(DomainError):
    pass


class ImportStrategy(Enum):
    ADD = "add"          # ajoute une copie, même si le preset existe déjà
    REPLACE = "replace"  # remplace le preset existant
    SKIP = "skip"        # garde le preset existant


@dataclass(frozen=True)
class ImportIssue:
    index: int
    message: str


@dataclass(frozen=True)
class ImportCandidate:
    index: int
    draft: PresetDraft
    uuid: str | None
    created_at: str | None
    updated_at: str | None
    conflict_id: int | None = None
    conflict_reason: str | None = None
    is_favorite: bool = False


@dataclass
class ImportReport:
    schema_version: int
    total: int
    candidates: list[ImportCandidate] = field(default_factory=list)
    issues: list[ImportIssue] = field(default_factory=list)

    @property
    def conflicts(self) -> list[ImportCandidate]:
        return [c for c in self.candidates if c.conflict_id is not None]

    @property
    def new_count(self) -> int:
        return len(self.candidates) - len(self.conflicts)

    @property
    def uses_local_ids(self) -> bool:
        return self.schema_version == 1


@dataclass(frozen=True)
class ImportResult:
    added: int
    replaced: int
    skipped: int


@dataclass(frozen=True)
class ExportResult:
    exported: int
    skipped_invalid: int


class _EntryError(Exception):
    pass


def _text(item: dict, key: str, required: bool = False) -> str:
    value = item.get(key)
    if value is None:
        if required:
            raise _EntryError(f"champ « {key} » manquant")
        return ""
    if not isinstance(value, str):
        raise _EntryError(f"champ « {key} » : texte attendu")
    return value


def _int_id(item: dict, key: str) -> int:
    value = item.get(key)
    if value is None:
        raise _EntryError(f"champ « {key} » manquant ou vide")
    if isinstance(value, bool) or not isinstance(value, int):
        raise _EntryError(f"champ « {key} » : entier attendu")
    return value


def _timestamp(item: dict, key: str) -> str | None:
    value = item.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not _TIMESTAMP.match(value):
        raise _EntryError(f"champ « {key} » : date ISO 8601 UTC attendue (AAAA-MM-JJTHH:MM:SSZ)")
    return value


def _bool(item: dict, key: str) -> bool:
    value = item.get(key, False)
    if not isinstance(value, bool):
        raise _EntryError(f"champ « {key} » : true ou false attendu")
    return value


def _tag_list(item: dict) -> tuple[str, ...]:
    value = item.get("tags", [])
    if not isinstance(value, list) or not all(isinstance(t, str) for t in value):
        raise _EntryError("champ « tags » : liste de textes attendue")
    return tuple(value)   # validées ensuite par normalize_draft (longueur, nombre, doublons)


def _uuid(item: dict) -> str | None:
    value = item.get("uuid")
    if value is None:
        return None
    if not isinstance(value, str):
        raise _EntryError("champ « uuid » : texte attendu")
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise _EntryError("champ « uuid » invalide") from None


class ExchangeService:
    def __init__(self, db: Database, clock: Callable[[], str] = utc_now) -> None:
        self.db = db
        self.clock = clock

    # --- Export -----------------------------------------------------------------------------

    @measured("presets.export")
    def export(self, path: Path | str, preset_ids: list[int] | None = None) -> ExportResult:
        with self.db.connection() as conn:
            repo = PresetRepository(conn)
            presets = repo.get_many(preset_ids) if preset_ids is not None else repo.all()
        valid = [p for p in presets if p.reference_ok]
        payload = {
            "format": FORMAT_ID,
            "schema_version": CURRENT_SCHEMA,
            "app_version": __version__,
            "exported_at": self.clock(),
            "presets": [self._serialize(p) for p in valid],
        }
        self._write_atomic(Path(path), json.dumps(payload, ensure_ascii=False, indent=2))
        log.info("Export de presets : %s écrit(s), %s ignoré(s) car invalides", len(valid),
                 len(presets) - len(valid))
        return ExportResult(len(valid), len(presets) - len(valid))

    @staticmethod
    def _serialize(p: Preset) -> dict:
        return {
            "uuid": p.uuid,
            "name": p.name,
            "operator": {"name": p.operator_name, "side": p.operator_side},
            "weapon": {"name": p.weapon_name, "slot": p.weapon_slot},
            "attachments": {"optic": p.optic, "barrel": p.barrel, "grip": p.grip, "underbarrel": p.underbarrel},
            "notes": p.notes,
            "favorite": p.is_favorite,
            "tags": list(p.tags),
            "created_at": p.created_at,
            "updated_at": p.updated_at,
        }

    @staticmethod
    def _write_atomic(path: Path, text: str) -> None:
        try:
            fd, tmp = tempfile.mkstemp(prefix=".r6pm-", suffix=".tmp", dir=path.parent)
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
            os.replace(tmp, path)
        except OSError as exc:
            raise ExchangeError(f"Écriture impossible : {exc.strerror or exc}") from exc

    # --- Import : analyse -------------------------------------------------------------------

    @measured("presets.analyse_import")
    def analyze(self, path: Path | str) -> ImportReport:
        payload = self._load(Path(path))
        version = payload.get("schema_version")
        if isinstance(version, bool) or version not in SUPPORTED_SCHEMAS:
            raise ExchangeError(f"Version de schéma non prise en charge : {version!r} (attendu : 1, 2 ou 3).")
        if version >= 2 and payload.get("format") != FORMAT_ID:
            raise ExchangeError("Ce fichier n'est pas un export R6 Profile Manager.")
        items = payload.get("presets")
        if not isinstance(items, list):
            raise ExchangeError("Le champ « presets » doit être une liste.")
        if len(items) > MAX_PRESETS:
            raise ExchangeError(f"Trop de presets dans le fichier ({len(items)}, maximum {MAX_PRESETS}).")

        report = ImportReport(schema_version=version, total=len(items))
        seen_uuids: set[str] = set()
        with self.db.connection() as conn:
            for index, item in enumerate(items, start=1):
                try:
                    if not isinstance(item, dict):
                        raise _EntryError("objet attendu")
                    if version == 1:
                        candidate = self._parse_v1(conn, index, item)
                    else:
                        candidate = self._parse_v2(conn, index, item, with_extras=version >= 3)
                    if candidate.uuid is not None:
                        if candidate.uuid in seen_uuids:
                            raise _EntryError("uuid présent plusieurs fois dans le fichier")
                        seen_uuids.add(candidate.uuid)
                    report.candidates.append(self._with_conflict(conn, candidate))
                except _EntryError as exc:
                    report.issues.append(ImportIssue(index, str(exc)))
                except ValidationError as exc:
                    report.issues.append(ImportIssue(index, " ".join(exc.messages)))
        return report

    @staticmethod
    def _load(path: Path) -> dict:
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise ExchangeError(f"Lecture impossible : {exc.strerror or exc}") from exc
        if size > MAX_FILE_BYTES:
            raise ExchangeError(f"Fichier trop volumineux ({size // 1024} Ko, maximum {MAX_FILE_BYTES // 1024} Ko).")
        try:
            text = path.read_bytes().decode("utf-8-sig")
        except OSError as exc:
            raise ExchangeError(f"Lecture impossible : {exc.strerror or exc}") from exc
        except UnicodeDecodeError:
            raise ExchangeError("Le fichier n'est pas encodé en UTF-8.") from None
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ExchangeError(f"JSON invalide (ligne {exc.lineno}, colonne {exc.colno}).") from None
        if not isinstance(payload, dict):
            raise ExchangeError("Structure inattendue : un objet JSON est attendu à la racine.")
        return payload

    def _parse_v2(self, conn: sqlite3.Connection, index: int, item: dict, with_extras: bool = False
                  ) -> ImportCandidate:
        catalog = CatalogRepository(conn)
        op_data, weapon_data = item.get("operator"), item.get("weapon")
        if not isinstance(op_data, dict) or not isinstance(weapon_data, dict):
            raise _EntryError("champs « operator » et « weapon » obligatoires")
        op_name = _text(op_data, "name", required=True)
        operator = catalog.find_operator(op_name)
        if operator is None:
            raise _EntryError(f"opérateur inconnu dans le catalogue local : {op_name}")
        side = _text(op_data, "side")
        if side and side != operator.side:
            raise _EntryError(f"côté incohérent pour {operator.name} ({side} au lieu de {operator.side})")
        weapon_name = _text(weapon_data, "name", required=True)
        slot = _text(weapon_data, "slot", required=True)
        weapon = catalog.find_weapon(weapon_name, slot)
        if weapon is None:
            raise _EntryError(f"arme inconnue dans le catalogue local : {weapon_name} ({slot})")
        attachments = item.get("attachments", {})
        if not isinstance(attachments, dict):
            raise _EntryError("champ « attachments » : objet attendu")
        draft = PresetDraft(
            name=_text(item, "name", required=True), operator_id=operator.id, weapon_id=weapon.id,
            optic=_text(attachments, "optic"), barrel=_text(attachments, "barrel"),
            grip=_text(attachments, "grip"), notes=_text(item, "notes"),
            underbarrel=_text(attachments, "underbarrel"),  # absent des exports 0.2.1 : facultatif
            tags=_tag_list(item) if with_extras else (),
        )
        favorite = _bool(item, "favorite") if with_extras else False
        return replace(self._candidate(conn, index, draft, _uuid(item), _timestamp(item, "created_at"),
                                       _timestamp(item, "updated_at")), is_favorite=favorite)

    def _parse_v1(self, conn: sqlite3.Connection, index: int, item: dict) -> ImportCandidate:
        draft = PresetDraft(
            name=_text(item, "name", required=True), operator_id=_int_id(item, "operator_id"),
            weapon_id=_int_id(item, "weapon_id"), optic=_text(item, "optic"), barrel=_text(item, "barrel"),
            grip=_text(item, "grip"), notes=_text(item, "notes"),
        )
        return self._candidate(conn, index, draft, None, None, None)

    @staticmethod
    def _candidate(conn, index, draft, preset_uuid, created, updated) -> ImportCandidate:
        clean = normalize_draft(draft)
        check_references(conn, clean)
        check_attachments(conn, clean)
        return ImportCandidate(index, clean, preset_uuid, created, updated)

    @staticmethod
    def _with_conflict(conn: sqlite3.Connection, c: ImportCandidate) -> ImportCandidate:
        repo = PresetRepository(conn)
        existing = repo.get_by_uuid(c.uuid) if c.uuid else None
        if existing:
            where = "de la corbeille" if existing.deleted_at else "existant"
            return replace(c, conflict_id=existing.id, conflict_reason=f"même identifiant qu'un preset {where}")
        same = repo.find_same_content(c.draft)
        if same is not None:
            return replace(c, conflict_id=same, conflict_reason="contenu identique à un preset existant")
        return c

    # --- Import : écriture ------------------------------------------------------------------

    @measured("presets.import")
    def apply(self, report: ImportReport, strategy: ImportStrategy) -> ImportResult:
        added = replaced = skipped = 0
        now = self.clock()
        with self.db.connection() as conn:
            repo = PresetRepository(conn)
            revisions = RevisionRepository(conn)
            for c in report.candidates:
                check_references(conn, c.draft)  # le catalogue a pu changer depuis l'analyse
                check_attachments(conn, c.draft)
                if c.conflict_id is not None and strategy is ImportStrategy.SKIP:
                    skipped += 1
                    continue
                if c.conflict_id is not None and strategy is ImportStrategy.REPLACE:
                    repo.restore_from_trash(c.conflict_id)   # remplacer un preset de la corbeille le récupère
                    revisions.ensure_baseline(c.conflict_id, now)
                    if repo.update(c.conflict_id, c.draft, now):
                        if report.schema_version >= 3:   # un fichier v2 ne dit rien du favori : on le garde
                            repo.set_favorite(c.conflict_id, c.is_favorite)
                        revisions.record(c.conflict_id, "replace", now)
                        replaced += 1
                        continue
                preset_uuid = c.uuid if c.uuid and repo.get_by_uuid(c.uuid) is None else str(uuid.uuid4())
                new_id = repo.insert(preset_uuid, c.draft, c.created_at or now, c.updated_at or now, c.is_favorite)
                revisions.record(new_id, "import", now)
                added += 1
        log.info("Import de presets (schéma v%s, %s) : %s ajouté(s), %s remplacé(s), %s ignoré(s), "
                 "%s entrée(s) invalide(s)", report.schema_version, strategy.name.lower(), added, replaced,
                 skipped, len(report.issues))
        return ImportResult(added, replaced, skipped)
