"""Lot I : vue « Cartes » du Catalogue — grille, filtres, détail, images, création de preset."""
import sqlite3

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage

from app.bootstrap import build_context
from app.domain.models import SIDES
from app.ui.catalog_page import CatalogPage
from app.ui.main_window import MainWindow

from .test_catalog import variant


def op_by_name(ctx, name):
    return next(o for o in ctx.catalog.operators(include_inactive=True) if o.name == name)


@pytest.fixture
def page(qtbot, ctx):
    p = CatalogPage(ctx)
    qtbot.addWidget(p)
    return p


@pytest.fixture
def picture(tmp_path):
    img = QImage(64, 64, QImage.Format_RGB32)
    img.fill(QColor("#3366ff"))
    path = tmp_path / "pic.png"
    img.save(str(path))
    return path


def test_cards_are_the_default_view_and_list_every_operator(page, ctx):
    assert page.current_view() == "cards" and page.cards_btn.isChecked()
    names = page.cards.visible_operator_names()
    assert names == [e.operator.name for e in ctx.catalog.entries()] and len(names) == 78
    assert page.cards.selected_operator_id() is not None          # un opérateur est montré d'emblée


def test_view_choice_is_remembered(qtbot, page, ctx):
    page.list_btn.click()
    assert page.current_view() == "list" and page.stack.currentWidget() is page.tree
    again = CatalogPage(ctx)
    qtbot.addWidget(again)
    assert again.current_view() == "list" and again.list_btn.isChecked()


def test_unknown_stored_view_falls_back_to_cards(qtbot, tmp_path):
    db = tmp_path / "r6.db"
    build_context(db)
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO settings(key, value) VALUES ('catalog.view', 'mosaique')")
    p = CatalogPage(build_context(db))
    qtbot.addWidget(p)
    assert p.current_view() == "cards"


def test_filters_apply_to_cards_and_tree(page, ctx):
    entries = {e.operator.name: e for e in ctx.catalog.entries()}
    page.side_filter.setCurrentIndex(page.side_filter.findData("Défense"))
    shown = page.cards.visible_operator_names()
    assert shown and all(entries[n].operator.side == "Défense" for n in shown)
    assert len(shown) == sum(e.operator.side == "Défense" for e in entries.values())
    hidden_sides = [page.tree.topLevelItem(i).text(0) for i in range(page.tree.topLevelItemCount())
                    if page.tree.topLevelItem(i).isHidden()]
    assert hidden_sides == ["Attaque"]
    page.side_filter.setCurrentIndex(0)
    page.search.setText("g36c")                                    # recherche aussi par arme, sans casse
    shown = page.cards.visible_operator_names()
    assert shown and all(any(w.name == "G36C" for w in entries[n].weapons) or "g36c" in n.lower() for n in shown)
    page.search.setText("")
    page.status_filter.setCurrentIndex(page.status_filter.findData("to_verify"))
    shown = page.cards.visible_operator_names()
    assert len(shown) == sum(e.operator.is_active and e.operator.data_status == "to_verify" for e in entries.values())


def test_hidden_selection_moves_to_first_visible_and_empty_result_is_explained(page, ctx):
    ash = op_by_name(ctx, "Ash")
    assert page.cards.select_operator(ash.id)
    page.side_filter.setCurrentIndex(page.side_filter.findData("Défense"))
    selected = page.cards.selected_operator_id()
    assert selected != ash.id and op_by_name(ctx, page.cards.detail_name.text()).side == "Défense"
    page.search.setText("zzzz-aucun")
    assert page.cards.selected_operator_id() is None and page.cards.detail_name.text() == "Aucun opérateur"
    assert not page.cards.create_btn.isEnabled() and not page.cards.op_image_btn.isEnabled()


