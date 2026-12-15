"""Lot F : réglages, sauvegardes et restauration guidée, journal (Q4), dépendances (Q5), hors ligne (Q10)."""
import ast
import json
import logging
import re
import shutil
import socket
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QDesktopServices, QImage

import app.services.backup_service as backup_service
from app.bootstrap import build_context
from app.domain.errors import DomainError, ValidationError
from app.domain.models import PresetFilter
from app.infra.backups import list_daily
from app.infra.migrations import LATEST_VERSION
from app.infra.paths import backups_dir_for
from app.services.catalog_import_service import parse_catalog
from app.services.exchange_service import ImportStrategy
from app.ui.main_window import MainWindow

from .conftest import make_v02_database
from .test_attachments import catalog_with_attachments

ROOT = Path(__file__).resolve().parents[1]


def names(ctx):
    return sorted(p.name for p in ctx.presets.search())


class Clock:
    """Horloge des sauvegardes manuelles : une seconde de plus à chaque appel."""
    def __init__(self, start: datetime = datetime(2026, 12, 14, 10, 0, 0)):
        self.now = start

    def __call__(self):
        self.now += timedelta(seconds=1)
        return self.now


# --- Réglages ----------------------------------------------------------------------------------

def test_library_sort_is_validated_and_defaults_safely(ctx):
    assert ctx.settings.library_sort() == "recent"
    ctx.settings.set_library_sort("operator")
    assert ctx.settings.library_sort() == "operator"
    with pytest.raises(ValidationError):
        ctx.settings.set_library_sort("DROP TABLE")
    with ctx.db.connection() as conn:                                   # base modifiée à la main
        conn.execute("UPDATE settings SET value = 'n importe quoi' WHERE key = 'library.sort'")
    assert ctx.settings.library_sort() == "recent"


@pytest.mark.parametrize("bad", [0, 61, True, "5", 2.5])
def test_backup_keep_is_bounded(ctx, bad):
    with pytest.raises(ValidationError):
        ctx.settings.set_backup_keep(bad)
    assert ctx.settings.backup_keep() == 10


def test_backup_keep_is_used_at_startup(tmp_path):
    db = tmp_path / "isolated" / "r6.db"
    ctx = build_context(db, today=date(2026, 1, 1))
    folder = backups_dir_for(db) / "daily"
    for day in range(2, 13):
        (folder / f"r6_profiles-2026-01-{day:02d}.db").write_bytes(b"")
    ctx.settings.set_backup_keep(3)
    build_context(db, today=date(2026, 1, 20))
    assert [p.name for p in list_daily(backups_dir_for(db))] == [
        "r6_profiles-2026-01-11.db", "r6_profiles-2026-01-12.db", "r6_profiles-2026-01-20.db"]
    with ctx.db.connection() as conn:
        conn.execute("UPDATE settings SET value = '-4' WHERE key = 'backup.keep_daily'")
    assert ctx.settings.backup_keep() == 10                             # valeur invalide : défaut


def test_sort_choice_survives_a_restart(qtbot, tmp_path):
    db = tmp_path / "r6.db"
    win = MainWindow(build_context(db))
    qtbot.addWidget(win)
    win.library.sort_combo.setCurrentIndex(win.library.sort_combo.findData("name"))
    again = MainWindow(build_context(db))
    qtbot.addWidget(again)
    assert again.library.sort_combo.currentData() == "name"
    assert again.library.current_filter().sort == "name"


# --- Sauvegardes : liste et sauvegarde manuelle -------------------------------------------------

@pytest.fixture
def backups(ctx):
    ctx.backups.clock = Clock()
    return ctx.backups


def test_backups_are_listed_by_kind_and_date(ctx, backups, draft):
    ctx.presets.create(draft("A"))
    manual = backups.create_manual()
    root = backups.backups_dir
    shutil.copy(manual, root / "r6_profiles-v5-20261201-080000.db")
    (root / "daily").mkdir(exist_ok=True)
    shutil.copy(manual, root / "daily" / "r6_profiles-2026-12-10.db")
    (root / "notes.txt").write_text("à ignorer", encoding="utf-8")
    (root / "manual" / "copie perso.db").write_bytes(b"")
    entries = backups.list()
    kinds = [(e.kind, e.created) for e in entries]
    assert ("manual", datetime(2026, 12, 14, 10, 0, 1)) in kinds
    assert ("migration", datetime(2026, 12, 1, 8, 0, 0)) in kinds and ("daily", datetime(2026, 12, 10)) in kinds
    assert [e.created for e in entries] == sorted((e.created for e in entries), reverse=True)
    assert all(e.path.name not in ("notes.txt", "copie perso.db") for e in entries)
    found = next(e for e in entries if e.path == manual)
    assert found.presets == 1 and found.schema_version == LATEST_VERSION and found.restorable


