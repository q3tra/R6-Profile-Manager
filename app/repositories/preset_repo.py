"""Accès SQLite aux presets."""
from __future__ import annotations

import sqlite3

from ..domain.models import Preset, PresetDraft, PresetFilter
from ..infra.db import fold

_TAG_SEPARATOR = "\x1f"
_SELECT = """
    SELECT p.*, o.name AS operator_name, o.side AS operator_side,
           w.name AS weapon_name, w.slot AS weapon_slot,
           CASE WHEN ow.operator_id IS NULL THEN 0 ELSE 1 END AS reference_ok,
           (SELECT group_concat(t.name, char(31)) FROM preset_tags pt JOIN tags t ON t.id = pt.tag_id
            WHERE pt.preset_id = p.id) AS tag_list
    FROM presets p
    LEFT JOIN operators o ON o.id = p.operator_id
    LEFT JOIN weapons w ON w.id = p.weapon_id
    LEFT JOIN operator_weapons ow ON ow.operator_id = p.operator_id AND ow.weapon_id = p.weapon_id
"""


def escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _preset(row: sqlite3.Row) -> Preset:
    return Preset(
        id=row["id"], uuid=row["uuid"], name=row["name"],
        operator_id=row["operator_id"], operator_name=row["operator_name"], operator_side=row["operator_side"],
        weapon_id=row["weapon_id"], weapon_name=row["weapon_name"], weapon_slot=row["weapon_slot"],
        optic=row["optic"], barrel=row["barrel"], grip=row["grip"], notes=row["notes"],
        created_at=row["created_at"], updated_at=row["updated_at"], reference_ok=bool(row["reference_ok"]),
        underbarrel=row["underbarrel"], is_favorite=bool(row["is_favorite"]), deleted_at=row["deleted_at"],
        tags=tuple(sorted(row["tag_list"].split(_TAG_SEPARATOR), key=fold)) if row["tag_list"] else (),
    )


_ORDER_BY = {
    "recent": "p.updated_at DESC, p.id DESC",
    "name": "pm_fold(p.name), p.id",
    "operator": "o.name IS NULL, pm_fold(o.name), pm_fold(w.name), pm_fold(p.name), p.id",
}


class PresetRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # Un preset dans la corbeille (deleted_at renseigné) n'apparaît ni dans les listes, ni dans les
    # comptes, ni dans les exports ; il reste lisible par get() pour être restauré.

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM presets WHERE deleted_at IS NULL").fetchone()[0]

    def get(self, preset_id: int) -> Preset | None:
        row = self.conn.execute(_SELECT + " WHERE p.id = ?", (preset_id,)).fetchone()
        return _preset(row) if row else None

    def get_by_uuid(self, preset_uuid: str) -> Preset | None:
        row = self.conn.execute(_SELECT + " WHERE p.uuid = ?", (preset_uuid,)).fetchone()
        return _preset(row) if row else None

    def all(self) -> list[Preset]:
        return [_preset(r) for r in self.conn.execute(_SELECT + " WHERE p.deleted_at IS NULL ORDER BY p.id")]

    def get_many(self, ids: list[int]) -> list[Preset]:
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        rows = self.conn.execute(_SELECT + f" WHERE p.id IN ({marks}) AND p.deleted_at IS NULL ORDER BY p.id", ids)
        return [_preset(r) for r in rows]

    def count_trashed(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM presets WHERE deleted_at IS NOT NULL").fetchone()[0]

    def trashed(self) -> list[Preset]:
        return [_preset(r) for r in self.conn.execute(
            _SELECT + " WHERE p.deleted_at IS NOT NULL ORDER BY p.deleted_at DESC, p.id DESC")]

    def move_to_trash(self, preset_id: int, now: str) -> bool:
        cur = self.conn.execute("UPDATE presets SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL",
                                (now, preset_id))
        return cur.rowcount == 1

    def restore_from_trash(self, preset_id: int) -> bool:
        cur = self.conn.execute("UPDATE presets SET deleted_at = NULL WHERE id = ? AND deleted_at IS NOT NULL",
                                (preset_id,))
        return cur.rowcount == 1

    def purge(self, preset_id: int) -> bool:
        """Suppression définitive, seulement depuis la corbeille. L'historique part avec (cascade)."""
        cur = self.conn.execute("DELETE FROM presets WHERE id = ? AND deleted_at IS NOT NULL", (preset_id,))
        self.delete_orphan_tags()
        return cur.rowcount == 1

    def purge_trashed_before(self, cutoff: str | None) -> int:
        """cutoff=None : vide toute la corbeille."""
        cur = self.conn.execute("DELETE FROM presets WHERE deleted_at IS NOT NULL AND (? IS NULL OR deleted_at < ?)",
                                (cutoff, cutoff))
        self.delete_orphan_tags()
        return cur.rowcount

    def search(self, flt: PresetFilter) -> list[Preset]:
        sql = _SELECT + " WHERE p.deleted_at IS NULL"
        args: list[object] = []
        text = flt.text.strip()
        if text:
            pattern = f"%{escape_like(fold(text))}%"
            sql += (" AND (pm_fold(p.name) LIKE ? ESCAPE '\\' OR pm_fold(o.name) LIKE ? ESCAPE '\\'"
                    " OR pm_fold(w.name) LIKE ? ESCAPE '\\' OR pm_fold(p.notes) LIKE ? ESCAPE '\\'"
                    " OR EXISTS (SELECT 1 FROM preset_tags pt JOIN tags t ON t.id = pt.tag_id"
                    " WHERE pt.preset_id = p.id AND t.fold_key LIKE ? ESCAPE '\\'))")
            args += [pattern] * 5
        if flt.favorites_only:
            sql += " AND p.is_favorite = 1"
        if flt.tag:
            sql += (" AND EXISTS (SELECT 1 FROM preset_tags pt JOIN tags t ON t.id = pt.tag_id"
                    " WHERE pt.preset_id = p.id AND t.fold_key = ?)")
            args.append(fold(flt.tag))
        if flt.side:
            sql += " AND o.side = ?"
            args.append(flt.side)
        if flt.operator_id:
            sql += " AND p.operator_id = ?"
            args.append(flt.operator_id)
        if flt.weapon_id:
            sql += " AND p.weapon_id = ?"
            args.append(flt.weapon_id)
        if flt.attachment:
            sql += (" AND pm_fold(?) IN (pm_fold(p.optic), pm_fold(p.barrel), pm_fold(p.grip),"
                    " pm_fold(p.underbarrel))")
            args.append(flt.attachment)
        if flt.sort not in _ORDER_BY:
            raise ValueError(f"Tri inconnu : {flt.sort!r}")
        sql += " ORDER BY " + _ORDER_BY[flt.sort]
        return [_preset(r) for r in self.conn.execute(sql, args)]

    def insert(self, preset_uuid: str, draft: PresetDraft, created_at: str, updated_at: str,
               is_favorite: bool = False) -> int:
        cur = self.conn.execute(
            "INSERT INTO presets(uuid, name, operator_id, weapon_id, optic, barrel, grip, underbarrel, notes,"
            " created_at, updated_at, is_favorite) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (preset_uuid, draft.name, draft.operator_id, draft.weapon_id, draft.optic, draft.barrel,
             draft.grip, draft.underbarrel, draft.notes, created_at, updated_at, int(is_favorite)),
        )
        preset_id = int(cur.lastrowid)
        self._set_tags(preset_id, draft.tags)
        return preset_id

    def update(self, preset_id: int, draft: PresetDraft, updated_at: str) -> bool:
        cur = self.conn.execute(
            "UPDATE presets SET name=?, operator_id=?, weapon_id=?, optic=?, barrel=?, grip=?, underbarrel=?,"
            " notes=?, updated_at=? WHERE id=? AND deleted_at IS NULL",
            (draft.name, draft.operator_id, draft.weapon_id, draft.optic, draft.barrel, draft.grip,
             draft.underbarrel, draft.notes, updated_at, preset_id),
        )
        if cur.rowcount != 1:
            return False
        self._set_tags(preset_id, draft.tags)
        return True

    def set_favorite(self, preset_id: int, value: bool) -> bool:
        """Le favori est un classement, pas une modification du contenu : la date de modification ne change pas."""
        cur = self.conn.execute("UPDATE presets SET is_favorite = ? WHERE id = ?", (int(value), preset_id))
        return cur.rowcount == 1

    def _set_tags(self, preset_id: int, tags: tuple[str, ...]) -> None:
        self.conn.execute("DELETE FROM preset_tags WHERE preset_id = ?", (preset_id,))
        for tag in tags:
            key = fold(tag)
            self.conn.execute("INSERT OR IGNORE INTO tags(name, fold_key) VALUES (?, ?)", (tag, key))
            self.conn.execute("INSERT OR IGNORE INTO preset_tags(preset_id, tag_id)"
                              " SELECT ?, id FROM tags WHERE fold_key = ?", (preset_id, key))
        self.delete_orphan_tags()

    def delete_orphan_tags(self) -> None:
        self.conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT tag_id FROM preset_tags)")

    def tag_counts(self) -> list[tuple[str, int]]:
        rows = self.conn.execute(
            "SELECT t.name, COUNT(*) FROM tags t JOIN preset_tags pt ON pt.tag_id = t.id"
            " JOIN presets p ON p.id = pt.preset_id WHERE p.deleted_at IS NULL"
            " GROUP BY t.id ORDER BY t.fold_key")
        return [(r[0], r[1]) for r in rows]

    def attachment_names_in_use(self) -> list[str]:
        rows = self.conn.execute(
            "SELECT optic FROM presets WHERE deleted_at IS NULL UNION SELECT barrel FROM presets WHERE deleted_at"
            " IS NULL UNION SELECT grip FROM presets WHERE deleted_at IS NULL UNION SELECT underbarrel FROM presets"
            " WHERE deleted_at IS NULL")
        return [r[0] for r in rows if r[0]]

    def names(self) -> set[str]:
        return {r[0] for r in self.conn.execute("SELECT name FROM presets")}

    def find_same_content(self, draft: PresetDraft) -> int | None:
        row = self.conn.execute(
            "SELECT id FROM presets WHERE name=? AND operator_id IS ? AND weapon_id IS ? AND optic=? AND barrel=?"
            " AND grip=? AND underbarrel=? AND notes=? AND deleted_at IS NULL ORDER BY id LIMIT 1",
            (draft.name, draft.operator_id, draft.weapon_id, draft.optic, draft.barrel, draft.grip,
             draft.underbarrel, draft.notes),
        ).fetchone()
        return row[0] if row else None
