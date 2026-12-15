"""Profil de diagnostic (Q7) : état de l'application et rapport texte sans donnée personnelle.

Le rapport ne contient jamais de nom de preset, de note ni d'étiquette :
- les compteurs sont des nombres ;
- les chemins sont abrégés (dossier des données, %LOCALAPPDATA%, %USERPROFILE%) ;
- le nom du compte Windows et le nom de l'ordinateur sont masqués partout, journal compris ;
- par précaution, les noms de presets et d'étiquettes présents dans la base sont aussi masqués
  dans les lignes du journal jointes au rapport.
Rien n'est envoyé : le rapport est affiché, puis copié ou enregistré par l'utilisateur.
"""
from __future__ import annotations

import getpass
import os
import platform
import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from .. import __version__
from ..infra import paths
from ..infra.db import Database
from ..infra.diagnostics import DIAG, OperationStats, StartupTimer
from ..infra.process_info import cpu_seconds, memory_bytes

LOG_TAIL_LINES = 80
MIN_REDACTED_NAME = 4     # en dessous, un nom masquerait des mots ordinaires (« ms », « Ko »…)

COUNT_QUERIES = (
    ("Presets", "SELECT COUNT(*) FROM presets WHERE deleted_at IS NULL"),
    ("Presets dans la corbeille", "SELECT COUNT(*) FROM presets WHERE deleted_at IS NOT NULL"),
    ("Versions enregistrées", "SELECT COUNT(*) FROM preset_revisions"),
    ("Étiquettes", "SELECT COUNT(*) FROM tags"),
    ("Opérateurs", "SELECT COUNT(*) FROM operators"),
    ("Armes", "SELECT COUNT(*) FROM weapons"),
    ("Accessoires connus", "SELECT COUNT(*) FROM attachments"),
    ("Images associées", "SELECT COUNT(*) FROM entity_images"),
)


@dataclass(frozen=True)
class FolderUsage:
    label: str
    path: Path
    files: int
    size: int


@dataclass
class Snapshot:
    taken_at: datetime
    version: str
    catalog_version: str | None
    schema_version: int
    environment: list[tuple[str, str]]
    counts: list[tuple[str, int]]
    storage: list[FolderUsage]
    memory: tuple[int, int] | None
    cpu_s: float
    uptime_s: float
    startup: list[tuple[str, float]]
    startup_total_ms: float
    diagnostics_enabled: bool
    operations: dict[str, OperationStats] = field(default_factory=dict)


def folder_usage(label: str, path: Path, exclude: Path | None = None) -> FolderUsage:
    files = size = 0
    if path.is_dir():
        for item in path.rglob("*"):
            if exclude is not None and exclude in item.parents:
                continue
            try:
                if item.is_file():
                    files += 1
                    size += item.stat().st_size
            except OSError:
                continue
    return FolderUsage(label, path, files, size)


class Scrubber:
    """Masque chemins personnels, compte Windows et nom de l'ordinateur dans un texte."""

    def __init__(self, data_dir: Path, extra_names: tuple[str, ...] = ()) -> None:
        self.prefixes: list[tuple[str, str]] = []
        for value, token in ((str(data_dir), "<DONNÉES>"),
                             (os.environ.get("LOCALAPPDATA", ""), "%LOCALAPPDATA%"),
                             (os.environ.get("APPDATA", ""), "%APPDATA%"),
                             (os.environ.get("USERPROFILE", ""), "%USERPROFILE%"),
                             (str(Path.home()), "%USERPROFILE%")):
            if len(value) > 3:
                self.prefixes.append((value, token))
        self.prefixes.sort(key=lambda p: len(p[0]), reverse=True)   # le plus précis d'abord
        words = set()
        for name in (os.environ.get("USERNAME"), _safe_user(), os.environ.get("COMPUTERNAME"), platform.node()):
            if name and len(name) >= 2:
                words.add(name)
        self.words = sorted(words, key=len, reverse=True)
        self.names = sorted({n for n in extra_names if len(n.strip()) >= MIN_REDACTED_NAME}, key=len, reverse=True)

    def __call__(self, text: str) -> str:
        for value, token in self.prefixes:
            text = re.sub(re.escape(value), lambda _m, t=token: t, text, flags=re.IGNORECASE)
            # les chemins écrits avec des barres obliques (/) aussi
            text = re.sub(re.escape(value.replace("\\", "/")), lambda _m, t=token: t, text, flags=re.IGNORECASE)
        for word in self.words:
            text = re.sub(rf"(?<![\w]){re.escape(word)}(?![\w])", "<masqué>", text, flags=re.IGNORECASE)
        for name in self.names:
            text = re.sub(rf"(?<![\w]){re.escape(name)}(?![\w])", "<nom>", text, flags=re.IGNORECASE)
        return text


def _safe_user() -> str:
    try:
        return getpass.getuser()
    except Exception:   # noqa: BLE001 — variable d'environnement absente : rien à masquer
        return ""