def test_unusable_backups_are_flagged(ctx, backups):
    root = backups.backups_dir
    root.mkdir(parents=True, exist_ok=True)
    (root / "r6_profiles-v1-20260101-000000.db").write_bytes(b"ceci n'est pas une base SQLite" * 100)
    newer = root / "r6_profiles-v9-20260102-000000.db"
    conn = sqlite3.connect(newer)
    conn.execute(f"PRAGMA user_version = {LATEST_VERSION + 1}")
    conn.execute("CREATE TABLE presets(id INTEGER)")
    conn.close()
    problems = {e.path.name: e.problem for e in backups.list()}
    assert "illisible" in problems["r6_profiles-v1-20260101-000000.db"]
    assert "plus récente" in problems[newer.name]


def test_manual_backups_get_unique_names(backups):
    backups.clock = lambda: datetime(2026, 12, 14, 10, 0, 0)
    first, second = backups.create_manual(), backups.create_manual()
    assert first != second and first.exists() and second.exists()


# --- Restauration --------------------------------------------------------------------------------

def test_restore_brings_back_the_saved_state_and_can_be_undone(ctx, backups, draft):
    a = ctx.presets.create(draft("A", notes="v1"))
    ctx.presets.update(a, draft("A", notes="v2"))
    snapshot = backups.create_manual()
    ctx.presets.create(draft("B"))
    ctx.presets.delete(a)
    result = backups.restore(snapshot)
    assert names(ctx) == ["A"] and ctx.presets.trashed() == []
    assert [r.reason for r in ctx.presets.history(a)] == ["update", "create"]   # historique restauré
    assert result.safety_copy.exists() and "avant-restauration" in result.safety_copy.name
    backups.restore(result.safety_copy)                                    # annuler la restauration
    assert names(ctx) == ["B"] and [p.name for p in ctx.presets.trashed()] == ["A"]


def test_restoring_an_old_backup_migrates_it_and_reinstalls_the_catalog(ctx, backups):
    old = backups.backups_dir / "r6_profiles-v0-20250101-120000.db"
    make_v02_database(old, "INSERT INTO presets(name, operator_id, weapon_id, optic) VALUES ('Ancien', 1, 1, 'Holo');")
    invalidations = ctx.catalog.stats.invalidations
    ctx.catalog.operators()
    backups.restore(old)
    assert names(ctx) == ["Ancien"]
    with ctx.db.connection() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == LATEST_VERSION
    assert ctx.catalog.stats.invalidations > invalidations              # cache du catalogue vidé
    assert len(ctx.catalog.operators()) > 4 and ctx.catalog.info() is not None   # catalogue livré remis


def test_restore_never_leaves_a_stale_catalog_cache(ctx, backups):
    bundled = ctx.catalog.info().catalog_version
    snapshot = backups.create_manual()                                   # base avec le catalogue livré
    ctx.catalog_import.apply(parse_catalog(catalog_with_attachments()))  # puis un catalogue plus récent
    assert ctx.catalog.info().catalog_version == "2027.1.1"              # mis en cache
    backups.restore(snapshot)                                            # rien à réinstaller ensuite
    assert ctx.catalog.info().catalog_version == bundled