def test_detail_shows_operator_and_its_weapons(page, ctx):
    ash = op_by_name(ctx, "Ash")
    page.cards.select_operator(ash.id)
    cards = page.cards
    weapons = ctx.catalog.weapons_for(ash.id, include_inactive=True)
    assert cards.detail_name.text() == "Ash" and cards.detail_side.text() == ash.side.upper()
    assert cards.weapon_grid.count() == len(weapons)
    assert [cards.weapon_grid.item(i).text().split("\n")[0] for i in range(cards.weapon_grid.count())] == \
        [w.name for w in weapons]
    assert cards.detail_sources.text().startswith("Sources : ") and "https://" in cards.detail_sources.toolTip()


def test_selection_survives_a_refresh(page, ctx):
    thermite = op_by_name(ctx, "Thermite")
    page.cards.select_operator(thermite.id)
    page.refresh()
    assert page.cards.selected_operator_id() == thermite.id


def test_operator_and_weapon_images_from_the_detail(page, ctx, picture):
    ash = op_by_name(ctx, "Ash")
    page.cards.select_operator(ash.id)
    page.choose_image_path = lambda: str(picture)
    changed = []
    page.images_changed.connect(lambda: changed.append(1))
    assert not page.cards.op_remove_btn.isEnabled()
    page.cards.op_image_btn.click()
    assert ctx.images.image_of("operator", ash.id) and page.cards.op_remove_btn.isEnabled()
    weapon_id = page.cards.selected_weapon_id()
    page.cards.weapon_image_btn.click()
    assert ctx.images.image_of("weapon", weapon_id) and page.cards.weapon_remove_btn.isEnabled()
    page.cards.weapon_remove_btn.click()
    page.cards.op_remove_btn.click()
    assert not ctx.images.image_of("operator", ash.id) and not ctx.images.image_of("weapon", weapon_id)
    assert len(changed) == 4 and page.cards.selected_operator_id() == ash.id


def test_create_preset_from_a_card_opens_a_prefilled_editor(qtbot, ctx, draft):
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    win.tabs.setCurrentWidget(win.catalog)
    thermite = op_by_name(ctx, "Thermite")
    win.catalog.cards.select_operator(thermite.id)
    win.catalog.cards.create_btn.click()
    lib = win.library
    assert win.tabs.currentWidget() is lib
    assert lib.operator.currentData() == thermite.id and lib.name.text() == "" and not lib.is_dirty()
    assert lib.weapon.currentData() in {w.id for w in ctx.catalog.weapons_for(thermite.id)}


def test_create_preset_respects_unsaved_edits(qtbot, ctx):
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    lib = win.library
    lib.name.setText("Brouillon en cours")
    assert lib.is_dirty()
    lib.confirm = lambda title, text: False                        # « ne pas abandonner »
    win.tabs.setCurrentWidget(win.catalog)
    ash = op_by_name(ctx, "Ash")
    win.catalog.cards.select_operator(ash.id)
    win.catalog.cards.create_btn.click()
    assert win.tabs.currentWidget() is win.catalog and lib.name.text() == "Brouillon en cours"


def test_retired_operator_card_is_shown_but_cannot_start_a_preset(qtbot, ctx):
    data = variant(catalog_version="2027.1.1")
    data["operators"] = [o for o in data["operators"] if o["name"] != "Ash"]
    from app.services.catalog_import_service import parse_catalog
    ctx.catalog_import.apply(parse_catalog(data))
    p = CatalogPage(ctx)
    qtbot.addWidget(p)
    ash = op_by_name(ctx, "Ash")
    assert p.cards.select_operator(ash.id)
    assert "retiré" in p.cards.detail_meta.text() and not p.cards.create_btn.isEnabled()
    p.status_filter.setCurrentIndex(p.status_filter.findData("retired"))
    assert p.cards.visible_operator_names() == ["Ash"]


def test_side_filter_lists_every_side(page):
    assert [page.side_filter.itemData(i) for i in range(page.side_filter.count())] == [None, *SIDES]
    assert page.cards.grid.item(0).textAlignment() & Qt.AlignHCenter