class DiagnosticService:
    def __init__(self, db: Database, startup: StartupTimer | None = None,
                 clock: Callable[[], float] = time.perf_counter, now: Callable[[], datetime] = datetime.now) -> None:
        self.db = db
        self.startup = startup
        self.clock = clock
        self.now = now

    @property
    def data_dir(self) -> Path:
        return self.db.path.parent

    def log_file(self) -> Path:
        return paths.logs_dir_for(self.db.path) / "app.log"

    def snapshot(self) -> Snapshot:
        import PySide6
        from PySide6.QtCore import qVersion

        with self.db.connection() as conn:
            counts = [(label, conn.execute(sql).fetchone()[0]) for label, sql in COUNT_QUERIES]
            schema = conn.execute("PRAGMA user_version").fetchone()[0]
            row = conn.execute("SELECT catalog_version FROM catalog_info").fetchone()
        images = paths.images_dir_for(self.db.path)
        db_files = [p for p in (self.db.path, Path(f"{self.db.path}-wal")) if p.exists()]
        storage = [
            FolderUsage("Base", self.db.path, len(db_files), sum(p.stat().st_size for p in db_files)),
            folder_usage("Images", images, exclude=images / "thumbs"),
            folder_usage("Vignettes", images / "thumbs"),
            folder_usage("Sauvegardes", paths.backups_dir_for(self.db.path)),
            folder_usage("Journal", paths.logs_dir_for(self.db.path)),
        ]
        environment = [
            ("Python", platform.python_version()), ("PySide6", PySide6.__version__), ("Qt", qVersion()),
            ("SQLite", sqlite3.sqlite_version),
            ("Système", f"{platform.system()} {platform.release()} ({platform.version()})"),
            ("Architecture", platform.machine()),
            ("Emplacement des données", "personnalisé (R6PM_DATA_DIR)" if os.environ.get(paths.ENV_DATA_DIR)
             else "par défaut"),
        ]
        started = self.startup.started_at if self.startup else self.clock()
        return Snapshot(
            taken_at=self.now(), version=__version__, catalog_version=row[0] if row else None,
            schema_version=schema, environment=environment, counts=counts, storage=storage,
            memory=memory_bytes(), cpu_s=cpu_seconds(), uptime_s=max(0.0, self.clock() - started),
            startup=list(self.startup.phases) if self.startup else [],
            startup_total_ms=self.startup.total_ms if self.startup else 0.0,
            diagnostics_enabled=DIAG.enabled,
            operations={name: OperationStats(s.count, s.total_ms, s.max_ms) for name, s in DIAG.operations.items()},
        )

    def _personal_names(self) -> tuple[str, ...]:
        with self.db.connection() as conn:
            presets = [r[0] for r in conn.execute("SELECT name FROM presets")]
            tags = [r[0] for r in conn.execute("SELECT name FROM tags")]
        return tuple(presets + tags)

    def log_tail(self, lines: int = LOG_TAIL_LINES) -> list[str]:
        try:
            with self.log_file().open(encoding="utf-8", errors="replace") as fh:
                return [line.rstrip("\n") for line in fh.readlines()[-lines:]]
        except OSError:
            return []

    def report(self, snapshot: Snapshot | None = None, include_log: bool = True) -> str:
        snap = snapshot or self.snapshot()
        scrub = Scrubber(self.data_dir, self._personal_names() if include_log else ())
        mb = 1024 * 1024
        out = [
            "R6 Profile Manager — rapport de diagnostic",
            f"Généré le {snap.taken_at:%d/%m/%Y à %H:%M:%S}",
            "Ce rapport ne contient ni nom de preset, ni note, ni étiquette. Les chemins sont abrégés et le nom du "
            "compte Windows et de l'ordinateur sont masqués. Relis-le avant de le partager.",
            "",
            "[Application]",
            f"Version : {snap.version}",
            f"Catalogue : {snap.catalog_version or 'aucun'}",
            f"Schéma de la base : V{snap.schema_version}",
            f"Mode diagnostic : {'activé' if snap.diagnostics_enabled else 'désactivé'}",
            "",
            "[Environnement]",
            *(f"{k} : {v}" for k, v in snap.environment),
            "",
            "[Données]",
            *(f"{label} : {n}" for label, n in snap.counts),
            "",
            "[Stockage]",
            *(f"{u.label} : {u.files} fichier(s), {u.size / mb:.2f} Mo — {u.path}" for u in snap.storage),
            "",
            "[Processus]",
        ]
        if snap.memory:
            out.append(f"Mémoire : {snap.memory[0] / mb:.1f} Mo (pic {snap.memory[1] / mb:.1f} Mo)")
        else:
            out.append("Mémoire : indisponible")
        out += [f"Temps processeur : {snap.cpu_s:.2f} s", f"Ouverte depuis : {snap.uptime_s:.0f} s", "",
                f"[Démarrage] total {snap.startup_total_ms:.0f} ms"]
        out += [f"{phase} : {ms:.1f} ms" for phase, ms in snap.startup] or ["Non mesuré"]
        out += ["", "[Opérations mesurées]"]
        if snap.operations:
            for name, s in sorted(snap.operations.items()):
                out.append(f"{name} : {s.count} fois, moyenne {s.mean_ms:.1f} ms, maximum {s.max_ms:.1f} ms")
        else:
            out.append("Aucune (le mode diagnostic est désactivé ou rien n'a encore été mesuré)")
        if include_log:
            tail = self.log_tail()
            out += ["", f"[Journal : {len(tail)} dernière(s) ligne(s)]", *tail]
        return scrub("\n".join(out)) + "\n"

    def save_report(self, path: Path | str) -> Path:
        path = Path(path)
        text = self.report()
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
        return path
