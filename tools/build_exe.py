"""Construit l'exécutable Windows (<sortie>/dist/R6ProfileManager) et le vérifie.

Usage, depuis un environnement installé avec requirements.lock et requirements-build.lock :
    python tools/build_exe.py --out C:\\build\\r6pm
Le dossier de sortie doit avoir un chemin court : Windows refuse de charger une DLL dont le chemin
dépasse 260 caractères (erreur « Nom de fichier ou extension trop long »).

Étapes : contrôle des licences à livrer, informations de version, PyInstaller (packaging/r6pm.spec),
copie des licences et du lisez-moi, vérification du contenu, auto-vérification de l'exécutable
produit (--self-test dans un dossier temporaire), empreintes SHA-256 de tous les fichiers.
Échoue (code 1) au premier problème : rien n'est livré à moitié vérifié.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXE_NAME = "R6ProfileManager.exe"
LICENSES_SRC = ROOT / "packaging" / "licenses"
REQUIRED_LICENSES = {             # fichier -> début attendu
    "lgpl-3.0.txt": "GNU LESSER GENERAL PUBLIC LICENSE",
    "gpl-3.0.txt": "GNU GENERAL PUBLIC LICENSE",
    "python-LICENSE.txt": "A. HISTORY OF THE SOFTWARE",
}
EXCLUDED_MODULES = (
    "tkinter", "unittest", "pydoc", "doctest", "pytest", "pytestqt", "_pytest", "pip", "setuptools",
    "ftplib", "smtplib",          # ssl, urllib et http restent : recherche d'images (app/infra/web_fetch.py)
    "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDBus", "PySide6.QtConcurrent",
    "PySide6.QtXml", "PySide6.QtPrintSupport", "PySide6.QtPdf", "PySide6.QtMultimedia",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtDesigner", "PySide6.QtHelp",
)
KEPT_IMAGE_PLUGINS = ("qjpeg.dll", "qwebp.dll", "qico.dll")      # PNG est intégré à QtGui
KEPT_PLATFORM_PLUGINS = ("qwindows.dll",)
DROPPED_PLUGIN_DIRS = ("generic", "iconengines", "styles")         # tactile, icônes SVG, styles : non utilisés
MAX_RELATIVE_PATH = 140     # installé sous un dossier de 110 caractères au plus, on reste sous 260 (MAX_PATH)
FORBIDDEN_FILES = ("Qt6Network.dll", "Qt6Qml.dll", "Qt6Quick.dll", "Qt6Pdf.dll", "Qt6WebEngineCore.dll",
                   "Qt6Sql.dll", "Qt6Test.dll", "_tkinter.pyd", "tcl86t.dll",
                   "opengl32sw.dll")                  # OpenGL logiciel (19 Mo) : l'interface n'utilise pas OpenGL
REQUIRED_FILES = ("Qt6Svg.dll", "_ssl.pyd", "libssl-3.dll")   # icônes SVG et HTTPS de la recherche d'images


def keep_binary(dest: str) -> bool:
    """Filtre appliqué par le fichier .spec aux bibliothèques et données collectées."""
    path = dest.replace("\\", "/")
    name = path.rsplit("/", 1)[-1]
    if "/imageformats/" in f"/{path}" and name not in KEPT_IMAGE_PLUGINS:
        return False
    if "/platforms/" in f"/{path}" and name not in KEPT_PLATFORM_PLUGINS:
        return False
    if any(f"/plugins/{d}/" in f"/{path}" for d in DROPPED_PLUGIN_DIRS):
        return False
    if "/translations/" in f"/{path}" and not name.startswith(("qtbase_fr", "qtbase_en")):
        return False
    return name not in FORBIDDEN_FILES


def version_tuple(version: str) -> tuple[int, int, int, int]:
    """« 0.5.0 » → (0, 5, 0, 0) ; un suffixe de préversion est ignoré : « 0.3.0a5 » → (0, 3, 0, 0)."""
    parts = []
    for piece in version.split(".")[:3]:
        digits = re.match(r"\d*", piece).group()
        parts.append(int(digits or 0))
    return tuple(parts + [0] * (4 - len(parts)))   # type: ignore[return-value]


def write_version_info(version: str, path: Path) -> None:
    """Ressource de version Windows (propriétés du fichier). Outil non officiel : aucun nom d'éditeur de jeu."""
    v = version_tuple(version)
    strings = {
        "CompanyName": "R6 Profile Manager (projet personnel)",
        "FileDescription": "R6 Profile Manager — gestionnaire local de presets (outil non officiel)",
        "FileVersion": version, "InternalName": "R6ProfileManager", "OriginalFilename": EXE_NAME,
        "ProductName": "R6 Profile Manager", "ProductVersion": version,
        "LegalCopyright": "Outil non officiel, sans lien avec l'éditeur du jeu.",
    }
    body = ",\n".join(f"          StringStruct({k!r}, {val!r})" for k, val in strings.items())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={v}, prodvers={v}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1,
                    subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040C04B0', [
{body}
    ])]),
    VarFileInfo([VarStruct('Translation', [0x040C, 1200])])
  ]
)
""", encoding="utf-8")


def check_licenses(folder: Path) -> list[str]:
    problems = []
    for name, start in REQUIRED_LICENSES.items():
        path = folder / name
        if not path.is_file():
            problems.append(f"licence manquante : {name}")
        elif start not in path.read_text(encoding="utf-8", errors="replace")[:2000]:
            problems.append(f"licence inattendue : {name}")
    return problems


def verify_dist(dist: Path) -> list[str]:
    """Contenu du dossier construit : exécutable, catalogue, licences, rien d'interdit, aucune donnée."""
    problems = []
    longest = max((len(str(p.relative_to(dist))) for p in dist.rglob("*")), default=0)
    if longest > MAX_RELATIVE_PATH:
        problems.append(f"chemin interne trop long ({longest} caractères, maximum {MAX_RELATIVE_PATH})")
    if not (dist / EXE_NAME).is_file():
        problems.append(f"{EXE_NAME} absent")
    catalogs = list(dist.rglob("r6_catalog.json"))
    if len(catalogs) != 1:
        problems.append(f"catalogue livré : {len(catalogs)} exemplaire(s), 1 attendu")
    for table in ("r6_loadout_db.json", "r6data_attachments.json"):
        if len(list(dist.rglob(table))) != 1:
            problems.append(f"table de correspondance absente : {table}")
    problems += check_licenses(dist / "licenses")
    present = {p.name for p in dist.rglob("*")}
    problems += [f"fichier nécessaire absent : {n}" for n in REQUIRED_FILES if n not in present]
    for name in ("THIRD_PARTY_LICENSES.md", "LISEZ-MOI.txt"):
        if not (dist / name).is_file():
            problems.append(f"{name} absent")
    for path in dist.rglob("*"):
        if path.name in FORBIDDEN_FILES:
            problems.append(f"fichier interdit : {path.relative_to(dist)}")
        if path.suffix in (".db", ".db-wal", ".log"):
            problems.append(f"donnée utilisateur dans le dossier : {path.relative_to(dist)}")
        if path.is_file() and path.parent.name == "imageformats" and path.name not in KEPT_IMAGE_PLUGINS:
            problems.append(f"décodeur d'image non prévu : {path.name}")
        if path.is_file() and path.parent.name == "platforms" and path.name not in KEPT_PLATFORM_PLUGINS:
            problems.append(f"plateforme Qt non prévue : {path.name}")
        if path.is_dir() and path.parent.name == "plugins" and path.name in DROPPED_PLUGIN_DIRS:
            problems.append(f"extensions Qt non prévues : {path.name}")
    return problems


