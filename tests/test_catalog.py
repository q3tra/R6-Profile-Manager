import copy
import json
import sys
from pathlib import Path

import pytest

from app.bootstrap import BUNDLED_CATALOG, build_context
from app.domain.models import PresetDraft
from app.services.catalog_import_service import (CatalogError, load_catalog_file, parse_catalog, seal)

from .conftest import make_v02_database, without_r6data

ROOT = Path(__file__).resolve().parents[1]
BUNDLED = json.loads(BUNDLED_CATALOG.read_text(encoding="utf-8"))


def variant(**changes) -> dict:
    """Copie modifiée du catalogue livré, sans les accessoires R6Data (base neutre des tests de mécanique) :
    non scellée, comme un fichier édité à la main."""
    data = without_r6data(BUNDLED)
    data.pop("integrity", None)
    data.update(changes)
    return data


def operator(data: dict, name: str) -> dict:
    return next(o for o in data["operators"] if o["name"] == name)


def by_name(ctx, name):
    return next(o for o in ctx.catalog.operators(include_inactive=True) if o.name == name)


def weapon_names(ctx, op_name, include_inactive=False):
    return {w.name for w in ctx.catalog.weapons_for(by_name(ctx, op_name).id, include_inactive)}


# --- Contenu du catalogue livré --------------------------------------------------------------

def test_bundled_catalog_is_reproducible_from_raw_sources():
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import build_catalog
        rebuilt, _ = build_catalog.build()
    finally:
        sys.path.pop(0)
    assert seal(rebuilt) == BUNDLED


def test_bundled_catalog_content_and_provenance():
    catalog = parse_catalog(BUNDLED)
    assert len(catalog.operators) == 78
    for op in catalog.operators:
        assert any(w.slot == "Principale" for w in op.weapons), op.name
        assert [s.name for s in op.sources][:2] == ["Ubisoft — site officiel", "SiegeGG"], op.name
        assert len(op.sources) in (2, 3) and all(s.url.startswith("https://") for s in op.sources)
        r6 = [s for s in op.sources[2:] if s.role == "accessoires"]
        assert bool(r6) == any(w.attachments for w in op.weapons), op.name           # source donnée si utilisée
        for w in op.weapons:
            if w.attachments:
                assert w.attachments_status == "to_verify", (op.name, w.name)        # une seule source
        assert op.verified_at == catalog.sources[0].retrieved_at == "2026-12-14"   # relevé Ubisoft
        if op.status == "verified":
            assert all(w.status == "verified" for w in op.weapons), op.name


def test_installed_catalog_relations(ctx):
    assert weapon_names(ctx, "Ash") == {"R4-C", "G36C", "5.7 USG", "M45 MEUSOC"}
    m590 = next(w for w in ctx.catalog.all_weapons() if w.name == "M590A1")
    sharing = {o.name for o in ctx.catalog.operators_sharing(m590.id)}
    assert {"Sledge", "Thatcher", "Smoke", "Mute", "Deimos", "Warden"} <= sharing
    ash = next(e for e in ctx.catalog.entries() if e.operator.name == "Ash")
    assert [s.name for s in ash.sources] == ["Ubisoft — site officiel", "SiegeGG"]
    assert ash.operator.data_status == "verified"
    info = ctx.catalog.info()
    assert info.catalog_version == BUNDLED["catalog_version"] and len(info.sources) == 2


def test_accented_names_are_kept_and_searchable(ctx):
    names = {o.name for o in ctx.catalog.operators()}
    assert {"Jäger", "Nøkk", "Capitão", "Tubarão", "Skopós"} <= names
    with ctx.db.connection() as conn:
        from app.repositories.catalog_repo import CatalogRepository
        assert CatalogRepository(conn).find_operator("jager").name == "Jäger"


# --- Mises à jour ----------------------------------------------------------------------------

def test_reapplying_same_catalog_changes_nothing(ctx, real_ctx):
    diff = ctx.catalog_import.preview(parse_catalog(without_r6data(BUNDLED)))
    assert not diff.has_changes and diff.newly_affected_presets == 0
    diff = real_ctx.catalog_import.preview(parse_catalog(BUNDLED))
    assert not diff.has_changes and diff.newly_affected_presets == 0


