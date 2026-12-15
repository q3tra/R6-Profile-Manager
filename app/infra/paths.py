"""Emplacements des données utilisateur (hors dossier d'installation)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "R6ProfileManager"
DB_FILENAME = "r6_profiles.db"
ENV_DATA_DIR = "R6PM_DATA_DIR"


def data_dir() -> Path:
    """Dossier des données : %LOCALAPPDATA%\\R6ProfileManager, ou R6PM_DATA_DIR s'il est défini."""
    override = os.environ.get(ENV_DATA_DIR)
    if override:
        base = Path(override)
    else:
        local = os.environ.get("LOCALAPPDATA")
        base = Path(local) / APP_DIR_NAME if local else Path.home() / f".{APP_DIR_NAME.lower()}"
    base.mkdir(parents=True, exist_ok=True)
    return base


def database_path() -> Path:
    return data_dir() / DB_FILENAME


def backups_dir_for(db_path: Path) -> Path:
    return Path(db_path).parent / "backups"


def images_dir_for(db_path: Path) -> Path:
    return Path(db_path).parent / "images"


def image_cache_dir_for(db_path: Path) -> Path:
    """Images téléchargées puis converties, en attente de validation ; effaçable sans perte."""
    return Path(db_path).parent / "cache" / "images"


def updates_dir_for(db_path: Path) -> Path:
    """Installateurs téléchargés par « Rechercher une mise à jour » (effacés au démarrage suivant)."""
    return Path(db_path).parent / "cache" / "updates"


def logs_dir_for(db_path: Path) -> Path:
    """Dossier des journaux associé à une base (le même que logs_dir() pour la base par défaut)."""
    return Path(db_path).parent / "logs"


def logs_dir() -> Path:
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def legacy_database_path() -> Path | None:
    """Emplacement utilisé par la V0.2 : <projet>/data/r6_profiles.db.

    Aucun dans l'exécutable : la V0.2 n'a jamais été distribuée sous cette forme, et le dossier
    d'installation ne doit jamais servir de dossier de données.
    """
    if getattr(sys, "frozen", False):
        return None
    return Path(__file__).resolve().parents[2] / "data" / DB_FILENAME
