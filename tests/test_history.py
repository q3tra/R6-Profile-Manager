"""Lot D : historique et restauration, corbeille, sauvegarde quotidienne."""
import json
import sqlite3
from dataclasses import replace
from datetime import date, datetime, timezone

import pytest

import app.repositories.revision_repo as revision_repo
from app.bootstrap import build_context
from app.domain.errors import NotFoundError, ValidationError
from app.domain.history import changes
from app.domain.models import PresetDraft
from app.infra.backups import daily_backup, list_daily
from app.infra.paths import backups_dir_for
from app.services.catalog_import_service import parse_catalog
from app.services.exchange_service import FORMAT_ID, ImportStrategy
from app.ui.dialogs import days_left
from app.ui.main_window import MainWindow

from .conftest import make_v02_database
from .test_attachments import catalog_with_attachments


def reasons(ctx, pid):
    return [r.reason for r in ctx.presets.history(pid)]


def content(p):
    return (p.name, p.operator_id, p.weapon_id, p.optic, p.barrel, p.grip, p.underbarrel, p.notes, p.tags)


# --- Révisions -------------------------------------------------------------------------------

def test_each_content_change_creates_one_revision(ctx, draft):
    pid = ctx.presets.create(draft("A", optic="Holo"))
    ctx.presets.update(pid, draft("A", optic="ACOG"))
    ctx.presets.update(pid, draft("A", optic="ACOG"))                  # rien n'a changé : pas de version
    ctx.presets.set_favorite(pid, True)                                 # classement : pas de version
    history = ctx.presets.history(pid)
    assert [(r.revision, r.reason) for r in history] == [(2, "update"), (1, "create")]
    assert history[0].snapshot["optic"] == "ACOG" and history[1].snapshot["optic"] == "Holo"


def test_presets_older_than_history_get_a_baseline_first(tmp_path):
    make_v02_database(tmp_path / "old.db", "INSERT INTO presets(name, operator_id, weapon_id, optic)"
                                           " VALUES ('Ancien', 1, 1, 'Holo');")
    ctx = build_context(tmp_path / "old.db")
    preset = ctx.presets.search()[0]
    assert ctx.presets.history(preset.id) == []
    ctx.presets.update(preset.id, replace(preset.to_draft(), optic="ACOG"))
    history = ctx.presets.history(preset.id)
    assert [r.reason for r in history] == ["update", "baseline"]
    assert history[1].snapshot["optic"] == "Holo"                       # l'état d'origine est conservé


def test_restore_is_exact_and_creates_a_new_revision(ctx, draft):
    pid = ctx.presets.create(draft("Original", optic="Holo", grip="Vertical", notes="n1", tags=("x",)))
    original = content(ctx.presets.get(pid))
    ctx.presets.update(pid, draft("Modifié", weapon="G36C", optic="ACOG", notes="n2", tags=("y", "z")))
    first = ctx.presets.history(pid)[-1]
    ctx.presets.restore_revision(pid, first.id)
    assert content(ctx.presets.get(pid)) == original
    assert reasons(ctx, pid) == ["restore", "update", "create"]        # l'historique n'est pas réécrit
    ctx.presets.restore_revision(pid, first.id)                         # déjà identique : aucune version
    assert len(ctx.presets.history(pid)) == 3


def test_restore_rejects_a_revision_of_another_preset(ctx, draft):
    a = ctx.presets.create(draft("A"))
    b = ctx.presets.create(draft("B"))
    with pytest.raises(NotFoundError):
        ctx.presets.restore_revision(a, ctx.presets.history(b)[0].id)


def test_restore_is_validated_against_the_current_catalog(ctx, draft):
    pid = ctx.presets.create(draft("A", optic="Holo"))
    ctx.presets.update(pid, draft("A"))
    ctx.catalog_import.apply(parse_catalog(catalog_with_attachments()))   # « Holo » n'est plus compatible
    with pytest.raises(ValidationError):
        ctx.presets.restore_revision(pid, ctx.presets.history(pid)[-1].id)
    assert ctx.presets.get(pid).optic == ""