def test_preview_never_writes(ctx):
    data = variant(catalog_version="2027.1.1")
    data["operators"] = [o for o in data["operators"] if o["name"] != "Ash"]
    diff = ctx.catalog_import.preview(parse_catalog(data))
    assert diff.retired_operators == ["Ash"]
    assert by_name(ctx, "Ash").is_active
    assert ctx.catalog.info().catalog_version == BUNDLED["catalog_version"]


def test_removed_operator_is_retired_and_presets_stay_usable(ctx, draft):
    pid = ctx.presets.create(draft("Ash principal"))
    data = variant(catalog_version="2027.1.1")
    data["operators"] = [o for o in data["operators"] if o["name"] != "Ash"]
    diff = ctx.catalog_import.apply(parse_catalog(data))
    assert diff.retired_operators == ["Ash"] and diff.newly_affected_presets == 1
    assert "Ash" not in {o.name for o in ctx.catalog.operators()}
    preset = ctx.presets.get(pid)
    assert preset.reference_ok
    ctx.presets.update(pid, draft("Ash renommé"))  # toujours modifiable
    # Réimport du catalogue complet : Ash revient.
    back = ctx.catalog_import.apply(parse_catalog(variant(catalog_version="2027.1.2")))
    assert back.reactivated_operators == ["Ash"] and by_name(ctx, "Ash").is_active


def test_weapon_removed_from_operator_is_retired_not_deleted(ctx, draft):
    pid = ctx.presets.create(draft("Ash G36", weapon="G36C"))
    data = variant(catalog_version="2027.1.1")
    ash = operator(data, "Ash")
    ash["weapons"] = [w for w in ash["weapons"] if w["name"] != "G36C"]
    diff = ctx.catalog_import.apply(parse_catalog(data))
    assert diff.retired_links == ["Ash : G36C"] and diff.updated_operators == ["Ash"]
    assert "G36C" not in weapon_names(ctx, "Ash")
    retired = {w.name: w.is_active for w in ctx.catalog.weapons_for(by_name(ctx, "Ash").id, include_inactive=True)}
    assert retired["G36C"] is False
    assert ctx.presets.get(pid).reference_ok
    # G36C est aussi portée par Iana : l'arme reste active globalement.
    assert any(w.name == "G36C" for w in ctx.catalog.all_weapons())


def test_new_operator_and_weapon_and_side_change(ctx):
    data = variant(catalog_version="2027.1.1")
    data["operators"].append({
        "name": "Nouvel Opérateur", "side": "Défense", "status": "to_verify", "verified_at": "2027-01-01",
        "sources": [{"name": "Test", "url": "https://example.org/op"}],
        "weapons": [{"name": "Arme Inédite", "slot": "Principale", "status": "to_verify"},
                    {"name": "P12", "slot": "Secondaire", "status": "to_verify"}]})
    operator(data, "Ash")["side"] = "Défense"
    diff = ctx.catalog_import.apply(parse_catalog(data))
    assert diff.added_operators == ["Nouvel Opérateur"] and diff.added_weapons == ["Arme Inédite"]
    assert "Ash" in diff.updated_operators and by_name(ctx, "Ash").side == "Défense"
    assert weapon_names(ctx, "Nouvel Opérateur") == {"Arme Inédite", "P12"}


def test_downgrade_is_flagged(ctx):
    diff = ctx.catalog_import.preview(parse_catalog(variant(catalog_version="2020.1.1")))
    assert diff.is_downgrade


def test_ensure_bundled_skips_older_or_equal_version(ctx, tmp_path):
    path = tmp_path / "old.json"
    path.write_text(json.dumps(variant(catalog_version="2020.1.1")), encoding="utf-8")
    assert ctx.catalog_import.ensure_bundled(path) is None
    assert ctx.catalog_import.ensure_bundled(BUNDLED_CATALOG) is None


