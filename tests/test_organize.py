"""Lot C : favoris, étiquettes, tri, recherche différée, cache du catalogue, export v3."""
import json

import pytest

from app.bootstrap import build_context
from app.domain.errors import NotFoundError, ValidationError
from app.domain.models import PresetFilter
from app.domain.validation import parse_tags
from app.services.catalog_import_service import parse_catalog
from app.services.exchange_service import FORMAT_ID, ImportStrategy
from app.ui.main_window import MainWindow

from .conftest import make_v02_database
from .test_catalog import BUNDLED, variant


def names(presets):
    return [p.name for p in presets]


# --- Migration -------------------------------------------------------------------------------

def test_v02_presets_get_no_favorite_and_no_tags(tmp_path):
    make_v02_database(tmp_path / "old.db", "INSERT INTO presets(name, operator_id, weapon_id) VALUES ('A', 1, 1);")
    preset = build_context(tmp_path / "old.db").presets.search()[0]
    assert (preset.is_favorite, preset.tags) == (False, ())


# --- Étiquettes ------------------------------------------------------------------------------

def test_parse_tags_splits_on_commas():
    assert parse_tags(" rush, Site B ,, ") == ("rush", "Site B")
    assert parse_tags("") == ()


def test_tags_are_cleaned_deduplicated_and_sorted(ctx, draft):
    pid = ctx.presets.create(draft("A", tags=("Rush", "  site   B ", "rush", "Éco")))
    assert ctx.presets.get(pid).tags == ("Éco", "Rush", "site B")     # doublon « rush » retiré


@pytest.mark.parametrize("tags, message", [
    (("x" * 31,), "30 caractères"),
    (tuple(f"t{i}" for i in range(11)), "10 maximum"),
    (("a,b",), "virgule"),
    ("rush", "liste"),
])
def test_invalid_tags_are_rejected(ctx, draft, tags, message):
    with pytest.raises(ValidationError) as exc:
        ctx.presets.create(draft("A", tags=tags))
    assert any(message in m for m in exc.value.messages)


def test_tag_filter_search_counts_and_orphan_cleanup(ctx, draft):
    a = ctx.presets.create(draft("A", tags=("Rush", "Site B")))
    b = ctx.presets.create(draft("B", tags=("rush",)))
    assert ctx.presets.tags() == [("Rush", 2), ("Site B", 1)]           # orthographe du premier usage
    assert set(names(ctx.presets.search(PresetFilter(tag="RUSH")))) == {"A", "B"}
    assert names(ctx.presets.search(PresetFilter(text="site b"))) == ["A"]   # la recherche couvre les tags
    assert PresetFilter(tag="rush").is_active
    ctx.presets.update(a, draft("A", tags=()))
    assert ctx.presets.tags() == [("Rush", 1)]                         # « Site B » n'est plus utilisée
    ctx.presets.delete(b)                                              # corbeille : étiquette masquée…
    assert ctx.presets.tags() == []
    ctx.presets.purge(b)                                               # …supprimée avec le preset
    with ctx.db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tags").fetchone()[0] == 0


# --- Favoris ---------------------------------------------------------------------------------

def test_favorite_does_not_change_modification_date(ctx, draft):
    ctx.presets.clock = lambda: "2026-01-01T10:00:00Z"
    pid = ctx.presets.create(draft("A"))
    ctx.presets.clock = lambda: "2026-06-01T10:00:00Z"
    ctx.presets.set_favorite(pid, True)
    preset = ctx.presets.get(pid)
    assert preset.is_favorite and preset.updated_at == "2026-01-01T10:00:00Z"
    ctx.presets.set_favorite(pid, False)
    assert not ctx.presets.get(pid).is_favorite


def test_favorites_filter_and_missing_preset(ctx, draft):
    pid = ctx.presets.create(draft("Fav"))
    ctx.presets.create(draft("Autre"))
    ctx.presets.set_favorite(pid, True)
    assert names(ctx.presets.search(PresetFilter(favorites_only=True))) == ["Fav"]
    assert PresetFilter(favorites_only=True).is_active and not PresetFilter(sort="name").is_active
    with pytest.raises(NotFoundError):
        ctx.presets.set_favorite(9999, True)


def test_duplicate_keeps_tags_but_not_favorite(ctx, draft):
    pid = ctx.presets.create(draft("A", tags=("rush",)))
    ctx.presets.set_favorite(pid, True)
    copy = ctx.presets.get(ctx.presets.duplicate(pid))
    assert copy.tags == ("rush",) and not copy.is_favorite


# --- Tri -------------------------------------------------------------------------------------

