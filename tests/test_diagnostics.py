"""Lot G : profil de diagnostic (Q7) — mode désactivé par défaut, mesures, rapport sans donnée personnelle."""
import logging
import sqlite3
from pathlib import Path

import pytest
from PySide6.QtCore import QTimer

from app.bootstrap import build_context
from app.domain.errors import ValidationError
from app.infra import paths
from app.infra.diagnostics import DIAG, Diagnostics, StartupTimer, measured
from app.services.diagnostic_service import Scrubber
from app.ui.main_window import MainWindow

SECRET_NAME = "Zorglub-Secret"
SECRET_TAG = "tag-intime"
SECRET_NOTE = "note-privée-42"


@pytest.fixture(autouse=True)
def _reset_diag():
    yield
    DIAG.enabled = False
    DIAG.reset()


def diag_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("[diag]")]


# --- Mode diagnostic -----------------------------------------------------------------------------

def test_disabled_by_default_and_measures_nothing(ctx, draft, tmp_path, caplog):
    caplog.set_level(logging.INFO)
    assert ctx.settings.diagnostics_enabled() is False and DIAG.enabled is False

    def no_clock():
        raise AssertionError("horloge lue alors que le mode est désactivé")

    DIAG.clock = no_clock
    try:
        ctx.presets.create(draft("A"))
        ctx.presets.search()
        ctx.exchange.export(tmp_path / "out.json")
        ctx.backups.create_manual()
    finally:
        DIAG.clock = Diagnostics().clock
    assert DIAG.operations == {} and diag_lines(caplog) == []


def test_enabled_measures_operations_and_logs(ctx, draft, tmp_path, caplog):
    caplog.set_level(logging.INFO)
    ctx.settings.set_diagnostics_enabled(True)
    ctx.presets.create(draft("A"))
    ctx.presets.search()
    ctx.presets.search()
    ctx.exchange.export(tmp_path / "out.json")
    assert DIAG.operations["presets.recherche"].count == 2
    assert DIAG.operations["presets.export"].count == 1
    lines = diag_lines(caplog)
    assert any(line.startswith("[diag] presets.recherche : ") and line.endswith(" ms") for line in lines)
    ctx.settings.set_diagnostics_enabled(False)
    ctx.presets.search()
    assert DIAG.operations["presets.recherche"].count == 2


def test_new_diagnostics_object_starts_disabled():
    d = Diagnostics()
    assert d.enabled is False and d.operations == {}


def test_choice_persists_and_startup_phases_are_logged(tmp_path, caplog):
    db = tmp_path / "r6.db"
    build_context(db).settings.set_diagnostics_enabled(True)
    DIAG.enabled = False                       # nouveau processus : l'état en mémoire est perdu
    caplog.set_level(logging.INFO)
    again = build_context(db)
    assert DIAG.enabled is True and again.settings.diagnostics_enabled() is True
    phases = [phase for phase, _ in again.startup.phases]
    assert phases == ["migrations", "sauvegarde du jour", "catalogue", "corbeille", "images"]
    assert any(line.startswith("[diag] démarrage, catalogue : ") for line in diag_lines(caplog))
    again.settings.set_diagnostics_enabled(False)
    DIAG.enabled = True                        # état en mémoire contraire à la base
    assert build_context(db).settings.diagnostics_enabled() is False and DIAG.enabled is False


@pytest.mark.parametrize("stored", ["oui", "true", "", "2"])
def test_unexpected_stored_value_means_disabled(tmp_path, stored):
    db = tmp_path / "r6.db"
    build_context(db)
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO settings(key, value) VALUES ('diagnostics.enabled', ?)", (stored,))
    assert build_context(db).settings.diagnostics_enabled() is False and DIAG.enabled is False


def test_set_enabled_rejects_non_boolean(ctx):
    with pytest.raises(ValidationError):
        ctx.settings.set_diagnostics_enabled(1)
    assert ctx.settings.diagnostics_enabled() is False


def test_failed_operation_is_still_measured():
    DIAG.enabled = True

    @measured("test.echec")
    def boom():
        raise RuntimeError("x")

    with pytest.raises(RuntimeError):
        boom()
    assert DIAG.operations["test.echec"].count == 1


def test_stats_and_startup_timer_use_their_clock():
    ticks = iter([0.0, 0.010, 0.030, 0.100, 0.0, 0.002])
    d = Diagnostics(clock=lambda: next(ticks))
    d.enabled = True
    with d.measure("op"):
        pass
    with d.measure("op"):
        pass
    stats = d.operations["op"]
    assert stats.count == 2 and stats.max_ms == pytest.approx(70.0) and stats.mean_ms == pytest.approx(40.0)
    t = StartupTimer(clock=lambda: next(ticks))
    t.lap("une phase")
    assert t.phases == [("une phase", pytest.approx(2.0))] and t.total_ms == pytest.approx(2.0)


# --- Rapport -------------------------------------------------------------------------------------