def test_v02_demo_database_is_upgraded_to_sourced_catalog_without_losing_presets(tmp_path):
    path = tmp_path / "v02.db"
    make_v02_database(path, """
        INSERT INTO presets(name, operator_id, weapon_id, optic) VALUES ('Ash R4', 1, 1, 'Holo'),
               ('Mute MP5K', 4, 5, '');
    """)
    ctx = build_context(path)
    presets = {p.name: p for p in ctx.presets.search()}
    assert presets["Ash R4"].operator_name == "Ash" and presets["Ash R4"].weapon_name == "R4-C"
    assert all(p.reference_ok for p in presets.values())
    assert by_name(ctx, "Mute").data_status == "verified"
    assert len(ctx.catalog.operators()) == 78


# --- Validation des fichiers -----------------------------------------------------------------

def _broken(mutate):
    data = variant()
    mutate(data)
    return data


@pytest.mark.parametrize("data, message", [
    ([], "objet JSON"),
    (_broken(lambda d: d.update(format="autre")), "pas un catalogue"),
    (_broken(lambda d: d.update(schema_version=3)), "schéma"),
    (_broken(lambda d: d.update(catalog_version="v1")), "AAAA.M.J"),
    (_broken(lambda d: d.update(operators=[])), "vide"),
    (_broken(lambda d: d["operators"].append(copy.deepcopy(d["operators"][0]))), "plusieurs fois"),
    (_broken(lambda d: d["operators"][0].update(side="Neutre")), "côté ou statut"),
    (_broken(lambda d: d["operators"][0]["sources"][0].update(url="http://exemple.org")), "https://"),
    (_broken(lambda d: d["operators"][0].update(sources=[])), "source"),
    (_broken(lambda d: d["operators"][0]["weapons"][0].update(slot="Secondaire")), "principale et secondaire"),
    (_broken(lambda d: d["operators"][0]["weapons"].append("x")), "objet attendu"),
])
def test_invalid_catalogs_are_rejected(data, message):
    with pytest.raises(CatalogError, match=message):
        parse_catalog(data)


def test_catalog_file_limits(tmp_path):
    big = tmp_path / "big.json"
    big.write_bytes(b" " * (2 * 1024 * 1024 + 1))
    with pytest.raises(CatalogError, match="volumineux"):
        load_catalog_file(big)
    bad = tmp_path / "bad.json"
    bad.write_text("{oups", encoding="utf-8")
    with pytest.raises(CatalogError, match="JSON invalide"):
        load_catalog_file(bad)


def test_invalid_catalog_import_leaves_database_untouched(ctx):
    before = len(ctx.catalog.operators())
    with pytest.raises(CatalogError):
        ctx.catalog_import.apply(parse_catalog(_broken(lambda d: d.update(operators=[]))))
    assert len(ctx.catalog.operators()) == before


# --- Interface -------------------------------------------------------------------------------

def test_catalog_page_import_flow(qtbot, ctx, draft, tmp_path):
    from app.ui.main_window import MainWindow
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    pid = ctx.presets.create(draft("Ash G36", weapon="G36C"))
    data = variant(catalog_version="2027.1.1")
    ash = operator(data, "Ash")
    ash["weapons"] = [w for w in ash["weapons"] if w["name"] != "G36C"]
    path = tmp_path / "cat.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    page = win.catalog
    seen = []
    page.choose_catalog_path = lambda: str(path)
    page.confirm_import = lambda diff: seen.append(diff) or True
    page.inform = lambda *a: None
    page.import_catalog()
    assert seen[0].retired_links == ["Ash : G36C"]
    assert page.title.text() == "Version 2027.1.1"
    # La bibliothèque montre l'arme comme retirée mais ouvre toujours le preset.
    lib = win.library
    lib.confirm = lambda *a: True
    lib.refresh_list()
    lib.preset_list.setCurrentRow(lib.visible_ids().index(pid))
    assert "retirée" in lib.weapon.currentText() and not lib.warning_label.isVisibleTo(lib)


