import json
import sqlite3

import pytest

from app.bootstrap import build_context
from app.services.exchange_service import (FORMAT_ID, MAX_FILE_BYTES, ExchangeError, ImportStrategy)


def write(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def entry(**overrides):
    base = {"name": "Importé", "operator": {"name": "Ash", "side": "Attaque"},
            "weapon": {"name": "R4-C", "slot": "Principale"}, "attachments": {"optic": "Holo"}, "notes": ""}
    base.update(overrides)
    return base


def v2(*entries):
    return {"format": FORMAT_ID, "schema_version": 2, "presets": list(entries)}


def test_export_then_import_into_blank_database_with_different_ids(ctx, draft, tmp_path):
    ctx.presets.create(draft("Ash — R4 ✓", optic="ACOG", notes="Défense « rush »\nligne 2 ü"))
    ctx.presets.create(draft("Mute", operator="Mute", weapon="MP5K"))
    out = tmp_path / "export.json"
    assert ctx.exchange.export(out).exported == 2
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema_version"] == 3 and "operator_id" not in json.dumps(data)

    # Base cible où les identifiants SQLite sont décalés.
    other_path = tmp_path / "other.db"
    other = build_context(other_path)
    conn = sqlite3.connect(other_path)
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("UPDATE operators SET id = id + 100")
    conn.execute("UPDATE operator_weapons SET operator_id = operator_id + 100")
    conn.commit()
    conn.close()

    report = other.exchange.analyze(out)
    assert (report.new_count, report.issues) == (2, [])
    assert other.exchange.apply(report, ImportStrategy.SKIP).added == 2
    imported = {p.name: p for p in other.presets.search()}
    assert imported["Ash — R4 ✓"].operator_name == "Ash" and imported["Ash — R4 ✓"].reference_ok
    assert imported["Ash — R4 ✓"].notes == "Défense « rush »\nligne 2 ü"
    assert imported["Mute"].weapon_name == "MP5K"


def test_export_selected_ids_only_and_skips_invalid_references(ctx, draft, tmp_path):
    keep = ctx.presets.create(draft("Gardé"))
    ctx.presets.create(draft("Autre"))
    with ctx.db.connection() as conn:
        conn.execute("UPDATE presets SET weapon_id = NULL WHERE name = 'Autre'")
    out = tmp_path / "x.json"
    assert ctx.exchange.export(out, [keep]).exported == 1
    result = ctx.exchange.export(out)
    assert (result.exported, result.skipped_invalid) == (1, 1)


@pytest.mark.parametrize("content, message", [
    ("{pas du json", "JSON invalide"),
    ("[]", "objet JSON"),
    ('{"schema_version": 4, "presets": []}', "Version de schéma"),
    ('{"schema_version": true, "presets": []}', "Version de schéma"),
    ('{"schema_version": 2, "presets": []}', "pas un export"),
    ('{"format": "r6pm-presets", "schema_version": 2, "presets": {}}', "liste"),
])
def test_invalid_files_are_rejected_with_readable_message(ctx, tmp_path, content, message):
    path = tmp_path / "bad.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ExchangeError, match=message):
        ctx.exchange.analyze(path)


def test_non_utf8_file_is_rejected(ctx, tmp_path):
    path = tmp_path / "latin1.json"
    path.write_bytes('{"name": "é"}'.encode("latin-1"))
    with pytest.raises(ExchangeError, match="UTF-8"):
        ctx.exchange.analyze(path)


def test_too_large_file_is_rejected_before_reading(ctx, tmp_path):
    path = tmp_path / "big.json"
    path.write_bytes(b" " * (MAX_FILE_BYTES + 1))
    with pytest.raises(ExchangeError, match="trop volumineux"):
        ctx.exchange.analyze(path)


def test_unknown_or_invalid_entries_are_reported_and_never_written(ctx, tmp_path):
    path = write(tmp_path / "f.json", v2(
        entry(name="OK"),
        entry(name="Opérateur inconnu", operator={"name": "Personne"}),
        entry(name="Arme inconnue", weapon={"name": "Rien", "slot": "Principale"}),
        entry(name="Non associée", operator={"name": "Smoke"}),
        entry(name="Mauvais côté", operator={"name": "Ash", "side": "Défense"}),
        entry(name=""),
        entry(name={"objet": 1}),
        entry(operator=None),
        entry(uuid="pas-un-uuid"),
        entry(created_at="hier"),
        "pas un objet",
    ))
    report = ctx.exchange.analyze(path)
    assert [c.draft.name for c in report.candidates] == ["OK"]
    assert len(report.issues) == 10
    ctx.exchange.apply(report, ImportStrategy.SKIP)
    assert [p.name for p in ctx.presets.search()] == ["OK"]
    assert all(p.reference_ok for p in ctx.presets.search())


def test_duplicate_strategies(ctx, draft, tmp_path):
    pid = ctx.presets.create(draft("Original", optic="Holo"))
    out = tmp_path / "e.json"
    ctx.exchange.export(out)
    data = json.loads(out.read_text(encoding="utf-8"))
    data["presets"][0]["attachments"]["optic"] = "ACOG"
    write(out, data)

    report = ctx.exchange.analyze(out)
    assert len(report.conflicts) == 1 and report.conflicts[0].conflict_id == pid

    assert ctx.exchange.apply(report, ImportStrategy.SKIP).skipped == 1
    assert ctx.presets.get(pid).optic == "Holo"

    assert ctx.exchange.apply(report, ImportStrategy.REPLACE).replaced == 1
    assert ctx.presets.get(pid).optic == "ACOG" and ctx.presets.count() == 1

    assert ctx.exchange.apply(report, ImportStrategy.ADD).added == 1
    presets = ctx.presets.search()
    assert len(presets) == 2 and len({p.uuid for p in presets}) == 2


def test_reimporting_same_file_twice_does_not_double_with_skip(ctx, tmp_path):
    path = write(tmp_path / "f.json", v2(entry(), entry(name="Sans uuid")))
    ctx.exchange.apply(ctx.exchange.analyze(path), ImportStrategy.SKIP)
    second = ctx.exchange.analyze(path)
    assert len(second.conflicts) == 2  # détecté par contenu identique
    ctx.exchange.apply(second, ImportStrategy.SKIP)
    assert ctx.presets.count() == 2


def test_same_uuid_twice_in_file_is_an_issue(ctx, tmp_path):
    uid = "6f1c1a52-6c1e-4d2f-9d43-6a0b7a6d2f11"
    report = ctx.exchange.analyze(write(tmp_path / "f.json", v2(entry(uuid=uid), entry(name="B", uuid=uid))))
    assert len(report.candidates) == 1 and "plusieurs fois" in report.issues[0].message


def test_v1_files_still_readable_but_flagged(ctx, ids, tmp_path):
    path = write(tmp_path / "v1.json", {"schema_version": 1, "presets": [
        {"name": "Ancien", "operator_id": ids["op"]["Ash"], "weapon_id": ids["w"]["R4-C"], "optic": "Holo"},
        {"name": "Orphelin", "operator_id": None, "weapon_id": None},
        {"name": "Faux id", "operator_id": "1", "weapon_id": 1},
        {"name": "Mélange", "operator_id": ids["op"]["Smoke"], "weapon_id": ids["w"]["R4-C"]},
    ]})
    report = ctx.exchange.analyze(path)
    assert report.uses_local_ids
    assert [c.draft.name for c in report.candidates] == ["Ancien"]
    assert len(report.issues) == 3


def test_apply_is_atomic_if_catalog_changed_since_analysis(ctx, tmp_path):
    report = ctx.exchange.analyze(write(tmp_path / "f.json", v2(entry(name="A"), entry(name="B"))))
    with ctx.db.connection() as conn:
        conn.execute("DELETE FROM operator_weapons")
    with pytest.raises(Exception):
        ctx.exchange.apply(report, ImportStrategy.SKIP)
    assert ctx.presets.count() == 0
