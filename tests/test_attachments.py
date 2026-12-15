"""Lot B : accessoires, compatibilités par opérateur + arme, origine des données."""
import copy
import json

import pytest

from app.bootstrap import build_context
from app.domain.errors import ValidationError
from app.domain.models import PresetFilter
from app.infra.migrations import MIGRATIONS
from app.services.catalog_import_service import CatalogError, parse_catalog
from app.services.exchange_service import FORMAT_ID, ImportStrategy
from app.ui.main_window import MainWindow

from .conftest import make_v02_database
from .test_catalog import operator, variant

# Noms d'accessoires fictifs : ces tests vérifient la mécanique, pas des données de jeu.
SOURCED = {"optic": ["Viseur A", "Viseur B"], "barrel": ["Canon A"]}


def catalog_with_attachments(attachments=SOURCED, op="Ash", weapon="R4-C", version="2027.1.1") -> dict:
    data = variant(schema_version=2, catalog_version=version)
    entry = next(w for w in operator(data, op)["weapons"] if w["name"] == weapon)
    if attachments is not None:
        entry["attachments"] = attachments
    return data


def install(ctx, data):
    return ctx.catalog_import.apply(parse_catalog(data))


def names(items):
    return [a.name for a in items]


def link_attachment_count(ctx) -> int:
    with ctx.db.connection() as conn:
        return conn.execute("SELECT COUNT(*) FROM link_attachments").fetchone()[0]


# --- Schéma ------------------------------------------------------------------------------------

def test_schema_is_at_latest_version_and_v02_presets_get_empty_underbarrel(tmp_path):
    make_v02_database(tmp_path / "old.db", "INSERT INTO presets(name, operator_id, weapon_id, optic)"
                                           " VALUES ('Ash R4', 1, 1, 'Holo');")
    ctx = build_context(tmp_path / "old.db")
    assert ctx.migration.to_version == len(MIGRATIONS) >= 4
    preset = ctx.presets.search()[0]
    assert (preset.optic, preset.underbarrel) == ("Holo", "")


# --- Presets : 4e catégorie et filtre --------------------------------------------------------

def test_underbarrel_is_saved_duplicated_and_filterable(ctx, draft):
    pid = ctx.presets.create(draft("Laser", optic="Holo", underbarrel="Laser"))
    ctx.presets.create(draft("Autre", optic="ACOG"))
    assert ctx.presets.get(pid).underbarrel == "Laser"
    copy_id = ctx.presets.duplicate(pid)
    assert ctx.presets.get(copy_id).underbarrel == "Laser"
    found = ctx.presets.search(PresetFilter(attachment="laser"))          # casse ignorée
    assert {p.name for p in found} == {"Laser", "Laser (copie)"}
    assert [p.name for p in ctx.presets.search(PresetFilter(attachment="ACOG"))] == ["Autre"]
    assert PresetFilter(attachment="ACOG").is_active
    assert {"Holo", "Laser", "ACOG"} <= set(ctx.attachments.filter_names())


def test_underbarrel_is_validated_like_other_attachments(ctx, draft):
    with pytest.raises(ValidationError) as exc:
        ctx.presets.create(draft("Trop long", underbarrel="x" * 61))
    assert any("Sous le canon" in m for m in exc.value.messages)


# --- Saisie libre et compatibilités validées par l'utilisateur -------------------------------

def test_free_entry_without_any_known_list(ctx, ids, draft):
    ctx.presets.create(draft("Libre", optic="N'importe quoi"))
    suggestions = ctx.attachments.suggestions(ids["op"]["Ash"], ids["w"]["R4-C"])
    assert all(items == [] for items in suggestions.values())   # rien n'est supposé ni mémorisé
    assert link_attachment_count(ctx) == 0


def test_remember_is_scoped_to_operator_and_weapon_and_idempotent(ctx, ids, draft):
    ctx.presets.create(draft("Ash", optic="Holo", grip="Vertical"), remember=True)
    ctx.presets.create(draft("Ash bis", optic="holo"), remember=True)          # même accessoire, autre casse
    ash = ctx.attachments.suggestions(ids["op"]["Ash"], ids["w"]["R4-C"])
    assert names(ash["optic"]) == ["Holo"] and names(ash["grip"]) == ["Vertical"]
    assert all(a.origin == "user" and a.data_status == "user" for a in ash["optic"])
    # Même arme, autre opérateur : aucune compatibilité n'est déduite.
    other = next(name for name in ids["op"] if name != "Ash"
                 and ids["w"]["R4-C"] in {w.id for w in ctx.catalog.weapons_for(ids["op"][name])})
    assert ctx.attachments.suggestions(ids["op"][other], ids["w"]["R4-C"])["optic"] == []
    assert link_attachment_count(ctx) == 2


