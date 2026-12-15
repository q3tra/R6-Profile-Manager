"""Images d'opérateurs, d'armes, d'accessoires et de presets (aucune n'est embarquée)."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from ..domain.errors import NotFoundError
from ..infra.db import Database
from ..infra.image_store import ImageStore, SweepReport
from .preset_service import utc_now

IMAGE_KINDS = {"operator": "opérateur", "weapon": "arme", "preset": "preset", "attachment": "accessoire"}

_EXISTS = {
    "operator": "SELECT 1 FROM operators WHERE id = ?",
    "weapon": "SELECT 1 FROM weapons WHERE id = ?",
    "preset": "SELECT 1 FROM presets WHERE id = ? AND deleted_at IS NULL",
    "attachment": "SELECT 1 FROM attachments WHERE id = ?",
}


def _check_kind(kind: str) -> None:
    if kind not in IMAGE_KINDS:
        raise ValueError(f"type d'élément inconnu : {kind}")


class ImageService:
    def __init__(self, db: Database, store: ImageStore, clock: Callable[[], str] = utc_now) -> None:
        self.db = db
        self.store = store
        self.clock = clock

    def set_image(self, kind: str, entity_id: int, source: str | Path) -> str:
        """Vérifie et stocke l'image, puis l'associe à l'élément. L'ancienne est retirée au prochain nettoyage."""
        _check_kind(kind)
        self._require(kind, entity_id)            # avant le décodage : rien n'est écrit pour un élément absent
        sha = self.store.ingest(source)
        with self.db.connection() as conn:
            if conn.execute(_EXISTS[kind], (entity_id,)).fetchone() is None:
                raise NotFoundError(f"{IMAGE_KINDS[kind].capitalize()} introuvable.")
            conn.execute(
                "INSERT INTO entity_images(kind, entity_id, image_sha, updated_at) VALUES (?,?,?,?)"
                " ON CONFLICT(kind, entity_id) DO UPDATE SET image_sha = excluded.image_sha,"
                " updated_at = excluded.updated_at", (kind, entity_id, sha, self.clock()))
        return sha

    def remove_image(self, kind: str, entity_id: int) -> bool:
        _check_kind(kind)
        with self.db.connection() as conn:
            cur = conn.execute("DELETE FROM entity_images WHERE kind = ? AND entity_id = ?", (kind, entity_id))
            return cur.rowcount > 0

    def image_of(self, kind: str, entity_id: int) -> str | None:
        _check_kind(kind)
        with self.db.connection() as conn:
            row = conn.execute("SELECT image_sha FROM entity_images WHERE kind = ? AND entity_id = ?",
                               (kind, entity_id)).fetchone()
        return row[0] if row else None

    def images_of(self, kind: str) -> dict[int, str]:
        """Toutes les images d'un type en une requête (listes : pas une requête par ligne)."""
        _check_kind(kind)
        with self.db.connection() as conn:
            rows = conn.execute("SELECT entity_id, image_sha FROM entity_images WHERE kind = ?", (kind,))
            return {r[0]: r[1] for r in rows}

    def thumbnail(self, sha: str, size: int) -> Path | None:
        return self.store.thumbnail(sha, size)

    def cleanup_orphans(self) -> SweepReport:
        """Supprime du disque les images qu'aucun élément n'utilise plus (presets en corbeille compris)."""
        with self.db.connection() as conn:
            keep = {r[0] for r in conn.execute("SELECT DISTINCT image_sha FROM entity_images")}
        return self.store.sweep(keep)

    def _require(self, kind: str, entity_id: int) -> None:
        with self.db.connection() as conn:
            if conn.execute(_EXISTS[kind], (entity_id,)).fetchone() is None:
                raise NotFoundError(f"{IMAGE_KINDS[kind].capitalize()} introuvable.")