def test_sort_orders(ctx, draft):
    stamps = iter(f"2026-01-01T00:00:0{i}Z" for i in range(1, 5))
    ctx.presets.clock = lambda: next(stamps)
    ctx.presets.create(draft("delta", operator="Mute", weapon="MP5K"))
    ctx.presets.create(draft("Écho", operator="Ash", weapon="R4-C"))
    ctx.presets.create(draft("alpha", operator="Ash", weapon="G36C"))
    ctx.presets.create(draft("Foxtrot", operator="Mute", weapon="MP5K"))
    assert names(ctx.presets.search(PresetFilter(sort="recent"))) == ["Foxtrot", "alpha", "Écho", "delta"]
    # Ordre alphabétique réel : ni la casse ni les accents ne comptent (un tri brut donnerait Foxtrot en tête).
    assert names(ctx.presets.search(PresetFilter(sort="name"))) == ["alpha", "delta", "Écho", "Foxtrot"]
    # Opérateur, puis arme, puis nom : Ash/G36C, Ash/R4-C, Mute/MP5K (delta, Foxtrot).
    assert names(ctx.presets.search(PresetFilter(sort="operator"))) == ["alpha", "Écho", "delta", "Foxtrot"]
    with pytest.raises(ValueError):
        ctx.presets.search(PresetFilter(sort="inconnu"))


# --- Export / import v3 ----------------------------------------------------------------------

def test_export_v3_round_trip_keeps_favorite_and_tags(ctx, draft, tmp_path):
    pid = ctx.presets.create(draft("A", tags=("rush", "Site B")))
    ctx.presets.set_favorite(pid, True)
    ctx.exchange.export(tmp_path / "out.json")
    data = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert data["schema_version"] == 3
    assert data["presets"][0]["favorite"] is True and data["presets"][0]["tags"] == ["rush", "Site B"]
    other = build_context(tmp_path / "other.db")
    other.exchange.apply(other.exchange.analyze(tmp_path / "out.json"), ImportStrategy.SKIP)
    p = other.presets.search()[0]
    assert p.is_favorite and p.tags == ("rush", "Site B")


def entry(name="A", **extra):
    return {"uuid": "22222222-2222-4222-8222-222222222222", "name": name,
            "operator": {"name": "Ash"}, "weapon": {"name": "R4-C", "slot": "Principale"}, **extra}


def write(path, version, *entries):
    path.write_text(json.dumps({"format": FORMAT_ID, "schema_version": version, "presets": list(entries)}),
                    encoding="utf-8")
    return path


def test_v2_files_ignore_extras_and_replace_keeps_existing_favorite(ctx, tmp_path):
    path = write(tmp_path / "v2.json", 2, entry(favorite=True, tags=["rush"]))
    ctx.exchange.apply(ctx.exchange.analyze(path), ImportStrategy.SKIP)
    p = ctx.presets.search()[0]
    assert (p.is_favorite, p.tags) == (False, ())                     # un v2 ne porte ni favori ni tag
    ctx.presets.set_favorite(p.id, True)
    ctx.exchange.apply(ctx.exchange.analyze(write(tmp_path / "v2b.json", 2, entry("A bis"))),
                       ImportStrategy.REPLACE)
    p = ctx.presets.get(p.id)
    assert p.name == "A bis" and p.is_favorite                        # remplacé, favori conservé


def test_v3_replace_applies_favorite_and_tags(ctx, tmp_path):
    ctx.exchange.apply(ctx.exchange.analyze(write(tmp_path / "a.json", 3, entry(favorite=True, tags=["x"]))),
                       ImportStrategy.SKIP)
    ctx.exchange.apply(ctx.exchange.analyze(write(tmp_path / "b.json", 3, entry(favorite=False, tags=["y"]))),
                       ImportStrategy.REPLACE)
    p = ctx.presets.search()[0]
    assert (p.is_favorite, p.tags, ctx.presets.count()) == (False, ("y",), 1)


@pytest.mark.parametrize("extra, message", [
    ({"favorite": "oui"}, "true ou false"),
    ({"tags": "rush"}, "liste de textes"),
    ({"tags": [1]}, "liste de textes"),
    ({"tags": ["x" * 31]}, "30 caractères"),
])
def test_invalid_v3_extras_are_reported(ctx, tmp_path, extra, message):
    report = ctx.exchange.analyze(write(tmp_path / "bad.json", 3, entry(**extra)))
    assert not report.candidates and message in report.issues[0].message


# --- Cache du catalogue (Q2) -----------------------------------------------------------------