def test_forget_only_removes_user_validated_entries(ctx, ids, draft):
    install(ctx, catalog_with_attachments())
    op, w = ids["op"]["Ash"], ids["w"]["R4-C"]
    ctx.presets.create(draft("Ash", optic="Viseur A", grip="Vertical"), remember=True)
    sourced = ctx.attachments.suggestions(op, w)["optic"][0]
    user = ctx.attachments.suggestions(op, w)["grip"][0]
    assert not ctx.attachments.forget(op, w, sourced.id)
    assert ctx.attachments.forget(op, w, user.id)
    assert ctx.attachments.suggestions(op, w)["grip"] == []
    assert ctx.presets.search()[0].grip == "Vertical"        # les presets ne sont pas modifiés


# --- Listes sourcées issues d'un catalogue ---------------------------------------------------

def test_sourced_list_takes_precedence_and_is_enforced_per_category(ctx, ids, draft):
    ctx.presets.create(draft("Avant", optic="Holo"), remember=True)
    diff = install(ctx, catalog_with_attachments())
    assert diff.attachment_changes == ["Ash : R4-C"]
    s = ctx.attachments.suggestions(ids["op"]["Ash"], ids["w"]["R4-C"])
    assert names(s["optic"]) == ["Viseur A", "Viseur B"]                  # la mémorisation est masquée
    assert all(a.origin == "catalog" and a.data_status == "verified" for a in s["optic"])
    assert s["grip"] == []
    ctx.presets.create(draft("OK", optic="viseur a", grip="Libre"))       # catégorie sans liste : libre
    with pytest.raises(ValidationError) as exc:
        ctx.presets.create(draft("KO", optic="Holo"))
    assert "Optique" in exc.value.messages[0] and "Holo" in exc.value.messages[0]
    # Le preset créé avant la mise à jour reste lisible ; l'incompatibilité est signalée.
    before = next(p for p in ctx.presets.search() if p.name == "Avant")
    assert ctx.attachments.problems(before.to_draft()) and before.optic == "Holo"


def test_catalog_confirms_then_drops_a_user_entry(ctx, ids, draft):
    op, w = ids["op"]["Ash"], ids["w"]["R4-C"]
    ctx.presets.create(draft("Ash", optic="Viseur B"), remember=True)
    install(ctx, catalog_with_attachments())
    entry = next(a for a in ctx.attachments.suggestions(op, w)["optic"] if a.name == "Viseur B")
    assert entry.origin == "catalog"                                       # confirmé par une source
    diff = install(ctx, catalog_with_attachments(attachments={"optic": ["Viseur A"]}, version="2027.2.1"))
    assert diff.attachment_changes == ["Ash : R4-C"]
    assert names(ctx.attachments.suggestions(op, w)["optic"]) == ["Viseur A"]


def test_reapplying_same_attachments_is_not_a_change(ctx):
    install(ctx, catalog_with_attachments())
    diff = install(ctx, catalog_with_attachments())
    assert diff.attachment_changes == [] and not diff.has_changes


def test_preview_lists_attachment_changes_without_writing(ctx):
    diff = ctx.catalog_import.preview(parse_catalog(catalog_with_attachments()))
    assert diff.attachment_changes == ["Ash : R4-C"] and diff.has_changes
    assert link_attachment_count(ctx) == 0


def test_schema_1_catalogs_are_still_accepted_without_attachments(ctx):
    data = catalog_with_attachments(attachments=None)
    data["schema_version"] = 1
    assert parse_catalog(data).operators


@pytest.mark.parametrize("attachments, schema, message", [
    (SOURCED, 1, "schéma 2"),
    ({"scope": ["X"]}, 2, "attachments"),
    ({"optic": "Viseur A"}, 2, "liste"),
    ({"optic": ["Viseur A", "viseur a"]}, 2, "plusieurs fois"),
    ({"optic": ["x" * 61]}, 2, "invalide"),
    ({"optic": [""]}, 2, "invalide"),
    ({"optic": [f"V{i}" for i in range(41)]}, 2, "liste"),
])
def test_invalid_attachment_lists_are_rejected(attachments, schema, message):
    data = catalog_with_attachments(attachments)
    data["schema_version"] = schema
    with pytest.raises(CatalogError) as exc:
        parse_catalog(data)
    assert message in str(exc.value)


# --- Import / export de presets --------------------------------------------------------------

