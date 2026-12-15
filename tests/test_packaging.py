"""V0.5 : auto-vérification (--self-test), outils de construction de l'exécutable et de l'installateur."""
from __future__ import annotations

import json
import struct
import sys
import types
from pathlib import Path

import pytest

import main as entry
from app import __version__, selftest
from app.infra import paths
from tools import build_exe, build_installer, make_icon

ROOT = Path(__file__).resolve().parents[1]
ISS = (ROOT / "packaging" / "installer.iss").read_text(encoding="utf-8-sig")
SPEC = (ROOT / "packaging" / "r6pm.spec").read_text(encoding="utf-8")


# --- auto-vérification -------------------------------------------------------------------------

def test_self_test_passes_and_writes_report(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(selftest, "FORBIDDEN_MODULES", ())   # pytest charge lui-même des modules réseau
    report = selftest.run_self_test(tmp_path / "d")
    assert report["ok"] is True
    assert [c["nom"] for c in report["contrôles"]] == [
        "Catalogue livré", "Base de données", "Preset et image", "Fenêtre principale",
        "Décodeurs d'images", "Conversion SVG", "HTTPS", "Hors ligne"]
    saved = json.loads((tmp_path / "d" / selftest.RESULT_FILE).read_text(encoding="utf-8"))
    assert saved["ok"] is True and saved["application"] == __version__
    assert (tmp_path / "d" / "r6_profiles.db").exists()


def test_self_test_detects_network_module(qapp, tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "fake_network_module", types.ModuleType("fake_network_module"))
    monkeypatch.setattr(selftest, "FORBIDDEN_MODULES", ("fake_network_module",))
    report = selftest.run_self_test(tmp_path)
    offline = next(c for c in report["contrôles"] if c["nom"] == "Hors ligne")
    assert report["ok"] is False and offline["ok"] is False
    assert "fake_network_module" in offline["détail"]


def test_self_test_reports_missing_decoder(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(selftest, "FORBIDDEN_MODULES", ())
    monkeypatch.setattr(selftest, "REQUIRED_IMAGE_FORMATS", ("png", "format-inexistant"))
    report = selftest.run_self_test(tmp_path)
    assert report["ok"] is False
    failed = [c["nom"] for c in report["contrôles"] if not c["ok"]]
    assert failed == ["Décodeurs d'images"]


def test_self_test_reports_broken_catalog(qapp, tmp_path, monkeypatch):
    import app.bootstrap as bootstrap
    broken = tmp_path / "cat.json"
    broken.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(bootstrap, "BUNDLED_CATALOG", broken)
    monkeypatch.setattr(selftest, "FORBIDDEN_MODULES", ())
    report = selftest.run_self_test(tmp_path / "d")
    assert report["ok"] is False
    assert report["contrôles"][0]["nom"] == "Catalogue livré" and not report["contrôles"][0]["ok"]


def test_self_test_rejects_unsealed_catalog(qapp, tmp_path, monkeypatch):
    import app.bootstrap as bootstrap
    payload = json.loads(bootstrap.BUNDLED_CATALOG.read_text(encoding="utf-8"))
    payload.pop("integrity")                                  # valide, mais plus scellé
    unsealed = tmp_path / "cat.json"
    unsealed.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(bootstrap, "BUNDLED_CATALOG", unsealed)
    monkeypatch.setattr(selftest, "FORBIDDEN_MODULES", ())
    report = selftest.run_self_test(tmp_path / "d")
    first = report["contrôles"][0]
    assert report["ok"] is False and first["ok"] is False and "non scellé" in first["détail"]


def test_self_test_entry_point_uses_given_folder(qapp, tmp_path, monkeypatch):
    monkeypatch.delenv(paths.ENV_DATA_DIR, raising=False)
    monkeypatch.setattr(selftest, "FORBIDDEN_MODULES", ())
    assert entry.self_test([str(tmp_path / "x")]) == 0
    assert (tmp_path / "x" / selftest.RESULT_FILE).exists()
    assert (tmp_path / "x" / "logs" / "app.log").exists()      # le journal suit le dossier de test
    assert entry.self_test([]) == 2


def test_self_test_online_option_downloads_one_icon(qapp, tmp_path, monkeypatch):
    from app.infra import web_fetch
    calls = []
    icon = (b'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">'
            b'<rect width="64" height="64" fill="#3979ed"/></svg>')
    monkeypatch.setattr(web_fetch, "fetch", lambda url, max_bytes: calls.append(url) or
                        web_fetch.Fetched(url, "image/svg+xml", icon))
    monkeypatch.setattr(selftest, "FORBIDDEN_MODULES", ())
    offline = selftest.run_self_test(tmp_path / "a")
    assert calls == [] and len(offline["contrôles"]) == selftest.EXPECTED_CHECKS
    report = selftest.run_self_test(tmp_path / "b", online=True)
    assert report["ok"] and report["contrôles"][-1]["nom"] == "Source d'images en ligne"
    assert calls == ["https://cdn.jsdelivr.net/npm/@zerobertoo/r6operators@2.0.0/dist/icons/ace.svg"]
    assert entry.self_test([str(tmp_path / "c"), "--autre"]) == 2


def test_legacy_path_ignored_in_executable(monkeypatch):
    assert paths.legacy_database_path() is not None
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert paths.legacy_database_path() is None


# --- exécutable --------------------------------------------------------------------------------

@pytest.mark.parametrize("dest, kept", [
    ("PySide6/plugins/imageformats/qjpeg.dll", True),
    ("PySide6/plugins/imageformats/qwebp.dll", True),
    ("PySide6/plugins/imageformats/qtiff.dll", False),
    ("PySide6/plugins/imageformats/qpdf.dll", False),
    ("PySide6/plugins/platforms/qwindows.dll", True),
    ("PySide6/plugins/platforms/qoffscreen.dll", False),
    ("PySide6/plugins/styles/qmodernwindowsstyle.dll", False),
    ("PySide6/plugins/iconengines/qsvgicon.dll", False),
    ("PySide6/translations/qtbase_fr.qm", True),
    ("PySide6/translations/qtbase_de.qm", False),
    ("PySide6\\Qt6Network.dll", False),
    ("PySide6/opengl32sw.dll", False),
    ("libssl-3.dll", True),                       # HTTPS de la recherche d'images
    ("PySide6/Qt6Svg.dll", True),                 # icônes SVG
    ("PySide6/Qt6Widgets.dll", True),
    ("python312.dll", True),
])
def test_keep_binary(dest, kept):
    assert build_exe.keep_binary(dest) is kept


@pytest.mark.parametrize("version, expected", [
    ("0.5.0", (0, 5, 0, 0)), ("1.2", (1, 2, 0, 0)), ("0.3.0a5", (0, 3, 0, 0)), ("2.10.3", (2, 10, 3, 0)),
])
def test_version_tuple(version, expected):
    assert build_exe.version_tuple(version) == expected


def test_version_info_marks_unofficial_tool(tmp_path):
    out = tmp_path / "v.txt"
    build_exe.write_version_info("0.5.0", out)
    text = out.read_text(encoding="utf-8")
    assert "filevers=(0, 5, 0, 0)" in text and "'ProductVersion', '0.5.0'" in text
    assert "StringStruct('LegalCopyright', \"Outil non officiel" in text
    assert "(outil non officiel)" in text                               # description du fichier
    assert "ubisoft" not in text.lower()


def _fake_licenses(folder: Path) -> None:
    folder.mkdir(parents=True)
    for name, start in build_exe.REQUIRED_LICENSES.items():
        (folder / name).write_text(f"{start}\n…", encoding="utf-8")


def test_check_licenses(tmp_path):
    assert build_exe.check_licenses(tmp_path / "none") == [
        f"licence manquante : {n}" for n in build_exe.REQUIRED_LICENSES]
    _fake_licenses(tmp_path / "lic")
    assert build_exe.check_licenses(tmp_path / "lic") == []
    (tmp_path / "lic" / "gpl-3.0.txt").write_text("autre chose", encoding="utf-8")
    assert build_exe.check_licenses(tmp_path / "lic") == ["licence inattendue : gpl-3.0.txt"]


def test_project_license_texts_present():
    assert build_exe.check_licenses(build_exe.LICENSES_SRC) == []


def _fake_dist(root: Path) -> Path:
    dist = root / "R6ProfileManager"
    (dist / "_internal" / "app" / "resources").mkdir(parents=True)
    (dist / "_internal" / "PySide6" / "plugins" / "imageformats").mkdir(parents=True)
    (dist / build_exe.EXE_NAME).write_bytes(b"MZ")
    (dist / "_internal" / "app" / "resources" / "r6_catalog.json").write_text("{}", encoding="utf-8")
    (dist / "_internal" / "app" / "resources" / "image_sources").mkdir()
    (dist / "_internal" / "app" / "resources" / "image_sources" / "r6_loadout_db.json").write_text("{}", encoding="utf-8")
    (dist / "_internal" / "app" / "resources" / "image_sources" / "r6data_attachments.json").write_text("{}", encoding="utf-8")
    (dist / "_internal" / "PySide6" / "plugins" / "imageformats" / "qjpeg.dll").write_bytes(b"x")
    _fake_licenses(dist / "licenses")
    (dist / "THIRD_PARTY_LICENSES.md").write_text("x", encoding="utf-8")
    (dist / "LISEZ-MOI.txt").write_text("x", encoding="utf-8")
    for name in build_exe.REQUIRED_FILES:
        (dist / "_internal" / name).write_bytes(b"x")
    return dist


def test_verify_dist_accepts_clean_folder(tmp_path):
    assert build_exe.verify_dist(_fake_dist(tmp_path)) == []


@pytest.mark.parametrize("damage, expected", [
    (lambda d: (d / build_exe.EXE_NAME).unlink(), "R6ProfileManager.exe absent"),
    (lambda d: (d / "_internal" / "app" / "resources" / "r6_catalog.json").unlink(), "catalogue livré : 0"),
    (lambda d: (d / "_internal" / "app" / "resources" / "image_sources" / "r6_loadout_db.json").unlink(),
     "table de correspondance absente : r6_loadout_db.json"),
    (lambda d: (d / "_internal" / "app" / "resources" / "image_sources" / "r6data_attachments.json").unlink(),
     "table de correspondance absente : r6data_attachments.json"),
    (lambda d: (d / "licenses" / "lgpl-3.0.txt").unlink(), "licence manquante : lgpl-3.0.txt"),
    (lambda d: (d / "LISEZ-MOI.txt").unlink(), "LISEZ-MOI.txt absent"),
    (lambda d: (d / "_internal" / "Qt6Svg.dll").unlink(), "nécessaire absent : Qt6Svg.dll"),
    (lambda d: (d / "_internal" / "libssl-3.dll").unlink(), "nécessaire absent : libssl-3.dll"),
    (lambda d: (d / "_internal" / "Qt6Network.dll").write_bytes(b"x"), "fichier interdit"),
    (lambda d: (d / "r6_profiles.db").write_bytes(b"x"), "donnée utilisateur"),
    (lambda d: (d / "_internal" / "PySide6" / "plugins" / "imageformats" / "qtiff.dll").write_bytes(b"x"),
     "décodeur d'image non prévu"),
    (lambda d: (d / "_internal" / ("a" * 150)).write_bytes(b""), "chemin interne trop long"),
])
def test_verify_dist_rejects(tmp_path, damage, expected):
    dist = _fake_dist(tmp_path)
    damage(dist)
    problems = build_exe.verify_dist(dist)
    assert any(expected in p for p in problems), problems


def test_checksums_cover_every_file(tmp_path):
    dist = _fake_dist(tmp_path)
    sums = build_exe.write_checksums(dist).read_text(encoding="utf-8").splitlines()
    files = sorted(p.relative_to(dist).as_posix() for p in dist.rglob("*")
                   if p.is_file() and p.name != "SHA256SUMS.txt")
    assert sorted(line.split("  ", 1)[1] for line in sums) == files
    assert all(len(line.split("  ", 1)[0]) == 64 for line in sums)


def test_readme_points_to_user_data_and_licenses():
    text = build_exe.readme("0.5.0")
    assert "%LOCALAPPDATA%\\R6ProfileManager" in text and "--self-test" in text
    assert "LGPL v3" in text and "non officiel" in text


def test_spec_is_windowed_folder_build():
    assert "exclude_binaries=True" in SPEC and "COLLECT(" in SPEC        # mode dossier
    assert SPEC.count("upx=False") == 2 and "upx=True" not in SPEC        # EXE et COLLECT
    assert 'R6PM_BUILD_CONSOLE") == "1"' in SPEC                          # fenêtrée par défaut
    assert "r6_catalog.json" in SPEC and "r6_loadout_db.json" in SPEC and "r6data_attachments.json" in SPEC and "keep_binary" in SPEC


# --- icône -------------------------------------------------------------------------------------

def test_ico_header_and_entries(tmp_path):
    images = [b"\x89PNG" + bytes([s % 256 + 1]) * 10 for s in (16, 256)]
    out = tmp_path / "a.ico"
    make_icon.write_ico(out, images, sizes=(16, 256))
    data = out.read_bytes()
    assert struct.unpack("<HHH", data[:6]) == (0, 1, 2)
    w0, h0, *_rest, size0, off0 = struct.unpack("<BBBBHHII", data[6:22])
    w1, *_rest1, size1, off1 = struct.unpack("<BBBBHHII", data[22:38])
    assert (w0, h0, w1) == (16, 16, 0)                      # 0 = 256 px
    assert data[off0:off0 + size0] == images[0] and data[off1:off1 + size1] == images[1]


def test_project_icon_present():
    ico = (ROOT / "packaging" / "app.ico").read_bytes()
    entries = make_icon.read_ico(ico)                        # icône fournie par l'utilisateur (V0.8)
    assert set(entries) == {16, 24, 32, 48, 64, 128, 256}
    assert (ROOT / "app" / "resources" / "app_icon.png").read_bytes() == entries[256]   # fenêtre = même image


@pytest.mark.parametrize("damage, message", [
    (lambda d: b"PK" + d[2:], "pas un fichier ICO"),
    (lambda d: d[:6] + bytes([17]) + d[7:], "PNG carré"),                       # 16 px annoncé en 17x16
    (lambda d: d[:200], "PNG carré"),                                            # fichier tronqué
])
def test_icon_import_rejects_damaged_files(damage, message):
    ico = (ROOT / "packaging" / "app.ico").read_bytes()
    with pytest.raises(ValueError, match=message):
        make_icon.read_ico(damage(ico))


def test_icon_import_requires_the_main_sizes(tmp_path):
    images = [make_icon.png_bytes(make_icon.render(s)) for s in (16, 32)]
    make_icon.write_ico(tmp_path / "petit.ico", images, sizes=(16, 32))
    with pytest.raises(ValueError, match="tailles manquantes"):
        make_icon.read_ico((tmp_path / "petit.ico").read_bytes())


def test_icon_import_writes_nothing_when_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(make_icon, "ICO", tmp_path / "app.ico")
    monkeypatch.setattr(make_icon, "PNG", tmp_path / "app_icon.png")
    (tmp_path / "faux.ico").write_bytes(b"\x00\x00\x01\x00\x01\x00" + b"\x00" * 30)
    assert make_icon.main(["--from", str(tmp_path / "faux.ico")]) == 1
    assert not (tmp_path / "app.ico").exists() and not (tmp_path / "app_icon.png").exists()


# --- installateur ------------------------------------------------------------------------------

def _section(name: str) -> str:
    start = ISS.index(f"[{name}]")
    nxt = ISS.find("\n[", start + 1)
    return ISS[start: nxt if nxt != -1 else None]


def test_installer_is_per_user_without_admin():
    setup = _section("Setup")
    assert "PrivilegesRequired=lowest" in setup
    assert r"DefaultDirName={localappdata}\Programs" in setup
    assert "ArchitecturesAllowed=x64compatible" in setup and "MinVersion=10.0" in setup
    assert "InfoBeforeFile=installer_notice_fr.txt" in setup
    assert build_installer.APP_ID in "{" + setup.split("AppId={", 1)[1].split("\n", 1)[0]


def test_installer_never_touches_user_data():
    assert "UninstallDelete" not in ISS
    assert "R6ProfileManager\\" not in _section("InstallDelete").replace("{app}", "")
    assert r'Name: "{app}\_internal"' in _section("InstallDelete")
    assert "conservées" in _section("Messages")


def test_installer_shortcuts_and_language():
    assert r"compiler:Languages\French.isl" in _section("Languages")
    icons = _section("Icons")
    assert "{autoprograms}" in icons and "Tasks: desktopicon" in icons
    assert "Flags: unchecked" in _section("Tasks")
    assert "skipifsilent" in _section("Run")


def test_installer_notice_mentions_limits():
    notice = (ROOT / "packaging" / "installer_notice_fr.txt").read_text(encoding="utf-8-sig")
    for needle in ("non officiel", "hors ligne", "%LOCALAPPDATA%\\R6ProfileManager", "LGPL v3",
                   "SmartScreen", "SHA-256", "cdn.jsdelivr.net", "seulement quand tu les lances",
                   "github.com/q3tra/R6-Profile-Manager", "rien n'est vérifié au démarrage"):
        assert needle in notice
    assert all(line.startswith(("- ", " ")) or not line or line[0].isupper() for line in notice.splitlines())


def test_find_iscc_respects_override(tmp_path, monkeypatch):
    fake = tmp_path / "ISCC.exe"
    fake.write_bytes(b"")
    monkeypatch.setenv("ISCC", str(fake))
    assert build_installer.find_iscc() == fake
    monkeypatch.setenv("ISCC", str(tmp_path / "absent.exe"))
    monkeypatch.setattr(build_installer, "ISCC_CANDIDATES", ())
    assert build_installer.find_iscc() is None
