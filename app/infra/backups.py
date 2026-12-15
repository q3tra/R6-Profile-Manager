"""Sauvegarde quotidienne de la base (exigence Q3).

Au démarrage, une copie par jour au plus : <dossier de la base>/backups/daily/r6_profiles-AAAA-MM-JJ.db.
- copie cohérente par l'API de sauvegarde SQLite, même si la base est ouverte ;
- écrite sous un nom temporaire, vérifiée (PRAGMA quick_check), puis renommée : jamais de sauvegarde partielle ;
- rotation : seules les KEEP_DAILY plus récentes sont gardées, et seuls les fichiers au format exact
  ci-dessus sont concernés (aucun autre fichier du dossier n'est touché) ;
- un échec est journalisé et signalé, mais n'empêche pas l'application de démarrer.
"""
from __future__ import annotations

import logging
import os
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

log = logging.getLogger(__name__)

KEEP_DAILY = 10
_DAILY = re.compile(r"^r6_profiles-(\d{4}-\d{2}-\d{2})\.db$")


@dataclass
class BackupReport:
    created: Path | None = None
    removed: list[Path] = field(default_factory=list)
    error: str | None = None


def daily_dir(backups_dir: Path) -> Path:
    return Path(backups_dir) / "daily"


def list_daily(backups_dir: Path) -> list[Path]:
    """Sauvegardes quotidiennes, de la plus ancienne à la plus récente."""
    folder = daily_dir(backups_dir)
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.is_file() and _DAILY.match(p.name))


def daily_backup(db_path: Path, backups_dir: Path, today: date, keep: int = KEEP_DAILY) -> BackupReport:
    report = BackupReport()
    folder = daily_dir(backups_dir)
    target = folder / f"r6_profiles-{today.isoformat()}.db"
    tmp = folder / f".{target.name}.tmp"
    try:
        if not target.exists():
            folder.mkdir(parents=True, exist_ok=True)
            copy_database(db_path, tmp)
            os.replace(tmp, target)
            report.created = target
            log.info("Sauvegarde quotidienne : %s", target)
        for old in list_daily(backups_dir)[:-keep] if keep > 0 else []:
            old.unlink()
            report.removed.append(old)
            log.info("Ancienne sauvegarde supprimée : %s", old)
    except (OSError, sqlite3.Error, BackupError) as exc:
        report.error = str(exc)
        log.warning("Sauvegarde quotidienne impossible : %s", exc)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    return report


class BackupError(Exception):
    pass


def copy_database(source: Path, dest: Path, check: bool = True) -> None:
    """Copie cohérente par l'API de sauvegarde SQLite (la source n'est ouverte qu'en lecture).
    check=True : la copie est contrôlée et supprimée si elle est invalide (nouveau fichier uniquement)."""
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    try:
        out = sqlite3.connect(dest)
        try:
            src.backup(out)
            status = out.execute("PRAGMA quick_check").fetchone()[0] if check else "ok"
        finally:
            out.close()
    finally:
        src.close()
    if status != "ok":
        Path(dest).unlink(missing_ok=True)
        raise BackupError(f"copie invalide ({status})")
