"""Connexion SQLite : une connexion par unité de travail, toujours fermée."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from ..domain.text import fold  # noqa: F401 — réexportée : utilisée par pm_fold et par les dépôts


class Database:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def _open(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.create_function("pm_fold", 1, fold, deterministic=True)
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Transaction unique : validée si tout réussit, annulée sinon, connexion fermée dans tous les cas."""
        conn = self._open()
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    @contextmanager
    def dry_run(self) -> Iterator[sqlite3.Connection]:
        """Transaction toujours annulée : sert aux aperçus (mêmes opérations que l'écriture réelle)."""
        conn = self._open()
        try:
            yield conn
        finally:
            conn.rollback()
            conn.close()
