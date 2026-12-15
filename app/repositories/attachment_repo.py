"""Accès SQLite aux accessoires et à leurs compatibilités par opérateur + arme."""
from __future__ import annotations

import sqlite3

from ..domain.models import CompatibleAttachment


# Même ordre que les champs de l'éditeur : optique, canon, poignée, sous le canon.
_CATEGORY_ORDER = ("CASE a.category WHEN 'optic' THEN 0 WHEN 'barrel' THEN 1 WHEN 'grip' THEN 2 "
                   "ELSE 3 END")


def _compatible(row: sqlite3.Row) -> CompatibleAttachment:
    return CompatibleAttachment(row["id"], row["category"], row["name"], row["origin"], row["data_status"])


class AttachmentRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def find_or_create(self, category: str, name: str) -> int:
        row = self.conn.execute(
            "SELECT id FROM attachments WHERE category = ? AND pm_fold(name) = pm_fold(?)", (category, name)
        ).fetchone()
        if row:
            return row[0]
        return int(self.conn.execute(
            "INSERT INTO attachments(category, name) VALUES (?,?)", (category, name)).lastrowid)

    def compatible(self, operator_id: int, weapon_id: int) -> list[CompatibleAttachment]:
        rows = self.conn.execute(
            "SELECT a.id, a.category, a.name, la.origin, la.data_status FROM link_attachments la"
            " JOIN attachments a ON a.id = la.attachment_id WHERE la.operator_id = ? AND la.weapon_id = ?"
            f" ORDER BY {_CATEGORY_ORDER}, la.origin, pm_fold(a.name)", (operator_id, weapon_id))
        return [_compatible(r) for r in rows]

    def all_links_with_attachments(self) -> dict[tuple[int, int], list[CompatibleAttachment]]:
        rows = self.conn.execute(
            "SELECT la.operator_id, la.weapon_id, a.id, a.category, a.name, la.origin, la.data_status"
            " FROM link_attachments la JOIN attachments a ON a.id = la.attachment_id"
            f" ORDER BY {_CATEGORY_ORDER}, pm_fold(a.name)")
        result: dict[tuple[int, int], list[CompatibleAttachment]] = {}
        for r in rows:
            result.setdefault((r["operator_id"], r["weapon_id"]), []).append(_compatible(r))
        return result

    def remember(self, operator_id: int, weapon_id: int, category: str, name: str, now: str) -> bool:
        """Mémorise une compatibilité validée par l'utilisateur. Ne rétrograde jamais une donnée du catalogue."""
        attachment_id = self.find_or_create(category, name)
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO link_attachments(operator_id, weapon_id, attachment_id, origin, data_status,"
            " created_at) VALUES (?,?,?,'user','user',?)", (operator_id, weapon_id, attachment_id, now))
        return cur.rowcount == 1

    def forget_user(self, operator_id: int, weapon_id: int, attachment_id: int) -> bool:
        """Oublie une compatibilité validée par l'utilisateur ; celles du catalogue ne sont pas modifiables."""
        cur = self.conn.execute(
            "DELETE FROM link_attachments WHERE operator_id = ? AND weapon_id = ? AND attachment_id = ?"
            " AND origin = 'user'", (operator_id, weapon_id, attachment_id))
        return cur.rowcount == 1

    def catalog_names(self, operator_id: int, weapon_id: int, verified_only: bool = False) -> set[tuple[str, str]]:
        """Accessoires du catalogue pour ce couple ; `verified_only` : seulement ceux recoupés par deux sources."""
        rows = self.conn.execute(
            "SELECT a.category, pm_fold(a.name) FROM link_attachments la JOIN attachments a"
            " ON a.id = la.attachment_id WHERE la.operator_id = ? AND la.weapon_id = ? AND la.origin = 'catalog'"
            + (" AND la.data_status = 'verified'" if verified_only else ""),
            (operator_id, weapon_id))
        return {(r[0], r[1]) for r in rows}

    def replace_catalog(self, operator_id: int, weapon_id: int, items: list[tuple[str, str]],
                        status: str, now: str) -> None:
        """Remplace les compatibilités issues du catalogue ; celles validées par l'utilisateur sont conservées,
        sauf si le catalogue les confirme (elles deviennent alors des données sourcées)."""
        self.conn.execute("DELETE FROM link_attachments WHERE operator_id = ? AND weapon_id = ? AND origin = 'catalog'",
                          (operator_id, weapon_id))
        for category, name in items:
            attachment_id = self.find_or_create(category, name)
            self.conn.execute(
                "INSERT INTO link_attachments(operator_id, weapon_id, attachment_id, origin, data_status, created_at)"
                " VALUES (?,?,?,'catalog',?,?) ON CONFLICT(operator_id, weapon_id, attachment_id) DO UPDATE SET"
                " origin='catalog', data_status=excluded.data_status",
                (operator_id, weapon_id, attachment_id, status, now))

    def all_attachments(self) -> list[tuple[int, str, str]]:
        """(identifiant, catégorie, nom) de chaque accessoire connu (catalogue ou saisi par l'utilisateur)."""
        return [(r[0], r[1], r[2]) for r in self.conn.execute(
            "SELECT id, category, name FROM attachments ORDER BY category, pm_fold(name)")]

    def known_names(self) -> list[str]:
        return [r[0] for r in self.conn.execute(
            "SELECT DISTINCT name FROM attachments ORDER BY pm_fold(name)")]