def test_catalog_reads_are_cached_until_an_import(ctx, monkeypatch):
    first = ctx.catalog.operators("Attaque")
    ctx.catalog.weapons_for(first[0].id)
    real = ctx.db.connection
    monkeypatch.setattr(ctx.db, "connection", lambda: pytest.fail("lecture en base alors que le cache est valide"))
    assert ctx.catalog.operators("Attaque") == first
    ctx.catalog.weapons_for(first[0].id)
    assert ctx.catalog.stats.hits >= 2
    monkeypatch.setattr(ctx.db, "connection", real)

    first.clear()                                                    # la liste renvoyée est une copie
    assert ctx.catalog.operators("Attaque")

    data = variant(catalog_version="2027.1.1")
    data["operators"] = [o for o in BUNDLED["operators"] if o["name"] != "Ash"]
    ctx.catalog_import.apply(parse_catalog(data))
    assert "Ash" not in {o.name for o in ctx.catalog.operators("Attaque")}   # cache invalidé
    assert ctx.catalog.info().catalog_version == "2027.1.1"


def test_cache_is_invalidated_even_when_an_import_fails(ctx, monkeypatch):
    ctx.catalog.operators()
    before = ctx.catalog.stats.invalidations
    import app.services.catalog_import_service as module
    monkeypatch.setattr(module, "_apply", lambda *a: (_ for _ in ()).throw(RuntimeError("échec")))
    with pytest.raises(RuntimeError):
        ctx.catalog_import.apply(parse_catalog(variant()))
    assert ctx.catalog.stats.invalidations == before + 1


def test_preview_does_not_invalidate_cache(ctx):
    ctx.catalog.operators()
    before = ctx.catalog.stats.invalidations
    ctx.catalog_import.preview(parse_catalog(variant(catalog_version="2027.1.1")))
    assert ctx.catalog.stats.invalidations == before


# --- Interface -------------------------------------------------------------------------------

@pytest.fixture
def page(qtbot, ctx):
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    library = win.library
    library.confirm = lambda title, text: True
    library.warn = library.inform = lambda title, text: None
    return library


def rows(page):
    return [page.preset_list.item(i).text() for i in range(page.preset_list.count())]


def test_favorite_button_from_editor(page, ctx, draft):
    pid = ctx.presets.create(draft("A"))
    page.refresh_list()
    assert not page.favorite_btn.isEnabled()                         # nouveau preset : pas encore enregistré
    page.open_preset(pid)
    page.name.setText("A modifié (non enregistré)")
    page.favorite_btn.click()
    assert ctx.presets.get(pid).is_favorite and ctx.presets.get(pid).name == "A"   # seul le favori change
    assert rows(page)[0].startswith("★ A") and "Favori" in page.favorite_btn.text()
    assert page.is_dirty()                                           # la saisie en cours est conservée
    page.favorites_only.click()
    assert len(rows(page)) == 1 and page.reset_filters_btn.isEnabled()


def test_tags_from_editor_and_tag_filter(page, ctx, draft):
    page.name.setText("Avec tags")
    page.side.setCurrentText("Attaque")
    page.operator.setCurrentIndex(page.operator.findText("Ash"))
    page.tags_edit.setText("rush, Site B")
    assert page.is_dirty()
    page.save()
    assert ctx.presets.search()[0].tags == ("rush", "Site B")
    assert not page.is_dirty() and "#rush #Site B" in rows(page)[0]
    ctx.presets.create(draft("Sans"))
    page.refresh_list()
    page.filter_tag.setCurrentIndex(page.filter_tag.findData("Site B"))
    assert [r.split("\n")[0] for r in rows(page)] == ["Avec tags"]
    page.sort_combo.setCurrentIndex(page.sort_combo.findData("name"))
    page.reset_filters()
    assert len(rows(page)) == 2 and page.sort_combo.currentData() == "name"   # le tri est conservé


def test_sort_combo_orders_the_list(page, ctx, draft):
    ctx.presets.create(draft("zulu"))
    ctx.presets.create(draft("alpha"))
    page.sort_combo.setCurrentIndex(page.sort_combo.findData("name"))
    assert [r.split("\n")[0] for r in rows(page)] == ["alpha", "zulu"]


def test_search_is_debounced(qtbot, page, ctx, monkeypatch):
    calls = []
    real = ctx.presets.search
    monkeypatch.setattr(ctx.presets, "search", lambda flt=PresetFilter(): calls.append(flt.text) or real(flt))
    for text in ("a", "as", "ash"):
        page.search.setText(text)
    assert calls == []                                               # rien tant que la frappe continue
    qtbot.waitUntil(lambda: calls == ["ash"], timeout=2000)          # une seule requête, avec le texte final
    page.search.setText("ashx")
    page.flush_search()
    assert calls[-1] == "ashx"