def test_duplicate_and_import_are_recorded(ctx, draft, tmp_path):
    pid = ctx.presets.create(draft("A"))
    copy = ctx.presets.duplicate(pid)
    assert reasons(ctx, copy) == ["duplicate"] and reasons(ctx, pid) == ["create"]
    path = tmp_path / "in.json"
    entry = {"uuid": "33333333-3333-4333-8333-333333333333", "name": "Importé",
             "operator": {"name": "Ash"}, "weapon": {"name": "R4-C", "slot": "Principale"}}
    path.write_text(json.dumps({"format": FORMAT_ID, "schema_version": 3, "presets": [entry]}), encoding="utf-8")
    ctx.exchange.apply(ctx.exchange.analyze(path), ImportStrategy.SKIP)
    imported = next(p for p in ctx.presets.search() if p.name == "Importé")
    assert reasons(ctx, imported.id) == ["import"]
    entry["name"] = "Importé v2"
    path.write_text(json.dumps({"format": FORMAT_ID, "schema_version": 3, "presets": [entry]}), encoding="utf-8")
    ctx.exchange.apply(ctx.exchange.analyze(path), ImportStrategy.REPLACE)
    assert reasons(ctx, imported.id) == ["replace", "import"]


def test_history_is_capped(ctx, draft, monkeypatch):
    monkeypatch.setattr(revision_repo, "MAX_REVISIONS", 3)
    pid = ctx.presets.create(draft("A", notes="0"))
    for i in range(1, 6):
        ctx.presets.update(pid, draft("A", notes=str(i)))
    assert [r.revision for r in ctx.presets.history(pid)] == [6, 5, 4]


def test_changes_lists_differing_fields_in_editor_order():
    before = {"name": "A", "optic": "Holo", "tags": ["x"], "notes": ""}
    after = {"name": "A", "optic": "ACOG", "tags": ["x", "y"], "notes": ""}
    assert [(c.label, c.before, c.after) for c in changes(before, after)] == [
        ("Optique", "Holo", "ACOG"), ("Étiquettes", "x", "x, y")]


# --- Corbeille -------------------------------------------------------------------------------

def test_trashed_presets_are_hidden_everywhere_and_restorable(ctx, draft, tmp_path):
    pid = ctx.presets.create(draft("A", tags=("rush",), underbarrel="Laser"))
    ctx.presets.set_favorite(pid, True)
    ctx.presets.update(pid, draft("A", tags=("rush",), underbarrel="Laser", notes="v2"))
    ctx.presets.delete(pid)
    assert ctx.presets.search() == [] and ctx.presets.count() == 0
    assert ctx.presets.tags() == [] and "Laser" not in ctx.attachments.filter_names()
    assert ctx.exchange.export(tmp_path / "out.json").exported == 0
    assert [p.id for p in ctx.presets.trashed()] == [pid] and ctx.presets.count_trashed() == 1
    for action in (lambda: ctx.presets.update(pid, draft("B")), lambda: ctx.presets.duplicate(pid),
                   lambda: ctx.presets.delete(pid)):
        with pytest.raises(NotFoundError):
            action()
    ctx.presets.restore_from_trash(pid)
    p = ctx.presets.get(pid)
    assert p.deleted_at is None and p.is_favorite and p.tags == ("rush",) and p.notes == "v2"
    assert len(ctx.presets.history(pid)) == 2                          # historique intact


def test_purge_only_from_trash_and_takes_history(ctx, draft):
    pid = ctx.presets.create(draft("A"))
    with pytest.raises(NotFoundError):
        ctx.presets.purge(pid)                                          # pas dans la corbeille
    ctx.presets.delete(pid)
    ctx.presets.purge(pid)
    assert ctx.presets.trashed() == []
    with ctx.db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM preset_revisions").fetchone()[0] == 0