@pytest.mark.parametrize("case", ["outside", "foreign_name", "newer", "corrupt"])
def test_unsafe_restores_are_refused_without_touching_data(ctx, backups, draft, tmp_path, case):
    ctx.presets.create(draft("Actuel"))
    good = backups.create_manual()
    if case == "outside":
        target = tmp_path / "ailleurs" / good.name
        target.parent.mkdir()
        shutil.copy(good, target)
    elif case == "foreign_name":
        target = backups.manual_dir / "ma-base.db"
        shutil.copy(good, target)
    elif case == "newer":
        target = backups.manual_dir / "r6_profiles-manuel-20990101-000000.db"
        shutil.copy(good, target)
        conn = sqlite3.connect(target)
        conn.execute(f"PRAGMA user_version = {LATEST_VERSION + 1}")
        conn.close()
    else:
        # Endommagée en fin de fichier seulement : la liste et le comptage des presets restent lisibles,
        # seul le contrôle d'intégrité complet voit le problème.
        target = backups.manual_dir / "r6_profiles-manuel-20990101-000001.db"
        shutil.copy(good, target)
        conn = sqlite3.connect(target)
        conn.execute("CREATE TABLE remplissage(x BLOB)")
        conn.executemany("INSERT INTO remplissage VALUES (?)", [(b"z" * 3000,) for _ in range(60)])
        conn.commit()
        conn.close()
        data = bytearray(target.read_bytes())
        data[-40_000:] = b"\x00" * 40_000
        target.write_bytes(bytes(data))
        assert backup_service.inspect_backup(target)[2] is None
    before = len(list(backups.manual_dir.iterdir()))
    with pytest.raises(ValidationError):
        backups.restore(target)
    assert names(ctx) == ["Actuel"]
    assert len(list(backups.manual_dir.iterdir())) == before             # pas de copie de sécurité inutile


def test_failed_restore_puts_the_previous_state_back(ctx, backups, draft, monkeypatch):
    ctx.presets.create(draft("Ancien"))
    snapshot = backups.create_manual()
    ctx.presets.create(draft("Récent"))

    def broken_migrate(*args, **kwargs):
        raise RuntimeError("disque plein")
    monkeypatch.setattr(backup_service, "migrate", broken_migrate)
    with pytest.raises(DomainError, match="n'a pas été modifiée"):
        backups.restore(snapshot)
    assert names(ctx) == ["Ancien", "Récent"]


# --- Page Paramètres ---------------------------------------------------------------------------

@pytest.fixture
def window(qtbot, ctx):
    # Partir de maintenant : la sauvegarde quotidienne du jour (date réelle) doit rester plus ancienne.
    ctx.backups.clock = Clock(datetime.now().replace(microsecond=0))
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    page = win.settings
    page.answer = True
    page.confirm = lambda title, text: page.answer
    page.messages = []
    page.inform = page.warn = lambda title, text: page.messages.append(title)
    win.library.confirm = lambda title, text: True
    return win


def test_settings_page_shows_data_and_creates_backups(window, ctx, draft):
    ctx.presets.create(draft("A"))
    window.tabs.setCurrentWidget(window.settings)                          # relu à l'affichage
    page = window.settings
    assert "1 preset(s)" in page.counts_label.text() and str(ctx.db.path) in page.db_label.text()
    assert "Python" in page.about_label.text() and "SQLite" in page.about_label.text()
    count = page.backup_list.count()
    page.backup_now()
    assert page.backup_list.count() == count + 1 and "Manuelle" in page.backup_list.item(0).text()
    page.keep_spin.setValue(4)
    assert ctx.settings.backup_keep() == 4


def test_restore_from_the_settings_page_reloads_every_page(window, ctx, draft):
    page, library = window.settings, window.library
    ctx.presets.create(draft("Gardé"))
    ctx.settings.set_library_sort("name")
    ctx.backups.create_manual()
    ctx.presets.create(draft("Après"))
    ctx.settings.set_library_sort("operator")
    library.refresh_list()
    page.refresh()
    page.backup_list.setCurrentRow(0)
    page.answer = False
    assert not page.restore_selected() and library.preset_list.count() == 2
    page.answer = True
    assert page.restore_selected()
    assert library.preset_list.count() == 1 and library.sort_combo.currentData() == "name"
    assert page.messages[-1] == "Sauvegarde restaurée" and "SAUVEGARDE RESTAURÉE" in window.status.text()


def test_restore_asks_before_discarding_unsaved_edits(window, ctx, draft):
    ctx.presets.create(draft("A"))
    ctx.backups.create_manual()
    window.library.name.setText("saisie en cours")
    window.library.confirm = lambda title, text: False
    window.settings.refresh()
    assert not window.settings.restore_selected()
    assert window.library.name.text() == "saisie en cours"


def test_folders_are_opened_as_local_files_only(window, monkeypatch):
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    page = window.settings
    for button in page.findChildren(type(page.backup_now_btn)):
        if button.text().startswith("Ouvrir"):
            button.click()
    assert len(opened) == 3 and all(url.isLocalFile() for url in opened)


# --- Journal (Q4) ------------------------------------------------------------------------------

