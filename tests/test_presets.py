import pytest

from app.domain.errors import NotFoundError, ValidationError
from app.domain.models import PresetDraft, PresetFilter
from app.domain.validation import NAME_MAX
from app.services.preset_service import PresetService, copy_name


def names(ctx, **flt):
    return sorted(p.name for p in ctx.presets.search(PresetFilter(**flt)))


def test_several_presets_on_same_operator_and_weapon(ctx, draft):
    for n in ("A", "B", "C"):
        ctx.presets.create(draft(n))
    assert names(ctx) == ["A", "B", "C"]


def test_update_modifies_without_duplicating(ctx, draft):
    pid = ctx.presets.create(draft("Avant", optic="Holo"))
    ctx.presets.update(pid, draft("Après", weapon="G36C", optic="ACOG"))
    presets = ctx.presets.search()
    assert len(presets) == 1
    assert (presets[0].name, presets[0].weapon_name, presets[0].optic) == ("Après", "G36C", "ACOG")


def test_update_of_missing_preset_raises(ctx, draft):
    with pytest.raises(NotFoundError):
        ctx.presets.update(9999, draft())


def test_update_sets_updated_at_and_keeps_created_at(ctx, draft):
    times = iter(["2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z"])
    service = PresetService(ctx.db, clock=lambda: next(times))
    pid = service.create(draft())
    service.update(pid, draft("Renommé"))
    preset = service.get(pid)
    assert (preset.created_at, preset.updated_at) == ("2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z")


def test_duplicate_gives_unique_names_and_copies_fields(ctx, draft):
    pid = ctx.presets.create(draft("Base", optic="Holo", notes="n"))
    first = ctx.presets.get(ctx.presets.duplicate(pid))
    second = ctx.presets.get(ctx.presets.duplicate(pid))
    third = ctx.presets.get(ctx.presets.duplicate(first.id))
    assert (first.name, second.name, third.name) == ("Base (copie)", "Base (copie 2)", "Base (copie 3)")
    assert (first.optic, first.notes, first.weapon_id) == ("Holo", "n", ctx.presets.get(pid).weapon_id)
    assert first.uuid != ctx.presets.get(pid).uuid


def test_copy_name_respects_max_length():
    assert len(copy_name("x" * NAME_MAX, set())) == NAME_MAX


def test_delete(ctx, draft):
    pid = ctx.presets.create(draft())
    ctx.presets.delete(pid)
    assert ctx.presets.search() == []
    with pytest.raises(NotFoundError):
        ctx.presets.delete(pid)


def test_search_on_name_operator_weapon_and_notes(ctx, draft):
    ctx.presets.create(draft("Entrée", notes="rush plafond"))
    ctx.presets.create(draft("Ancre", operator="Smoke", weapon="M590A1"))
    assert names(ctx, text="smoke") == ["Ancre"]
    assert names(ctx, text="m590") == ["Ancre"]
    assert names(ctx, text="PLAFOND") == ["Entrée"]
    assert names(ctx, text="entree") == ["Entrée"]  # sans accent, sans casse


def test_search_treats_like_wildcards_literally(ctx, draft):
    ctx.presets.create(draft("100% vertical"))
    ctx.presets.create(draft("1000 vertical"))
    ctx.presets.create(draft("a_b"))
    ctx.presets.create(draft("axb"))
    assert names(ctx, text="100%") == ["100% vertical"]
    assert names(ctx, text="a_b") == ["a_b"]


def test_filters_side_operator_weapon_combined(ctx, draft, ids):
    ctx.presets.create(draft("Ash R4", weapon="R4-C"))
    ctx.presets.create(draft("Ash G36", weapon="G36C"))
    ctx.presets.create(draft("Sledge", operator="Sledge", weapon="L85A2"))
    ctx.presets.create(draft("Mute", operator="Mute", weapon="MP5K"))
    assert names(ctx, side="Attaque") == ["Ash G36", "Ash R4", "Sledge"]
    assert names(ctx, side="Défense") == ["Mute"]
    assert names(ctx, operator_id=ids["op"]["Ash"]) == ["Ash G36", "Ash R4"]
    assert names(ctx, operator_id=ids["op"]["Ash"], weapon_id=ids["w"]["G36C"]) == ["Ash G36"]
    assert names(ctx, side="Défense", operator_id=ids["op"]["Ash"]) == []


def test_weapon_not_linked_to_operator_is_refused(ctx, draft, ids):
    bad = PresetDraft("Smoke R4", ids["op"]["Smoke"], ids["w"]["R4-C"])
    with pytest.raises(ValidationError, match="n'est pas associée"):
        ctx.presets.create(bad)


@pytest.mark.parametrize("op, weapon", [(None, 1), (1, None), (999, 1), (1, 999)])
def test_missing_or_unknown_references_are_refused(ctx, op, weapon):
    with pytest.raises(ValidationError):
        ctx.presets.create(PresetDraft("X", op, weapon))


def test_name_validation(ctx, draft):
    with pytest.raises(ValidationError, match="Nom"):
        ctx.presets.create(draft("   "))
    with pytest.raises(ValidationError, match="80 caractères"):
        ctx.presets.create(draft("x" * (NAME_MAX + 1)))


def test_text_is_cleaned_and_optional_fields_can_be_empty(ctx, draft):
    pid = ctx.presets.create(draft("  Nom\tavec\x00 contrôle  ", notes="ligne 1\r\nligne 2\x07"))
    preset = ctx.presets.get(pid)
    assert preset.name == "Nom avec contrôle"
    assert preset.notes == "ligne 1\nligne 2"
    assert (preset.optic, preset.barrel, preset.grip) == ("", "", "")