def write_checksums(dist: Path) -> Path:
    lines = []
    for path in sorted(p for p in dist.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt"):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.relative_to(dist).as_posix()}")
    out = dist / "SHA256SUMS.txt"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def readme(version: str) -> str:
    return f"""R6 Profile Manager {version}
====================================

Gestionnaire local de presets (opérateurs, armes, accessoires, notes). Outil non officiel, sans lien avec
l'éditeur du jeu. Il fonctionne hors ligne et n'interagit ni avec le jeu ni avec d'autres logiciels.
Deux exceptions, à ta demande. « Rechercher une mise à jour » (page Paramètres) lit la dernière version
publiée sur github.com/q3tra/R6-Profile-Manager et télécharge son installateur après accord. « Compléter les images manquantes » (page Catalogue) télécharge des
icônes d'opérateurs (projet r6operators, licence MIT), des visuels d'armes (dépôt r6-loadout-db) et des
icônes d'accessoires (R6Data) depuis cdn.jsdelivr.net.

Tes données ne sont pas dans ce dossier : elles sont dans %LOCALAPPDATA%\\R6ProfileManager
(base, sauvegardes, images, journal). Désinstaller ou remplacer le programme ne les efface pas.

Vérifier l'installation sans ouvrir de fenêtre :
    R6ProfileManager.exe --self-test <dossier de test vide>
Le résultat est écrit dans <dossier>\\self-test.json (code de sortie 0 si tout est bon).
Ajoute --online pour vérifier aussi le téléchargement d'une icône.

Licences (dossier licenses\\ et THIRD_PARTY_LICENSES.md) :
- Qt et PySide6 sont utilisés sous LGPL v3. Leurs bibliothèques sont des fichiers séparés du dossier
  _internal\\PySide6 et _internal\\shiboken6 : tu peux les remplacer par une version compatible, modifiée ou non.
  Code source : https://code.qt.io/ (Qt et PySide6).
- Python est distribué sous licence PSF (licenses\\python-LICENSE.txt).
- SQLite est dans le domaine public.
- OpenSSL (HTTPS de la recherche d'images) : licence Apache 2.0.
- Les icônes d'opérateurs ne sont pas livrées : elles sont téléchargées à ta demande depuis le projet
  r6operators (https://github.com/marcopixel/r6operators, licence MIT). Projet non officiel ;
  Rainbow Six est une marque d'Ubisoft.
- Les visuels d'armes ne sont pas livrés non plus : ils sont téléchargés à ta demande depuis le dépôt
  r6-loadout-db (https://github.com/Bmat9000/r6-loadout-db ; code MIT). Ce sont des visuels du jeu,
  propriété d'Ubisoft, sans licence de réutilisation : ils restent sur ton PC, pour ton usage personnel.
- Les listes d'accessoires viennent de R6Data (https://github.com/danielwerg/r6data, licence MIT,
  © 2023 Daniel Werg). Les icônes d'accessoires sont téléchargées à ta demande, comme les visuels d'armes.

Empreintes SHA-256 de tous les fichiers : SHA256SUMS.txt.
"""


