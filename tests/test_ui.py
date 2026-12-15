import json

import pytest
from PySide6.QtCore import Qt

from app.services.exchange_service import FORMAT_ID, ImportStrategy
from app.ui.main_window import MainWindow


@pytest.fixture
def window(qtbot, ctx):
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    page = win.library
    page.confirmations = []
    page.messages = []
    page.confirm = lambda title, text: page.confirmations.append(title) or page.answer
    page.answer = True
    page.inform = lambda title, text: page.messages.append(("info", title, text))
    page.warn = lambda title, text: page.messages.append(("warn", title, text))
    return win


def fill(page, name, operator="Ash", weapon_index=0, optic=""):
    page.name.setText(name)
    page.side.setCurrentText("Attaque" if operator in ("Ash", "Sledge") else "Défense")
    page.operator.setCurrentIndex(page.operator.findText(operator))
    page.weapon.setCurrentIndex(weapon_index)
    page.optic.setText(optic)


def test_launch_and_tabs(window):
    assert [window.tabs.tabText(i) for i in range(window.tabs.count())] == ["Bibliothèque", "Catalogue", "Paramètres",
                                                                              "Diagnostic"]
    window.tabs.setCurrentIndex(1)
    assert window.catalog.tree.topLevelItemCount() == 2
    assert window.catalog.title.text().startswith("Version ")
    assert "vérifiés" in window.catalog.notice.text() and "SiegeGG" in window.catalog.notice.text()


def test_empty_state_then_create_and_edit(window, ctx):
    page = window.library
    assert page.empty_label.isVisibleTo(page) and "premi" in page.empty_label.text()
    fill(page, "Mon preset", optic="Holo")
    page.save()
    assert ctx.presets.count() == 1 and page.editing_id is not None
    assert not page.empty_label.isVisibleTo(page)
    page.optic.setText("ACOG")
    page.save()
    presets = ctx.presets.search()
    assert len(presets) == 1 and presets[0].optic == "ACOG"


def test_validation_error_is_shown_and_nothing_saved(window, ctx):
    page = window.library
    page.save()  # nom vide
    assert page.messages[-1][0] == "warn" and ctx.presets.count() == 0


def test_reclick_same_preset_after_new_reloads_it(window, ctx, draft):
    pid = ctx.presets.create(draft("P1"))
    page = window.library
    page.refresh_list()
    page.preset_list.setCurrentRow(0)
    assert page.editing_id == pid
    page.new_preset()
    assert page.editing_id is None
    page.preset_list.setCurrentRow(0)
    assert page.editing_id == pid and page.name.text() == "P1"


def test_invalid_reference_is_never_silently_reassigned(window, ctx, draft, ids):
    pid = ctx.presets.create(draft("Orphelin", operator="Smoke", weapon="M590A1"))
    with ctx.db.connection() as conn:
        conn.execute("UPDATE presets SET weapon_id = NULL WHERE id = ?", (pid,))
    page = window.library
    page.side.setCurrentText("Attaque")
    page.refresh_list()
    page.preset_list.setCurrentRow(0)
    assert page.warning_label.isVisibleTo(page)
    assert page.weapon.currentData() is None
    page.save()
    assert page.messages[-1][0] == "warn"
    stored = ctx.presets.get(pid)
    assert (stored.operator_id, stored.weapon_id) == (ids["op"]["Smoke"], None)


def test_unsaved_changes_prompt_and_cancel_keeps_edit(window, ctx, draft):
    first = ctx.presets.create(draft("Premier"))
    ctx.presets.create(draft("Second"))
    page = window.library
    page.refresh_list()
    row_first = page.visible_ids().index(first)
    page.preset_list.setCurrentRow(row_first)
    page.name.setText("Premier modifié")
    page.answer = False
    page.preset_list.setCurrentRow(1 - row_first)
    assert page.confirmations == ["Modifications non enregistrées"]
    assert page.editing_id == first and page.name.text() == "Premier modifié"
    assert page.preset_list.currentRow() == row_first
    page.answer = True
    page.preset_list.setCurrentRow(1 - row_first)
    assert page.name.text() == "Second"


def test_filters_are_linked_and_reset(qtbot, window, ctx, draft):
    ctx.presets.create(draft("Ash"))
    ctx.presets.create(draft("Mute", operator="Mute", weapon="MP5K"))
    page = window.library
    page.filter_side.setCurrentIndex(page.filter_side.findData("Défense"))
    operators = [page.filter_operator.itemText(i) for i in range(page.filter_operator.count())]
    assert operators[0] == "Tous les opérateurs"
    assert {"Mute", "Smoke"} <= set(operators) and "Ash" not in operators
    assert page.visible_ids() and len(page.visible_ids()) == 1
    page.search.setText("introuvable")
    assert len(page.visible_ids()) == 1                      # recherche différée : pas encore appliquée
    qtbot.waitUntil(lambda: page.visible_ids() == [], timeout=2000)
    assert "filtres" in page.empty_label.text()
    page.reset_filters()
    assert len(page.visible_ids()) == 2 and page.search.text() == ""


def test_duplicate_and_delete_from_ui(window, ctx, draft):
    ctx.presets.create(draft("Base"))
    page = window.library
    page.refresh_list()
    page.preset_list.setCurrentRow(0)
    page.duplicate_selected()
    assert page.name.text() == "Base (copie)" and ctx.presets.count() == 2
    page.delete_selected()
    assert page.confirmations[-1] == "Mettre à la corbeille"
    assert [p.name for p in ctx.presets.search()] == ["Base"]


def test_import_from_ui_refreshes_list(window, ctx, tmp_path):
    path = tmp_path / "in.json"
    path.write_text(json.dumps({"format": FORMAT_ID, "schema_version": 2, "presets": [
        {"name": "Importé", "operator": {"name": "Ash"}, "weapon": {"name": "G36C", "slot": "Principale"}},
        {"name": "Cassé", "operator": {"name": "Inconnu"}, "weapon": {"name": "X", "slot": "Principale"}},
    ]}), encoding="utf-8")
    page = window.library
    page.choose_import_path = lambda: str(path)
    seen = []
    page.choose_import_strategy = lambda report: seen.append(report) or ImportStrategy.SKIP
    page.import_json()
    assert len(seen[0].issues) == 1
    assert page.messages[-1][1] == "Import terminé" and "1 ajouté" in page.messages[-1][2]
    assert page.preset_list.count() == 1


def test_import_error_message_is_readable(window, tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("[1, 2]", encoding="utf-8")
    page = window.library
    page.choose_import_path = lambda: str(path)
    page.import_json()
    kind, title, text = page.messages[-1]
    assert (kind, title) == ("warn", "Import impossible") and "objet JSON" in text


def test_export_from_ui(window, ctx, draft, tmp_path):
    ctx.presets.create(draft("A"))
    out = tmp_path / "out.json"
    page = window.library
    page.choose_export_path = lambda: str(out)
    page.export_json()
    assert json.loads(out.read_text(encoding="utf-8"))["presets"][0]["name"] == "A"
    assert "1 preset(s) exporté(s)" in page.messages[-1][2]


def test_status_message_is_transient(window, qtbot):
    window.show_status("Preset créé")
    assert window.status.text() == "PRESET CRÉÉ"
    window._status_timer.setInterval(10)
    window._status_timer.start()
    qtbot.waitUntil(lambda: window.status.text().startswith("BASE LOCALE"), timeout=1000)


def test_window_fits_standard_resolution(window):
    window.resize(1366, 768)
    window.show()
    assert window.minimumSize().width() <= 1366 and window.minimumSize().height() <= 768