def test_expired_items_are_purged_after_30_days(ctx, draft):
    old, recent = ctx.presets.create(draft("Vieux")), ctx.presets.create(draft("Récent"))
    ctx.presets.clock = lambda: "2026-01-01T12:00:00Z"
    ctx.presets.delete(old)
    ctx.presets.clock = lambda: "2026-01-03T12:00:00Z"
    ctx.presets.delete(recent)
    ctx.presets.clock = lambda: "2026-02-01T12:00:00Z"                  # 31 jours et 29 jours
    assert ctx.presets.purge_expired() == 1
    assert [p.name for p in ctx.presets.trashed()] == ["Récent"]
    assert ctx.presets.empty_trash() == 1 and ctx.presets.trashed() == []


def test_startup_purges_expired_trash(tmp_path):
    ctx = build_context(tmp_path / "r6.db")
    op = ctx.catalog.operators()[0]
    w = ctx.catalog.weapons_for(op.id)[0]
    pid = ctx.presets.create(PresetDraft("A", op.id, w.id))
    with ctx.db.connection() as conn:
        conn.execute("UPDATE presets SET deleted_at = '2000-01-01T00:00:00Z' WHERE id = ?", (pid,))
    assert build_context(tmp_path / "r6.db").purged_from_trash == 1


def test_import_replace_recovers_a_trashed_preset(ctx, draft, tmp_path):
    pid = ctx.presets.create(draft("A"))
    ctx.exchange.export(tmp_path / "out.json")
    ctx.presets.delete(pid)
    report = ctx.exchange.analyze(tmp_path / "out.json")
    assert "corbeille" in report.conflicts[0].conflict_reason
    ctx.exchange.apply(report, ImportStrategy.SKIP)
    assert ctx.presets.count() == 0
    ctx.exchange.apply(ctx.exchange.analyze(tmp_path / "out.json"), ImportStrategy.REPLACE)
    assert [p.id for p in ctx.presets.search()] == [pid] and ctx.presets.trashed() == []


def test_days_left():
    now = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)
    assert days_left("2026-01-10T12:00:00Z", now) == 30
    assert days_left("2026-01-01T13:00:00Z", now) == 22
    assert days_left("2025-01-01T00:00:00Z", now) == 0


# --- Sauvegarde quotidienne ------------------------------------------------------------------

def test_daily_backup_is_created_once_per_day_and_is_a_valid_copy(tmp_path, draft):
    db = tmp_path / "isolated" / "r6.db"    # le dossier de la fixture ctx a déjà sa propre sauvegarde
    ctx = build_context(db, today=date(2026, 3, 1))
    assert ctx.backup.created and ctx.backup.error is None
    ctx.presets.create(draft("Après la sauvegarde"))
    assert build_context(db, today=date(2026, 3, 1)).backup.created is None      # déjà faite aujourd'hui
    created = build_context(db, today=date(2026, 3, 2)).backup.created
    conn = sqlite3.connect(created)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("SELECT name FROM presets").fetchall() == [("Après la sauvegarde",)]
    finally:
        conn.close()
    assert [p.name for p in list_daily(backups_dir_for(db))] == [
        "r6_profiles-2026-03-01.db", "r6_profiles-2026-03-02.db"]
    assert not list(created.parent.glob("*.tmp"))


def test_rotation_keeps_the_ten_latest_and_touches_nothing_else(tmp_path):
    db = tmp_path / "r6.db"
    build_context(db, today=date(2026, 1, 1))
    folder = backups_dir_for(db) / "daily"
    for day in range(2, 14):
        (folder / f"r6_profiles-2026-01-{day:02d}.db").write_bytes(b"")
    foreign = [folder / "notes.txt", folder / "r6_profiles-v3-20260101-000000.db"]
    for path in foreign:
        path.write_text("à garder", encoding="utf-8")
    report = daily_backup(db, backups_dir_for(db), date(2026, 1, 20))
    kept = [p.name for p in list_daily(backups_dir_for(db))]
    assert len(kept) == 10 and kept[-1] == "r6_profiles-2026-01-20.db" and kept[0] == "r6_profiles-2026-01-05.db"
    assert len(report.removed) == 4 and all(p.exists() for p in foreign)


