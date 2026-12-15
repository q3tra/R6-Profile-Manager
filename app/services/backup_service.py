"""Sauvegardes : liste, sauvegarde manuelle et restauration guidée (exigence Q3).

Restaurer remplace le contenu de la base par celui d'une sauvegarde. Garde-fous :
- seules les sauvegardes du dossier de l'application sont acceptées ;
- la sauvegarde est contrôlée avant tout (fichier SQLite intègre, version gérée par l'application) ;
- l'état actuel est d'abord copié dans backups\\manual\\ : une restauration se défait en restaurant cette copie ;
- après la copie, la base est migrée vers le schéma courant ; en cas d'échec, l'état d'avant est remis.
"""
from __future__ import annotations

import logging
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from ..domain.errors import DomainError, ValidationError
from ..infra.backups import BackupError, copy_database, daily_dir
from ..infra.diagnostics import measured
from ..infra.migrations import LATEST_VERSION, migrate

log = logging.getLogger(__name__)

BACKUP_KINDS = {"daily": "Quotidienne", "migration": "Avant mise à jour", "manual": "Manuelle",
                "pre_restore": "Avant restauration"}

_PATTERNS = [
    ("daily", re.compile(r"^r6_profiles-(\d{4})-(\d{2})-(\d{2})\.db$")),
    ("migration", re.compile(r"^r6_profiles-v\d+-(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})(?:-\d+)?\.db$")),
    ("manual", re.compile(r"^r6_profiles-manuel-(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})(?:-\d+)?\.db$")),
    ("pre_restore",
     re.compile(r"^r6_profiles-avant-restauration-(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})(?:-\d+)?\.db$")),
]


@dataclass(frozen=True)
class BackupEntry:
    path: Path
    kind: str
    created: datetime
    size: int
    schema_version: int | None
    presets: int | None
    problem: str | None

    @property
    def kind_label(self) -> str:
        return BACKUP_KINDS[self.kind]

    @property
    def restorable(self) -> bool:
        return self.problem is None


@dataclass(frozen=True)
class RestoreResult:
    restored: Path
    safety_copy: Path
    from_schema: int


def _classify(name: str) -> tuple[str, datetime] | None:
    for kind, pattern in _PATTERNS:
        match = pattern.match(name)
        if match:
            parts = [int(g) for g in match.groups()]
            return kind, datetime(*parts)
    return None


def inspect_backup(path: Path) -> tuple[int | None, int | None, str | None]:
    """(version du schéma, nombre de presets, problème éventuel), sans jamais écrire dans le fichier."""
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        return None, None, f"illisible ({exc})"
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > LATEST_VERSION:
            return version, None, "créée par une version plus récente de l'application"
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "presets" not in tables:
            return version, None, "ne contient pas de presets"
        columns = {r[1] for r in conn.execute("PRAGMA table_info(presets)")}
        sql = "SELECT COUNT(*) FROM presets" + (" WHERE deleted_at IS NULL" if "deleted_at" in columns else "")
        return version, conn.execute(sql).fetchone()[0], None
    except sqlite3.Error as exc:
        return None, None, f"illisible ({exc})"
    finally:
        conn.close()


class BackupService:
    def __init__(self, db_path: Path, backups_dir: Path, clock: Callable[[], datetime] = datetime.now,
                 on_restored: Callable[[], None] | None = None) -> None:
        self.db_path = Path(db_path)
        self.backups_dir = Path(backups_dir)
        self.clock = clock
        self.on_restored = on_restored

    @property
    def manual_dir(self) -> Path:
        return self.backups_dir / "manual"

    def list(self) -> list[BackupEntry]:
        """Toutes les sauvegardes reconnues, la plus récente en premier."""
        entries = []
        for folder in (self.backups_dir, daily_dir(self.backups_dir), self.manual_dir):
            if not folder.is_dir():
                continue
            for path in folder.iterdir():
                found = _classify(path.name) if path.is_file() else None
                if found is None:
                    continue
                kind, created = found
                version, presets, problem = inspect_backup(path)
                entries.append(BackupEntry(path, kind, created, path.stat().st_size, version, presets, problem))
        return sorted(entries, key=lambda e: (e.created, e.path.name), reverse=True)

    @measured("sauvegarde.manuelle")
    def create_manual(self, prefix: str = "manuel") -> Path:
        self.manual_dir.mkdir(parents=True, exist_ok=True)
        stamp = self.clock().strftime("%Y%m%d-%H%M%S")
        target = self.manual_dir / f"r6_profiles-{prefix}-{stamp}.db"
        counter = 1
        while target.exists():
            counter += 1
            target = self.manual_dir / f"r6_profiles-{prefix}-{stamp}-{counter}.db"
        try:
            copy_database(self.db_path, target)
        except (OSError, sqlite3.Error, BackupError) as exc:
            raise DomainError(f"Sauvegarde impossible : {exc}") from exc
        log.info("Sauvegarde %s créée : %s", prefix, target.name)
        return target

    @measured("sauvegarde.restauration")
    def restore(self, path: Path) -> RestoreResult:
        source = Path(path).resolve()
        if self.backups_dir.resolve() not in source.parents or _classify(source.name) is None:
            raise ValidationError(["Seules les sauvegardes de l'application peuvent être restaurées."])
        version, _presets, problem = inspect_backup(source)
        if problem:
            raise ValidationError([f"Sauvegarde inutilisable : {problem}."])
        if not _intact(source):
            raise ValidationError(["Sauvegarde endommagée (contrôle d'intégrité en échec)."])
        safety = self.create_manual("avant-restauration")
        try:
            copy_database(source, self.db_path, check=False)
            migrate(self.db_path, self.backups_dir)
        except Exception as exc:
            log.exception("Échec de la restauration, retour à l'état précédent")
            copy_database(safety, self.db_path, check=False)
            raise DomainError(f"Restauration impossible, la base n'a pas été modifiée : {exc}") from exc
        log.info("Sauvegarde restaurée : %s (schéma %s)", source.name, version)
        if self.on_restored:
            self.on_restored()
        return RestoreResult(source, safety, version)


def _intact(path: Path) -> bool:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    except sqlite3.Error:
        return False
    finally:
        conn.close()
