"""Compile l'installateur (Inno Setup 6) à partir du dossier construit par tools/build_exe.py, et le teste.

Usage :
    python tools/build_installer.py --out C:\\build\\r6pm            # compile
    python tools/build_installer.py --out C:\\build\\r6pm --test     # compile, puis installe/vérifie/désinstalle

Le test (--test) se fait pour ton compte, en silence, dans un dossier temporaire :
installation, présence du raccourci et de l'entrée « Applications installées », auto-vérification de
l'application installée (avec un dossier de données temporaire), désinstallation, puis contrôle que le
programme, le raccourci et l'entrée ont disparu et que le dossier de données n'a pas été touché.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ISS = ROOT / "packaging" / "installer.iss"
APP_ID = "{8F3C2A71-5B4E-4D2A-9C61-2E7B5A0D4F19}"
UNINSTALL_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_ID}_is1"
SHORTCUT = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / \
    "R6 Profile Manager.lnk"
ISCC_CANDIDATES = (
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6" / "ISCC.exe",
    Path(os.environ.get("ProgramFiles", "")) / "Inno Setup 6" / "ISCC.exe",
)


def find_iscc() -> Path | None:
    override = os.environ.get("ISCC")
    if override and Path(override).is_file():
        return Path(override)
    return next((p for p in ISCC_CANDIDATES if p.is_file()), None)


def compile_installer(iscc: Path, version: str, source: Path, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    cmd = [str(iscc), "/Q", f"/DAppVersion={version}", f"/DSourceDir={source}", f"/DOutputDir={out}", str(ISS)]
    proc = subprocess.run(cmd, cwd=ISS.parent, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"ISCC a échoué :\n{proc.stdout}\n{proc.stderr}")
    setup = out / f"R6ProfileManager-{version}-setup.exe"
    if not setup.is_file():
        raise RuntimeError(f"installateur introuvable : {setup}")
    digest = hashlib.sha256(setup.read_bytes()).hexdigest()
    (out / f"{setup.name}.sha256").write_text(f"{digest}  {setup.name}\n", encoding="utf-8")
    return setup


def _registry_entry_exists() -> bool:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY):
            return True
    except OSError:
        return False


def _snapshot(folder: Path) -> list[tuple[str, int, int]]:
    if not folder.exists():
        return []
    return sorted((str(p.relative_to(folder)), p.stat().st_size, p.stat().st_mtime_ns)
                  for p in folder.rglob("*") if p.is_file())


def test_install(setup: Path) -> list[str]:
    """Cycle complet installation → auto-vérification → désinstallation. Renvoie les problèmes trouvés."""
    problems: list[str] = []
    if _registry_entry_exists() or SHORTCUT.exists():
        return ["R6 Profile Manager est déjà installé pour ce compte : test annulé pour ne pas y toucher."]
    real_data = Path(os.environ["LOCALAPPDATA"]) / "R6ProfileManager"
    before = _snapshot(real_data)
    existed = real_data.exists()
    with tempfile.TemporaryDirectory(prefix="r6pm-inst-") as tmp:
        target = Path(tmp) / "app"
        log = Path(tmp) / "install.log"
        # Deux installations successives au même endroit : la seconde simule une mise à jour.
        for attempt in ("installation", "mise à jour"):
            proc = subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER",
                                   f"/DIR={target}", f"/LOG={log}"], timeout=300)
            if proc.returncode != 0:
                return [f"{attempt} en échec (code {proc.returncode}), voir {log}"]
        exe = target / "R6ProfileManager.exe"
        for path, label in ((exe, "exécutable installé"), (target / "unins000.exe", "désinstalleur"),
                            (target / "licenses" / "lgpl-3.0.txt", "licence LGPL installée"), (SHORTCUT, "raccourci")):
            if not path.exists():
                problems.append(f"{label} absent : {path}")
        if not _registry_entry_exists():
            problems.append("entrée « Applications installées » absente")
        data = Path(tmp) / "donnees"
        check = subprocess.run([str(exe), "--self-test", str(data)], timeout=180)
        if check.returncode != 0:
            problems.append(f"auto-vérification de l'application installée en échec (code {check.returncode})")
        else:
            print("  auto-vérification de l'application installée : réussie")
        uninstaller = target / "unins000.exe"
        if uninstaller.exists():
            subprocess.run([str(uninstaller), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=120)
            deadline = time.monotonic() + 90        # le désinstalleur se relance depuis un dossier temporaire
            while time.monotonic() < deadline and (exe.exists() or _registry_entry_exists()):
                time.sleep(1)
        if exe.exists():
            problems.append("le programme est toujours présent après désinstallation")
        if SHORTCUT.exists():
            problems.append("le raccourci est toujours présent après désinstallation")
        if _registry_entry_exists():
            problems.append("l'entrée « Applications installées » est toujours présente")
        if not (data / "self-test.json").exists():
            problems.append("le dossier de données du test a été supprimé par la désinstallation")
    if real_data.exists() != existed or _snapshot(real_data) != before:
        problems.append(f"le dossier de données réel a été modifié : {real_data}")
    return problems


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Compile et teste l'installateur.")
    parser.add_argument("--out", type=Path, default=ROOT / "build", help="même dossier que pour build_exe.py")
    parser.add_argument("--test", action="store_true", help="installer, vérifier puis désinstaller (compte courant)")
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    from app import __version__

    out = args.out.resolve()
    source = out / "dist" / "R6ProfileManager"
    if not (source / "R6ProfileManager.exe").is_file():
        print(f"Dossier construit introuvable : {source}. Lance d'abord tools/build_exe.py --out {out}")
        return 1
    iscc = find_iscc()
    if iscc is None:
        print("Inno Setup 6 introuvable (ISCC.exe). Voir docs/BUILD.md.")
        return 1
    try:
        setup = compile_installer(iscc, __version__, source, out / "installer")
    except RuntimeError as exc:
        print(exc)
        return 1
    size = setup.stat().st_size / 1048576
    print(f"Installateur : {setup} ({size:.1f} Mo)")
    print((setup.parent / f"{setup.name}.sha256").read_text(encoding="utf-8").strip())
    if args.test:
        problems = test_install(setup)
        if problems:
            print("Test de l'installateur en échec :\n- " + "\n- ".join(problems))
            return 1
        print("Test de l'installateur réussi : installation, auto-vérification, désinstallation, données intactes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