def test_export_import_round_trip_keeps_underbarrel(ctx, draft, tmp_path):
    ctx.presets.create(draft("Complet", optic="Holo", barrel="Silencieux", grip="Vertical", underbarrel="Laser"))
    ctx.exchange.export(tmp_path / "out.json")
    data = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert data["presets"][0]["attachments"]["underbarrel"] == "Laser"
    other = build_context(tmp_path / "other.db")
    other.exchange.apply(other.exchange.analyze(tmp_path / "out.json"), ImportStrategy.SKIP)
    p = other.presets.search()[0]
    assert (p.optic, p.barrel, p.grip, p.underbarrel) == ("Holo", "Silencieux", "Vertical", "Laser")


def test_import_reports_attachments_incompatible_with_sourced_list(ctx, tmp_path):
    install(ctx, catalog_with_attachments())
    path = tmp_path / "in.json"
    path.write_text(json.dumps({"format": FORMAT_ID, "schema_version": 2, "presets": [
        {"uuid": "11111111-1111-4111-8111-111111111111", "name": "KO",
         "operator": {"name": "Ash"}, "weapon": {"name": "R4-C", "slot": "Principale"},
         "attachments": {"optic": "Holo"}, "notes": ""}]}), encoding="utf-8")
    report = ctx.exchange.analyze(path)
    assert not report.candidates and "Optique" in report.issues[0].message


# --- Interface -------------------------------------------------------------------------------

@pytest.fixture
def window(qtbot, ctx):
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    for page in (win.library, win.catalog):
        page.messages = []
        page.confirm = lambda title, text: True
        page.inform = lambda title, text, p=page: p.messages.append(("info", title, text))
        page.warn = lambda title, text, p=page: p.messages.append(("warn", title, text))
    return win


def select(page, operator="Ash", weapon="R4-C"):
    page.side.setCurrentText("Attaque")
    page.operator.setCurrentIndex(page.operator.findText(operator))
    page.weapon.setCurrentIndex(next(i for i in range(page.weapon.count())
                                     if page.weapon.itemText(i).startswith(weapon)))


def tree_item(tree, *path):
    item = next(tree.topLevelItem(i) for i in range(tree.topLevelItemCount())
                if tree.topLevelItem(i).text(0) == path[0])
    for name in path[1:]:
        item = next(item.child(i) for i in range(item.childCount()) if item.child(i).text(0) == name)
    return item


def test_editor_hint_reflects_where_suggestions_come_from(window, ctx):
    page = window.library
    select(page)
    assert "saisie libre" in page.attachment_hint.text() and page.optic.suggestion_names() == []
    install(ctx, catalog_with_attachments())
    window.catalog.catalog_changed.emit()
    select(page)
    assert "catalogue sourcé" in page.attachment_hint.text()
    assert page.optic.suggestion_names() == ["Viseur A", "Viseur B"]
    assert page.grip.suggestion_names() == []


def test_remember_from_ui_then_forget_from_catalog_page(window, ctx):
    page, catalog = window.library, window.catalog
    page.name.setText("Ash mémorisé")
    select(page)
    page.optic.setText("Holo")
    page.underbarrel.setText("Laser")
    page.remember_attachments.setChecked(True)
    page.save()
    assert ctx.presets.search()[0].underbarrel == "Laser"
    page.new_preset()
    select(page)
    assert page.optic.suggestion_names() == ["Holo"] and "validés" in page.attachment_hint.text()

    item = tree_item(catalog.tree, "Attaque", "Ash", "R4-C", "Holo")       # affiché après la sauvegarde
    assert "Validé par toi" in item.text(1)
    assert catalog.forget_attachment(item)
    select(page)
    assert page.optic.suggestion_names() == []
    assert ctx.presets.search()[0].optic == "Holo"


def test_attachment_filter_in_library(window, ctx, draft):
    page = window.library
    ctx.presets.create(draft("Avec laser", underbarrel="Laser"))
    ctx.presets.create(draft("Sans"))
    page.refresh_list()
    page.filter_attachment.setCurrentIndex(page.filter_attachment.findText("Laser"))
    assert [page.preset_list.item(i).text().split("\n")[0] for i in range(page.preset_list.count())] == [
        "Avec laser"]
    assert page.reset_filters_btn.isEnabled()
    page.reset_filters()
    assert page.preset_list.count() == 2 and page.filter_attachment.currentIndex() == 0


def test_opening_a_preset_made_incompatible_by_the_catalog_shows_a_warning(window, ctx, draft):
    pid = ctx.presets.create(draft("Ancien", optic="Holo"))
    install(ctx, catalog_with_attachments())
    window.catalog.catalog_changed.emit()
    window.library.open_preset(pid)
    assert window.library.warning_label.isVisibleTo(window.library)
    assert "Holo" in window.library.warning_label.text()
