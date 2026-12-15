"""Accès SQLite à l'historique des presets."""
from __future__ import annotations

import json
import sqlite3

from ..domain.history import Revision, same_content, snapshot_of
from .preset_repo import PresetRepository

MAX_REVISIONS = 50   # par preset ; les plus anciennes sont supprimées au-delà


def _revision(row: sqlite3.Row) -> Revision:
    return Revision(row["id"], row["preset_id"], row["revision"], row["reason"], row["created_at"],
                    json.loads(row["snapshot_json"]))


class RevisionRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def list(self, preset_id: int) -> list[Revision]:
        rows = self.conn.execute("SELECT * FROM preset_revisions WHERE preset_id = ? ORDER BY revision DESC",
                                 (preset_id,))
        return [_revision(r) for r in rows]

    def get(self, revision_id: int) -> Revision | None:
        row = self.conn.execute("SELECT * FROM preset_revisions WHERE id = ?", (revision_id,)).fetchone()
        return _revision(row) if row else None

    def latest(self, preset_id: int) -> Revision | None:
        row = self.conn.execute("SELECT * FROM preset_revisions WHERE preset_id = ? ORDER BY revision DESC LIMIT 1",
                                (preset_id,)).fetchone()
        return _revision(row) if row else None

    def ensure_baseline(self, preset_id: int, now: str) -> None:
        """Avant la première modification d'un preset créé avant l'historique : garder son état d'origine."""
        if self.latest(preset_id) is None:
            self.record(preset_id, "baseline", now)

    def record(self, preset_id: int, reason: str, now: str) -> Revision | None:
        """Enregistre l'état actuel du preset. Rien n'est créé si le contenu n'a pas changé."""
        preset = PresetRepository(self.conn).get(preset_id)
        if preset is None:
            return None
        snapshot = snapshot_of(preset)
        last = self.latest(preset_id)
        if last is not None and same_content(last.snapshot, snapshot):
            return None
        number = (last.revision if last else 0) + 1
        cur = self.conn.execute(
            "INSERT INTO preset_revisions(preset_id, revision, reason, snapshot_json, created_at) VALUES (?,?,?,?,?)",
            (preset_id, number, reason, json.dumps(snapshot, ensure_ascii=False), now))
        self.conn.execute(
            "DELETE FROM preset_revisions WHERE preset_id = ? AND revision <= ?", (preset_id, number - MAX_REVISIONS))
        return self.get(int(cur.lastrowid))