def test_catalog_page_rejects_bad_file_with_message(qtbot, ctx, tmp_path):
    from app.ui.catalog_page import CatalogPage
    page = CatalogPage(ctx)
    qtbot.addWidget(page)
    path = tmp_path / "bad.json"
    path.write_text('{"format": "autre"}', encoding="utf-8")
    warnings = []
    page.choose_catalog_path = lambda: str(path)
    page.warn = lambda title, text: warnings.append(text)
    page.import_catalog()
    assert "pas un catalogue" in warnings[0]


def test_catalog_page_status_filter(qtbot, ctx):
    from app.ui.catalog_page import CatalogPage
    page = CatalogPage(ctx)
    qtbot.addWidget(page)
    page.status_filter.setCurrentIndex(page.status_filter.findData("to_verify"))
    attack = page.tree.topLevelItem(0)
    visible = [attack.child(i).text(0) for i in range(attack.childCount()) if not attack.child(i).isHidden()]
    assert "Blackbeard" in visible and "Ash" not in visible


# --- Accessoires R6Data du catalogue livré ------------------------------------------------------

def test_bundled_attachments_are_sourced_dated_and_to_verify(real_ctx):
    catalog = parse_catalog(BUNDLED)
    assert BUNDLED["schema_version"] == 2
    r6 = next(s for s in catalog.sources if s.name == "R6Data")
    assert r6.retrieved_at == "2026-12-15" and "b9f028576b9d02a262fdf324f2fd46e28ee5f64e" in r6.url
    pairs = [(o, w) for o in catalog.operators for w in o.weapons]
    # 265 couples trouvés dans R6Data, dont 9 sans aucun accessoire (tous les emplacements à null)
    assert sum(1 for _, w in pairs if w.attachments) == 256 and len(pairs) == 317
    sledge = next(o for o in catalog.operators if o.name == "Sledge")
    assert "src/operators/sledge/index.ts" in sledge.sources[2].url and sledge.sources[2].retrieved_at == "2026-12-15"
    l85 = dict(((c, n), True) for c, n in next(w for w in sledge.weapons if w.name == "L85A2").attachments)
    assert {("optic", "Red Dot A"), ("optic", "Magnified C"), ("barrel", "Suppressor"),
            ("grip", "Angled Grip"), ("underbarrel", "Laser")} <= set(l85)
    assert ("barrel", "Extended Barrel") not in l85                           # BARRELS_NO_EXTENDED_BARREL
    noms = {n for _, w in pairs for _, n in w.attachments}
    assert "Telescopic A" in noms and not any(n.endswith(".") for n in noms)
    # Opérateur absent de R6Data : aucun accessoire, aucune source R6Data
    striker = next(o for o in catalog.operators if o.name == "Striker")
    assert not any(w.attachments for w in striker.weapons) and len(striker.sources) == 2


def test_bundled_attachments_are_suggested_but_never_block(real_ctx):
    ops = {o.name: o.id for o in real_ctx.catalog.operators()}
    weapons = {w.name: w.id for w in real_ctx.catalog.all_weapons()}
    found = real_ctx.attachments.suggestions(ops["Sledge"], weapons["L85A2"])
    assert "Red Dot A" in [a.name for a in found["optic"]]
    assert all(a.origin == "catalog" and a.data_status == "to_verify" for a in found["optic"])
    # Liste à vérifier : une saisie hors liste reste possible (accessoire plus récent que la source)
    pid = real_ctx.presets.create(PresetDraft("Sledge", ops["Sledge"], weapons["L85A2"], optic="Nouveau viseur"))
    assert real_ctx.presets.get(pid).optic == "Nouveau viseur"


def test_raw_r6data_record_matches_the_extractor(tmp_path):
    raw = json.loads((ROOT / "docs" / "sources" / "r6data_2026-12-15.json").read_text(encoding="utf-8"))
    assert raw["commit"] == "b9f028576b9d02a262fdf324f2fd46e28ee5f64e" and raw["license"].startswith("MIT")
    assert len(raw["operators"]) == 71 and sum(len(o["weapons"]) for o in raw["operators"]) == 271
    assert not any(o["slug"].startswith("recruit") for o in raw["operators"])