def run_self_test(exe: Path) -> dict:
    with tempfile.TemporaryDirectory(prefix="r6pm-selftest-") as tmp:
        target = Path(tmp) / "donnees"
        proc = subprocess.run([str(exe), "--self-test", str(target)], timeout=180)
        report_path = target / "self-test.json"
        report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
        report["code_de_sortie"] = proc.returncode
        return report


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Construit et vérifie l'exécutable.")
    parser.add_argument("--out", type=Path, default=ROOT / "build",
                        help="dossier de construction ; choisis un chemin COURT (Windows limite les chemins "
                             "à 260 caractères), par exemple C:\\build\\r6pm")
    args = parser.parse_args(argv)
    build = args.out.resolve()
    dist = build / "dist" / "R6ProfileManager"
    sys.path.insert(0, str(ROOT))
    from app import __version__

    problems = check_licenses(LICENSES_SRC)
    if problems:
        print("Construction refusée :\n- " + "\n- ".join(problems))
        print("Place les textes de licence dans packaging/licenses/ (voir docs/BUILD.md).")
        return 1
    version_file = build / "version_info.txt"
    write_version_info(__version__, version_file)
    if dist.exists():
        shutil.rmtree(dist)
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
           "--distpath", str(build / "dist"), "--workpath", str(build / "work"),
           str(ROOT / "packaging" / "r6pm.spec")]
    env = {**os.environ, "R6PM_VERSION_FILE": str(version_file)}
    if subprocess.run(cmd, cwd=ROOT, env=env).returncode != 0:
        print("PyInstaller a échoué.")
        return 1
    shutil.copytree(LICENSES_SRC, dist / "licenses", dirs_exist_ok=True)
    shutil.copy2(ROOT / "docs" / "THIRD_PARTY_LICENSES.md", dist / "THIRD_PARTY_LICENSES.md")
    (dist / "LISEZ-MOI.txt").write_text(readme(__version__), encoding="utf-8-sig")

    problems = verify_dist(dist)
    if problems:
        print("Contenu incorrect :\n- " + "\n- ".join(problems))
        return 1
    report = run_self_test(dist / EXE_NAME)
    for check in report.get("contrôles", []):
        print(f"  [{'OK' if check['ok'] else 'ÉCHEC'}] {check['nom']} : {check['détail']}")
    if report.get("code_de_sortie") != 0 or not report.get("ok"):
        print(f"Auto-vérification de l'exécutable en échec (code {report.get('code_de_sortie')}).")
        return 1
    sums = write_checksums(dist)
    files = [p for p in dist.rglob("*") if p.is_file()]
    size = sum(p.stat().st_size for p in files)
    print(f"Exécutable {__version__} construit et vérifié : {dist}")
    print(f"{len(files)} fichiers, {size / 1048576:.1f} Mo ; empreintes : {sums.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
