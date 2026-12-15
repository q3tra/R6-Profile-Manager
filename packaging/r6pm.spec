# -*- mode: python ; coding: utf-8 -*-
# Construction de l'exécutable (PyInstaller, mode dossier). Lancer via : python tools/build_exe.py
#
# Mode dossier (--onedir) et non fichier unique : démarrage sans extraction temporaire, et bibliothèques
# Qt laissées en fichiers séparés et remplaçables (exigence de la LGPL v3).
import os
import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent
sys.path.insert(0, str(ROOT))
from tools.build_exe import EXCLUDED_MODULES, KEPT_IMAGE_PLUGINS, keep_binary  # noqa: E402

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "app" / "resources" / "r6_catalog.json"), "app/resources"),
        (str(ROOT / "app" / "resources" / "app_icon.png"), "app/resources"),
        (str(ROOT / "app" / "resources" / "image_sources" / "r6_loadout_db.json"), "app/resources/image_sources"),
        (str(ROOT / "app" / "resources" / "image_sources" / "r6data_attachments.json"), "app/resources/image_sources"),
    ],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=list(EXCLUDED_MODULES),
    noarchive=False,
    optimize=1,
)
# Seuls les décodeurs d'images utiles sont gardés ; les modules Qt non utilisés sont retirés.
a.binaries = [b for b in a.binaries if keep_binary(b[0])]
a.datas = [d for d in a.datas if keep_binary(d[0])]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="R6ProfileManager",
    debug=False,
    strip=False,
    upx=False,                 # pas de compression UPX : souvent signalée à tort par les antivirus
    console=os.environ.get("R6PM_BUILD_CONSOLE") == "1",   # fenêtrée ; console seulement pour le débogage
    icon=str(ROOT / "packaging" / "app.ico"),
    version=os.environ.get("R6PM_VERSION_FILE", str(ROOT / "build" / "version_info.txt")),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="R6ProfileManager",
)