def test_backup_failure_does_not_block_startup(qtbot, tmp_path):
    db = tmp_path / "isolated" / "r6.db"
    backups_dir_for(db).mkdir(parents=True)
    (backups_dir_for(db) / "daily").write_text("ceci n'est pas un dossier", encoding="utf-8")
    ctx = build_context(db)
    assert ctx.backup.error and ctx.backup.created is None
    assert ctx.presets.count() == 0 and ctx.catalog.operators()              # l'application fonctionne
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    assert "SAUVEGARDE" in win.status.text()


# --- Interface -------------------------------------------------------------------------------

@pytest.fixture
def page(qtbot, ctx):
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    library = win.library
    library.answer = True
    library.confirm = lambda title, text: library.answer
    library.warn = library.inform = lambda title, text: None
    return library


def test_history_dialog_shows_changes_and_restores(page, ctx, draft):
    pid = ctx.presets.create(draft("A", optic="Holo"))
    ctx.presets.update(pid, draft("A", optic="ACOG"))
    page.refresh_list()
    page.open_preset(pid)
    seen = {}

    def drive(dialog):
        dialog.versions.setCurrentRow(0)
        seen["current_enabled"] = dialog.restore_btn.isEnabled()
        dialog.versions.setCurrentRow(1)
        seen["details"] = dialog.details.toPlainText()
        seen["enabled"] = dialog.restore_btn.isEnabled()
        dialog.restore_selected()
    page.run_dialog = drive
    page.open_history()
    assert seen["current_enabled"] is False and seen["enabled"] is True
    assert "Optique" in seen["details"] and "ACOG" in seen["details"] and "Holo" in seen["details"]
    assert page.optic.text() == "Holo" and ctx.presets.get(pid).optic == "Holo"
    assert not page.is_dirty()


def test_history_asks_before_discarding_unsaved_edits(page, ctx, draft):
    pid = ctx.presets.create(draft("A"))
    page.open_preset(pid)
    page.notes.setPlainText("saisie en cours")
    opened = []
    page.run_dialog = lambda dialog: opened.append(dialog)
    page.answer = False
    page.open_history()
    assert opened == [] and page.notes.toPlainText() == "saisie en cours"


def test_trash_dialog_from_the_library(page, ctx, draft):
    pid = ctx.presets.create(draft("A"))
    ctx.presets.create(draft("B"))
    page.refresh_list()
    page.preset_list.setCurrentRow(next(i for i in range(page.preset_list.count())
                                        if page.preset_list.item(i).data(256) == pid))
    page.delete_selected()
    assert page.trash_btn.text() == "Corbeille (1)" and ctx.presets.count() == 1

    def restore(dialog):
        assert dialog.items.count() == 1 and "encore 30 jour(s)" in dialog.items.item(0).text()
        dialog.restore_selected()
    page.run_dialog = restore
    page.open_trash()
    assert ctx.presets.count() == 2 and page.trash_btn.text() == "Corbeille"

    ctx.presets.delete(pid)

    def purge(dialog):
        dialog.confirm = lambda title, text: True
        dialog.purge_selected()
        assert dialog.items.count() == 0 and dialog.empty_label.isVisibleTo(dialog)
        assert not dialog.empty_btn.isEnabled()
    page.run_dialog = purge
    page.open_trash()
    assert ctx.presets.trashed() == [] and ctx.presets.count() == 1


def test_purge_from_dialog_needs_confirmation(page, ctx, draft):
    pid = ctx.presets.create(draft("A"))
    ctx.presets.delete(pid)

    def refuse(dialog):
        dialog.confirm = lambda title, text: False
        dialog.purge_selected()
        dialog.empty()
    page.run_dialog = refuse
    page.open_trash()
    assert [p.id for p in ctx.presets.trashed()] == [pid]
