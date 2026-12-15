"""Réglages de l'application, stockés dans la base (donc inclus dans ses sauvegardes).

Chaque réglage a une valeur par défaut et une validation : une valeur absente, illisible ou hors limites
(base modifiée à la main, ancienne version) est remplacée par la valeur par défaut, jamais propagée.
"""
from __future__ import annotations

import sqlite3

from ..domain.errors import ValidationError
from ..domain.models import SORT_ORDERS
from ..infra.backups import KEEP_DAILY
from ..infra.db import Database
from ..infra.diagnostics import DIAG

BACKUP_KEEP_MIN, BACKUP_KEEP_MAX = 1, 60
DEFAULT_SORT = "recent"
CATALOG_VIEWS = ("cards", "list")
DEFAULT_CATALOG_VIEW = "cards"


def read_backup_keep(conn: sqlite3.Connection) -> int:
    """Lecture directe (démarrage, avant la création des services)."""
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = 'backup.keep_daily'").fetchone()
    except sqlite3.Error:
        return KEEP_DAILY
    try:
        value = int(row[0]) if row else KEEP_DAILY
    except (TypeError, ValueError):
        return KEEP_DAILY
    return value if BACKUP_KEEP_MIN <= value <= BACKUP_KEEP_MAX else KEEP_DAILY


def read_diagnostics_enabled(conn: sqlite3.Connection) -> bool:
    """Désactivé sauf valeur exactement « 1 » (Q7 : désactivé par défaut)."""
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = 'diagnostics.enabled'").fetchone()
    except sqlite3.Error:
        return False
    return bool(row) and row[0] == "1"


class SettingsService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def _get(self, key: str) -> str | None:
        with self.db.connection() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def _set(self, key: str, value: str) -> None:
        with self.db.connection() as conn:
            conn.execute("INSERT INTO settings(key, value) VALUES (?, ?)"
                         " ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))

    # --- Tri de la bibliothèque --------------------------------------------------------------

    def library_sort(self) -> str:
        value = self._get("library.sort")
        return value if value in SORT_ORDERS else DEFAULT_SORT

    def set_library_sort(self, value: str) -> None:
        if value not in SORT_ORDERS:
            raise ValidationError([f"Tri inconnu : {value}"])
        self._set("library.sort", value)

    # --- Vue de la page Catalogue -------------------------------------------------------------

    def catalog_view(self) -> str:
        value = self._get("catalog.view")
        return value if value in CATALOG_VIEWS else DEFAULT_CATALOG_VIEW

    def set_catalog_view(self, value: str) -> None:
        if value not in CATALOG_VIEWS:
            raise ValidationError([f"Vue inconnue : {value}"])
        self._set("catalog.view", value)

    # --- Mode diagnostic ---------------------------------------------------------------------

    def diagnostics_enabled(self) -> bool:
        with self.db.connection() as conn:
            return read_diagnostics_enabled(conn)

    def set_diagnostics_enabled(self, value: bool) -> None:
        """Enregistre le choix et l'applique tout de suite."""
        if not isinstance(value, bool):
            raise ValidationError(["Valeur attendue : activé ou désactivé."])
        self._set("diagnostics.enabled", "1" if value else "0")
        DIAG.enabled = value
        if value:
            DIAG.reset()

    # --- Sauvegardes quotidiennes ------------------------------------------------------------

    def backup_keep(self) -> int:
        with self.db.connection() as conn:
            return read_backup_keep(conn)

    def set_backup_keep(self, value: int) -> None:
        if isinstance(value, bool) or not isinstance(value, int) or not BACKUP_KEEP_MIN <= value <= BACKUP_KEEP_MAX:
            raise ValidationError([f"Nombre de sauvegardes : entre {BACKUP_KEEP_MIN} et {BACKUP_KEEP_MAX}."])
        self._set("backup.keep_daily", str(value))