def test_counts_are_exact(ctx, draft):
    a = ctx.presets.create(draft("A", tags=("x",)))
    ctx.presets.create(draft("B"))
    ctx.presets.create(draft("C"))
    ctx.presets.delete(a)
    counts = dict(ctx.diagnostics.snapshot().counts)
    with ctx.db.connection() as conn:
        revisions = conn.execute("SELECT COUNT(*) FROM preset_revisions").fetchone()[0]
    assert counts["Presets"] == 2 and counts["Presets dans la corbeille"] == 1
    assert counts["Versions enregistrées"] == revisions > 0
    assert counts["Étiquettes"] == 1
    assert counts["Opérateurs"] == len(ctx.catalog.operators(include_inactive=True))


def test_storage_counts_images_and_thumbnails_apart(ctx, draft, tmp_path):
    from PySide6.QtGui import QColor, QImage
    img = QImage(64, 64, QImage.Format_RGB32)
    img.fill(QColor("#3366ff"))
    src = tmp_path / "pic.png"
    img.save(str(src))
    pid = ctx.presets.create(draft("A"))
    sha = ctx.images.set_image("preset", pid, src)
    ctx.images.thumbnail(sha, 96)
    storage = {u.label: u for u in ctx.diagnostics.snapshot().storage}
    assert storage["Images"].files == 1 and storage["Vignettes"].files == 1
    assert storage["Base"].size > 0 and storage["Sauvegardes"].files >= 1


def _fake_user_environment(monkeypatch, tmp_path: Path) -> Path:
    home = tmp_path / "Users" / "Bobinette"
    monkeypatch.setenv("USERNAME", "Bobinette")
    monkeypatch.setenv("COMPUTERNAME", "PC-DE-BOBINETTE")
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr("getpass.getuser", lambda: "Bobinette")
    return home


def test_report_contains_no_personal_data(ctx, draft, tmp_path, monkeypatch):
    home = _fake_user_environment(monkeypatch, tmp_path)
    ctx.presets.create(draft(SECRET_NAME, notes=SECRET_NOTE, tags=(SECRET_TAG,)))
    log_dir = paths.logs_dir_for(ctx.db.path)
    log_dir.mkdir(parents=True, exist_ok=True)
    # Journal simulant les pires cas : chemins personnels, nom de compte, nom de preset échappé dans une erreur.
    (log_dir / "app.log").write_text(
        f"INFO Démarrage, journal : {log_dir / 'app.log'}\n"
        f"INFO Sauvegarde : {str(ctx.db.path).replace(chr(92), '/')}\n"
        f"ERROR Lecture impossible : {home / 'Documents' / 'export.json'}\n"
        f"ERROR session de bobinette sur PC-DE-BOBINETTE\n"
        f"ERROR ValueError: preset « {SECRET_NAME} » / étiquette {SECRET_TAG}\n", encoding="utf-8")
    report = ctx.diagnostics.report()
    for secret in ("Bobinette", SECRET_NAME, SECRET_TAG, SECRET_NOTE, str(tmp_path),
                   str(tmp_path).replace("\\", "/")):
        assert secret.lower() not in report.lower(), secret
    assert "<DONNÉES>" in report and "%USERPROFILE%" in report and "<masqué>" in report and "<nom>" in report
    assert "Presets : 1" in report and "[Journal : 5 dernière(s) ligne(s)]" in report


def test_short_names_do_not_mask_ordinary_words(tmp_path):
    scrub = Scrubber(tmp_path, extra_names=("ms", "Ko", "Longname"))
    assert scrub("durée 12 ms, 3 Ko, Longname") == "durée 12 ms, 3 Ko, <nom>"


def test_save_report_writes_the_same_scrubbed_text(ctx, tmp_path, monkeypatch):
    _fake_user_environment(monkeypatch, tmp_path)
    out = ctx.diagnostics.save_report(tmp_path / "rapport.txt")
    text = out.read_text(encoding="utf-8")
    assert text.startswith("R6 Profile Manager — rapport de diagnostic") and "bobinette" not in text.lower()
    assert not list(tmp_path.glob("*.tmp"))


# --- Page Diagnostic -----------------------------------------------------------------------------

def test_page_toggle_measures_and_saves(qtbot, ctx, draft, tmp_path, monkeypatch):
    _fake_user_environment(monkeypatch, tmp_path)
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    page = win.diagnostic
    assert page.enable_box.isChecked() is False
    assert page.measure_table.rowCount() == 5            # les phases du démarrage, mesurées une fois
    page.enable_box.setChecked(True)
    assert ctx.settings.diagnostics_enabled() is True
    ctx.presets.create(draft(SECRET_NAME))
    win.library.refresh_list()
    win.tabs.setCurrentWidget(page)                       # l'affichage de l'onglet actualise la page
    rows = [page.measure_table.item(r, 0).text() for r in range(page.measure_table.rowCount())]
    assert "Affichage de la bibliothèque" in rows and "Recherche de presets" in rows
    assert SECRET_NAME not in page.report_view.toPlainText()
    page.choose_save_path = lambda suggested: str(tmp_path / "r.txt")
    assert page.save_report() == tmp_path / "r.txt"
    page.choose_save_path = lambda suggested: None
    assert page.save_report() is None
    page.enable_box.setChecked(False)
    assert ctx.settings.diagnostics_enabled() is False and DIAG.enabled is False


def test_page_has_no_running_timer_at_rest(qtbot, ctx):
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    win.tabs.setCurrentWidget(win.diagnostic)
    running = [t for t in win.diagnostic.findChildren(QTimer) if t.isActive()]
    assert running == []
