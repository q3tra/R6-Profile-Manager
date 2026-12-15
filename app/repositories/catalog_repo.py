"""Accès SQLite au catalogue (opérateurs, armes, relations, version, sources)."""
from __future__ import annotations

import sqlite3

from ..domain.models import CatalogInfo, CatalogSource, Operator, Weapon


def _operator(row: sqlite3.Row) -> Operator:
    return Operator(row["id"], row["name"], row["side"], bool(row["is_active"]), row["data_status"])


def _weapon(row: sqlite3.Row) -> Weapon:
    return Weapon(row["id"], row["name"], row["slot"], row["data_status"], bool(row["is_active"]))


class CatalogRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # --- Lecture -----------------------------------------------------------------------------

    def count_operators(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM operators").fetchone()[0]

    def list_operators(self, side: str | None = None, include_inactive: bool = False) -> list[Operator]:
        sql = "SELECT * FROM operators WHERE 1=1"
        args: list[object] = []
        if side:
            sql += " AND side = ?"
            args.append(side)
        if not include_inactive:
            sql += " AND is_active = 1"
        sql += " ORDER BY is_active DESC, pm_fold(name)"
        return [_operator(r) for r in self.conn.execute(sql, args)]

    def get_operator(self, operator_id: int) -> Operator | None:
        row = self.conn.execute("SELECT * FROM operators WHERE id = ?", (operator_id,)).fetchone()
        return _operator(row) if row else None

    def find_operator(self, name: str) -> Operator | None:
        row = self.conn.execute("SELECT * FROM operators WHERE pm_fold(name) = pm_fold(?)", (name,)).fetchone()
        return _operator(row) if row else None

    def get_weapon(self, weapon_id: int) -> Weapon | None:
        row = self.conn.execute("SELECT * FROM weapons WHERE id = ?", (weapon_id,)).fetchone()
        return _weapon(row) if row else None

    def find_weapon(self, name: str, slot: str) -> Weapon | None:
        row = self.conn.execute(
            "SELECT * FROM weapons WHERE pm_fold(name) = pm_fold(?) AND slot = ?", (name, slot)
        ).fetchone()
        return _weapon(row) if row else None

    def list_weapons(self, operator_id: int, include_inactive: bool = False) -> list[Weapon]:
        sql = ("SELECT w.id, w.name, w.slot, ow.data_status, (ow.is_active AND w.is_active) AS is_active"
               " FROM weapons w JOIN operator_weapons ow ON ow.weapon_id = w.id WHERE ow.operator_id = ?")
        if not include_inactive:
            sql += " AND ow.is_active = 1 AND w.is_active = 1"
        sql += " ORDER BY is_active DESC, w.slot, pm_fold(w.name)"
        return [_weapon(r) for r in self.conn.execute(sql, (operator_id,))]

    def list_all_weapons(self, include_inactive: bool = False) -> list[Weapon]:
        sql = "SELECT * FROM weapons" + ("" if include_inactive else " WHERE is_active = 1")
        return [_weapon(r) for r in self.conn.execute(sql + " ORDER BY is_active DESC, slot, pm_fold(name)")]

    def operators_for_weapon(self, weapon_id: int) -> list[Operator]:
        rows = self.conn.execute(
            "SELECT o.* FROM operators o JOIN operator_weapons ow ON ow.operator_id = o.id "
            "WHERE ow.weapon_id = ? AND ow.is_active = 1 ORDER BY pm_fold(o.name)",
            (weapon_id,),
        )
        return [_operator(r) for r in rows]

    def is_linked(self, operator_id: int, weapon_id: int) -> bool:
        """Lien existant, actif ou retiré : un preset sur une arme retirée reste valide."""
        return self.conn.execute(
            "SELECT 1 FROM operator_weapons WHERE operator_id = ? AND weapon_id = ?", (operator_id, weapon_id)
        ).fetchone() is not None

    def operator_sources(self, operator_id: int) -> list[CatalogSource]:
        rows = self.conn.execute(
            "SELECT source_name, url FROM operator_sources WHERE operator_id = ? ORDER BY rowid", (operator_id,))
        return [CatalogSource(r[0], r[1]) for r in rows]

    def info(self) -> CatalogInfo | None:
        row = self.conn.execute("SELECT * FROM catalog_info WHERE id = 1").fetchone()
        if row is None:
            return None
        sources = tuple(CatalogSource(r["name"], r["url"], r["role"], r["retrieved_at"])
                        for r in self.conn.execute("SELECT * FROM catalog_sources ORDER BY rowid"))
        return CatalogInfo(row["catalog_version"], row["generated_at"], row["imported_at"],
                           row["description"], sources)

    def count_presets_on_retired_items(self) -> int:
        return self.conn.execute(
            "SELECT COUNT(*) FROM presets p JOIN operators o ON o.id = p.operator_id"
            " JOIN weapons w ON w.id = p.weapon_id"
            " JOIN operator_weapons ow ON ow.operator_id = p.operator_id AND ow.weapon_id = p.weapon_id"
            " WHERE o.is_active = 0 OR w.is_active = 0 OR ow.is_active = 0").fetchone()[0]

    # --- Écriture (import de catalogue) ------------------------------------------------------

    def insert_operator(self, name: str, side: str, status: str, verified_at: str | None) -> int:
        cur = self.conn.execute(
            "INSERT INTO operators(name, side, data_status, verified_at, is_active) VALUES (?,?,?,?,1)",
            (name, side, status, verified_at))
        return int(cur.lastrowid)

    def update_operator(self, operator_id: int, name: str, side: str, status: str, verified_at: str | None) -> None:
        self.conn.execute(
            "UPDATE operators SET name=?, side=?, data_status=?, verified_at=?, is_active=1 WHERE id=?",
            (name, side, status, verified_at, operator_id))

    def deactivate_operator(self, operator_id: int) -> None:
        self.conn.execute("UPDATE operators SET is_active = 0 WHERE id = ?", (operator_id,))

    def replace_operator_sources(self, operator_id: int, sources: list[CatalogSource]) -> None:
        self.conn.execute("DELETE FROM operator_sources WHERE operator_id = ?", (operator_id,))
        self.conn.executemany(
            "INSERT OR IGNORE INTO operator_sources(operator_id, source_name, url) VALUES (?,?,?)",
            [(operator_id, s.name, s.url) for s in sources])

    def insert_weapon(self, name: str, slot: str, status: str) -> int:
        cur = self.conn.execute(
            "INSERT INTO weapons(name, slot, data_status, is_active) VALUES (?,?,?,1)", (name, slot, status))
        return int(cur.lastrowid)

    def update_weapon(self, weapon_id: int, name: str, status: str) -> None:
        self.conn.execute("UPDATE weapons SET name=?, data_status=? WHERE id=?", (name, status, weapon_id))

    def links_of(self, operator_id: int) -> dict[int, tuple[bool, str]]:
        rows = self.conn.execute(
            "SELECT weapon_id, is_active, data_status FROM operator_weapons WHERE operator_id = ?", (operator_id,))
        return {r[0]: (bool(r[1]), r[2]) for r in rows}

    def set_link(self, operator_id: int, weapon_id: int, active: bool, status: str) -> None:
        self.conn.execute(
            "INSERT INTO operator_weapons(operator_id, weapon_id, is_active, data_status) VALUES (?,?,?,?)"
            " ON CONFLICT(operator_id, weapon_id) DO UPDATE SET is_active=excluded.is_active,"
            " data_status=excluded.data_status",
            (operator_id, weapon_id, int(active), status))

    def deactivate_link(self, operator_id: int, weapon_id: int) -> None:
        self.conn.execute("UPDATE operator_weapons SET is_active = 0 WHERE operator_id = ? AND weapon_id = ?",
                          (operator_id, weapon_id))

    def refresh_weapon_activity(self) -> None:
        """Une arme est active si au moins un opérateur actif la porte (lien actif)."""
        self.conn.execute(
            "UPDATE weapons SET is_active = EXISTS(SELECT 1 FROM operator_weapons ow"
            " JOIN operators o ON o.id = ow.operator_id"
            " WHERE ow.weapon_id = weapons.id AND ow.is_active = 1 AND o.is_active = 1)")

    def save_info(self, info: CatalogInfo) -> None:
        self.conn.execute(
            "INSERT INTO catalog_info(id, catalog_version, generated_at, imported_at, description)"
            " VALUES (1,?,?,?,?) ON CONFLICT(id) DO UPDATE SET catalog_version=excluded.catalog_version,"
            " generated_at=excluded.generated_at, imported_at=excluded.imported_at,"
            " description=excluded.description",
            (info.catalog_version, info.generated_at, info.imported_at, info.description))
        self.conn.execute("DELETE FROM catalog_sources")
        self.conn.executemany(
            "INSERT OR IGNORE INTO catalog_sources(name, url, role, retrieved_at) VALUES (?,?,?,?)",
            [(s.name, s.url, s.role, s.retrieved_at) for s in info.sources])
