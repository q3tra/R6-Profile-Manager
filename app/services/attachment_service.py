"""Accessoires : suggestions par opérateur + arme, gestion des compatibilités validées par l'utilisateur."""
from __future__ import annotations

from ..domain.models import ATTACHMENT_CATEGORIES, CompatibleAttachment, PresetDraft
from ..infra.db import Database, fold
from ..repositories.attachment_repo import AttachmentRepository
from ..repositories.preset_repo import PresetRepository
from .preset_service import attachment_problems


class AttachmentService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def suggestions(self, operator_id: int | None, weapon_id: int | None) -> dict[str, list[CompatibleAttachment]]:
        """Accessoires connus par catégorie. Si le catalogue sourcé donne une liste, seule celle-ci est
        proposée pour la catégorie ; sinon les accessoires validés par l'utilisateur."""
        result: dict[str, list[CompatibleAttachment]] = {c: [] for c in ATTACHMENT_CATEGORIES}
        if operator_id is None or weapon_id is None:
            return result
        with self.db.connection() as conn:
            items = AttachmentRepository(conn).compatible(operator_id, weapon_id)
        for category in ATTACHMENT_CATEGORIES:
            in_cat = [a for a in items if a.category == category]
            sourced = [a for a in in_cat if a.origin == "catalog"]
            result[category] = sourced or in_cat
        return result

    def problems(self, draft: PresetDraft) -> list[str]:
        """Accessoires d'un preset que le catalogue sourcé déclare incompatibles (ex. après une mise à jour)."""
        with self.db.connection() as conn:
            return attachment_problems(conn, draft)

    def forget(self, operator_id: int, weapon_id: int, attachment_id: int) -> bool:
        with self.db.connection() as conn:
            return AttachmentRepository(conn).forget_user(operator_id, weapon_id, attachment_id)

    def by_link(self) -> dict[tuple[int, int], list[CompatibleAttachment]]:
        with self.db.connection() as conn:
            return AttachmentRepository(conn).all_links_with_attachments()

    def all_attachments(self) -> list[tuple[int, str, str]]:
        with self.db.connection() as conn:
            return AttachmentRepository(conn).all_attachments()

    def filter_names(self) -> list[str]:
        """Noms proposés dans le filtre de la bibliothèque : accessoires utilisés ou connus, sans doublon."""
        with self.db.connection() as conn:
            names = PresetRepository(conn).attachment_names_in_use() + AttachmentRepository(conn).known_names()
        unique: dict[str, str] = {}
        for name in names:
            unique.setdefault(fold(name), name)
        return sorted(unique.values(), key=fold)