def test_log_has_counts_but_never_preset_content(ctx, draft, tmp_path, caplog):
    caplog.set_level(logging.INFO)
    pid = ctx.presets.create(draft("Zorglub-Secret", notes="note-privée-42", tags=("tag-intime",)))
    ctx.presets.update(pid, draft("Zorglub-Secret", notes="note-privée-43"))
    ctx.exchange.export(tmp_path / "out.json")
    ctx.exchange.apply(ctx.exchange.analyze(tmp_path / "out.json"), ImportStrategy.ADD)
    ctx.catalog_import.apply(parse_catalog(catalog_with_attachments()))
    ctx.backups.create_manual()
    ctx.presets.delete(pid)
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "Export de presets : 1 écrit(s)" in text and "1 ajouté(s)" in text and "Catalogue 2027.1.1" in text
    for secret in ("Zorglub", "note-privée", "tag-intime", "out.json"):
        assert secret not in text


# --- Dépendances (Q5) --------------------------------------------------------------------------

def test_lock_file_pins_every_dependency_with_hashes():
    lock = (ROOT / "requirements.lock").read_text(encoding="utf-8")
    entries = re.findall(r"^([a-z0-9][a-z0-9._-]*)==([^\s\\]+)", lock, re.M)
    assert {name for name, _ in entries} == {"pyside6-essentials", "shiboken6"}
    blocks = re.split(r"^(?=[a-z0-9])", lock, flags=re.M)
    for block in (b for b in blocks if "==" in b):
        assert re.search(r"--hash=sha256:[0-9a-f]{64}", block), block.splitlines()[0]
    wanted = [line.split(">")[0].split("=")[0].strip().lower() for line in
              (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
              if line.strip() and not line.startswith("#")]
    assert wanted == ["pyside6-essentials"]


# --- Hors ligne (Q10) --------------------------------------------------------------------------

NETWORK_MODULES = {"socket", "ssl", "http", "urllib", "urllib3", "requests", "httpx", "aiohttp", "ftplib",
                   "smtplib", "poplib", "imaplib", "telnetlib", "xmlrpc", "websocket", "websockets",
                   "webbrowser", "asyncio", "socketserver"}
NETWORK_QT = ("QtNetwork", "QtWebEngine", "QtWebSockets", "QtWebChannel", "QtWebView", "QtRemoteObjects",
              "QtHttpServer")


NETWORK_ALLOWED = {Path("app/infra/web_fetch.py")}    # recherche d'images, lancée par l'utilisateur seulement


def test_no_network_module_is_imported_by_the_app():
    offenders = []
    for path in (ROOT / "app").rglob("*.py"):
        if path.relative_to(ROOT) in NETWORK_ALLOWED:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            modules = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                modules = [node.module] + [f"{node.module}.{alias.name}" for alias in node.names]
            for module in modules:
                if module.split(".")[0] in NETWORK_MODULES or any(q in module for q in NETWORK_QT):
                    offenders.append(f"{path.relative_to(ROOT)}: {module}")
        text = path.read_text(encoding="utf-8")
        for call in re.findall(r"openUrl\(([^)]*\))", text):
            if not call.startswith("QUrl.fromLocalFile("):
                offenders.append(f"{path.relative_to(ROOT)}: openUrl({call}")
    assert offenders == []


def test_everything_works_with_the_network_blocked(qtbot, tmp_path, monkeypatch):
    attempts = []

    def blocked(*args, **kwargs):
        attempts.append(args)
        raise OSError("réseau bloqué par le test")
    for name in ("create_connection", "getaddrinfo", "gethostbyname"):
        monkeypatch.setattr(socket, name, blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)

    ctx = build_context(tmp_path / "r6.db")
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    op = ctx.catalog.operators()[0]
    from app.domain.models import PresetDraft
    pid = ctx.presets.create(PresetDraft("Hors ligne", op.id, ctx.catalog.weapons_for(op.id)[0].id))
    image = QImage(32, 32, QImage.Format_RGB32)
    image.fill(QColor("#123456"))
    image.save(str(tmp_path / "img.webp"), "WEBP")
    ctx.images.set_image("preset", pid, tmp_path / "img.webp")
    ctx.exchange.export(tmp_path / "out.json")
    ctx.exchange.apply(ctx.exchange.analyze(tmp_path / "out.json"), ImportStrategy.ADD)
    snapshot = ctx.backups.create_manual()
    ctx.backups.restore(snapshot)
    for index in range(win.tabs.count()):
        win.tabs.setCurrentIndex(index)
    win.library.refresh_list()
    assert ctx.presets.search(PresetFilter(text="hors ligne")) and attempts == []
    json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
