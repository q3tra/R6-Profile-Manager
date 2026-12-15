"""Auto-vérification (`R6ProfileManager.exe --self-test <dossier>`).

Sert à contrôler un exécutable construit ou une installation, sans fenêtre visible :
base créée et migrée dans le dossier donné, catalogue livré intact et installé, fenêtre principale
construite (jamais affichée), décodeurs d'images présents, image importée et vignette produite,
aucun module réseau chargé. Le résultat est écrit dans <dossier>/self-test.json ;
le code de sortie vaut 0 si tout est bon, 1 sinon. Le dossier de données réel n'est jamais touché.
"""
from __future__ import annotations

import json
import platform
import sqlite3
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Callable

from . import __version__

RESULT_FILE = "self-test.json"
EXPECTED_CHECKS = 8
SAMPLE_SVG = (b'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">'
              b'<circle cx="32" cy="32" r="28" fill="#3979ed"/></svg>')
REQUIRED_IMAGE_FORMATS = ("png", "jpeg", "webp")
# Modules qui trahiraient un accès réseau. « socket » est exclu : la bibliothèque standard
# (logging.handlers) l'importe sans jamais ouvrir de connexion. Ils ne sont chargés que lorsque
# l'utilisateur lance lui-même une recherche d'images (app/infra/web_fetch.py).
FORBIDDEN_MODULES = ("PySide6.QtNetwork", "urllib.request", "http.client", "ssl", "ftplib", "smtplib", "requests",
                     "app.infra.web_fetch")


def _check(results: list[dict], name: str, func: Callable[[], str]) -> None:
    try:
        detail = func()
        results.append({"nom": name, "ok": True, "détail": detail})
    except Exception as exc:   # noqa: BLE001 — chaque échec est rapporté, les autres contrôles continuent
        results.append({"nom": name, "ok": False, "détail": f"{type(exc).__name__}: {exc}",
                        "trace": traceback.format_exc(limit=3)})


def run_self_test(data_dir: Path, online: bool = False) -> dict:
    """Exécute les contrôles dans `data_dir` (créé s'il manque) et renvoie le rapport.
    `online` (option --online) ajoute un vrai téléchargement d'icône, après le contrôle « Hors ligne »."""
    from PySide6.QtCore import qVersion
    from PySide6.QtGui import QColor, QImage, QImageReader
    from PySide6.QtWidgets import QApplication

    from .bootstrap import BUNDLED_CATALOG, build_context
    from .domain.models import PresetDraft
    from .infra.migrations import MIGRATIONS
    from .services.catalog_import_service import load_catalog_file

    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    results: list[dict] = []
    state: dict = {}

    def bundled() -> str:
        catalog = load_catalog_file(BUNDLED_CATALOG)
        if not catalog.sealed:
            raise RuntimeError("catalogue livré non scellé")
        return f"version {catalog.catalog_version}, {len(catalog.operators)} opérateurs, scellé"

    def database() -> str:
        state["ctx"] = ctx = build_context(data_dir / "r6_profiles.db")
        with sqlite3.connect(ctx.db.path) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version != len(MIGRATIONS):
            raise RuntimeError(f"schéma V{version}, V{len(MIGRATIONS)} attendu")
        operators = ctx.catalog.operators()
        if not operators:
            raise RuntimeError("aucun opérateur installé")
        return f"schéma V{version}, {len(operators)} opérateurs actifs"

    def preset_and_image() -> str:
        ctx = state["ctx"]
        op = ctx.catalog.operators()[0]
        pid = ctx.presets.create(PresetDraft("Auto-vérification", op.id, ctx.catalog.weapons_for(op.id)[0].id))
        img = QImage(48, 48, QImage.Format_RGB32)
        img.fill(QColor("#3979ed"))
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "test.png"
            if not img.save(str(src)):
                raise RuntimeError("écriture PNG impossible")
            sha = ctx.images.set_image("preset", pid, src)
        if ctx.images.thumbnail(sha, 96) is None:
            raise RuntimeError("vignette non produite")
        return "preset créé, image importée, vignette produite"

    def image_formats() -> str:
        formats = {bytes(f).decode() for f in QImageReader.supportedImageFormats()}
        missing = [f for f in REQUIRED_IMAGE_FORMATS if f not in formats]
        if missing:
            raise RuntimeError(f"décodeurs manquants : {', '.join(missing)}")
        return ", ".join(REQUIRED_IMAGE_FORMATS)

    def window() -> str:
        from .ui.main_window import MainWindow
        win = MainWindow(state["ctx"])    # construite, jamais affichée
        tabs = [win.tabs.tabText(i) for i in range(win.tabs.count())]
        win.deleteLater()
        app.processEvents()
        return " / ".join(tabs)

    def svg() -> str:
        from .services.image_autofill_service import prepare_image
        image = prepare_image(SAMPLE_SVG, "image/svg+xml")
        return f"icône convertie en {image.width()}×{image.height()} px"

    def https() -> str:
        import importlib.util
        missing = [m for m in ("ssl", "_ssl") if importlib.util.find_spec(m) is None]   # sans les charger
        if missing:
            raise RuntimeError(f"modules absents : {', '.join(missing)}")
        return "disponible pour la recherche d'images (non chargé)"

    def offline() -> str:
        loaded = [m for m in FORBIDDEN_MODULES if m in sys.modules]
        if loaded:
            raise RuntimeError(f"modules réseau chargés : {', '.join(loaded)}")
        return "aucun module réseau chargé"

    _check(results, "Catalogue livré", bundled)
    _check(results, "Base de données", database)
    if "ctx" in state:
        _check(results, "Preset et image", preset_and_image)
        _check(results, "Fenêtre principale", window)
    _check(results, "Décodeurs d'images", image_formats)
    _check(results, "Conversion SVG", svg)
    _check(results, "HTTPS", https)
    _check(results, "Hors ligne", offline)

    def remote() -> str:
        from .infra.web_fetch import fetch
        from .services.image_autofill_service import prepare_image
        from .services.image_sources import R6OperatorsSource
        url = R6OperatorsSource().candidates("operator", "Ace")[0].location
        got = fetch(url, max_bytes=R6OperatorsSource.MAX_BYTES)
        image = prepare_image(got.data, got.content_type)
        return f"{url} : {len(got.data)} octets, {image.width()}×{image.height()} px"

    if online:
        _check(results, "Source d'images en ligne", remote)

    report = {
        "application": __version__,
        "exécutable": bool(getattr(sys, "frozen", False)),
        "python": platform.python_version(),
        "qt": qVersion(),
        "sqlite": sqlite3.sqlite_version,
        "système": f"{platform.system()} {platform.release()} ({platform.version()})",
        "ok": all(r["ok"] for r in results) and len(results) == EXPECTED_CHECKS + online,
        "contrôles": results,
    }
    (data_dir / RESULT_FILE).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report
