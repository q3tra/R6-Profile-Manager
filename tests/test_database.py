import os
import sqlite3

import pytest

from app.bootstrap import adopt_legacy_database, build_context
from app.domain.models import PresetFilter
from app.infra import paths
from app.infra.migrations import (LATEST_VERSION, MIGRATIONS, DatabaseTooNewError, MigrationError, migrate)

from .conftest import make_v02_database


def user_version(path):
    conn = sqlite3.connect(path)
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


def test_fresh_database_is_at_latest_version_with_bundled_catalog(tmp_path):
    ctx = build_context(tmp_path / "r6.db")
    assert user_version(ctx.db.path) == LATEST_VERSION
    assert len(ctx.catalog.operators()) == 78
    assert all(o.data_status in ("verified", "to_verify") for o in ctx.catalog.operators())
    assert ctx.catalog.info().catalog_version == ctx.catalog_update.new_version
    assert ctx.migration.backup_path is None  # rien à sauvegarder sur une base vierge


def test_reopen_keeps_data_and_does_not_migrate_or_reimport_again(tmp_path):
    first = build_context(tmp_path / "r6.db")
    ash = next(o for o in first.catalog.operators() if o.name == "Ash")
    weapon = first.catalog.weapons_for(ash.id)[0]
    from app.domain.models import PresetDraft
    first.presets.create(PresetDraft("Persistant", ash.id, weapon.id))
    second = build_context(tmp_path / "r6.db")
    assert not second.migration.migrated and second.catalog_update is None
    assert [p.name for p in second.presets.search()] == ["Persistant"]
    assert len(second.catalog.operators()) == 78


def test_v02_database_migrates_without_losing_presets(tmp_path):
    path = tmp_path / "v02.db"
    make_v02_database(path, """
        INSERT INTO presets(name, operator_id, weapon_id, optic, notes, created_at, updated_at)
        VALUES ('Ash principal', 1, 1, 'Holo', 'Accentué é', '2026-01-02 03:04:05', '2026-01-02 03:04:05'),
               ('Smoke', 3, 4, NULL, NULL, '2026-01-03 00:00:00', '2026-01-03 00:00:00'),
               ('Orphelin', 3, NULL, '', '', '2026-01-04 00:00:00', '2026-01-04 00:00:00');
    """)
    ctx = build_context(path)
    assert ctx.migration.from_version == 0 and ctx.migration.to_version == LATEST_VERSION
    assert ctx.migration.backup_path is not None and ctx.migration.backup_path.exists()
    presets = {p.name: p for p in ctx.presets.search()}
    assert set(presets) == {"Ash principal", "Smoke", "Orphelin"}
    ash = presets["Ash principal"]
    assert (ash.operator_name, ash.weapon_name, ash.optic, ash.notes) == ("Ash", "R4-C", "Holo", "Accentué é")
    assert ash.created_at == "2026-01-02T03:04:05Z" and ash.reference_ok
    assert presets["Smoke"].optic == "" and presets["Smoke"].reference_ok
    assert not presets["Orphelin"].reference_ok
    assert len({p.uuid for p in presets.values()}) == 3


def test_same_weapon_on_two_operators_is_merged_into_one_shared_weapon(tmp_path):
    path = tmp_path / "v02.db"
    make_v02_database(path, """
        INSERT INTO weapons(operator_id, name, slot) VALUES (2, 'R4-C', 'Principale');
        INSERT INTO presets(name, operator_id, weapon_id) VALUES ('Sledge R4', 2, 6);
    """)
    ctx = build_context(path, bundled_catalog=None)  # migration seule, sans catalogue
    r4 = [w for w in ctx.catalog.all_weapons() if w.name == "R4-C"]
    assert len(r4) == 1
    assert {o.name for o in ctx.catalog.operators_sharing(r4[0].id)} == {"Ash", "Sledge"}
    preset = ctx.presets.search(PresetFilter(text="Sledge R4"))[0]
    assert preset.weapon_id == r4[0].id and preset.reference_ok


def test_failed_migration_rolls_back_and_keeps_backup(tmp_path):
    path = tmp_path / "v02.db"
    make_v02_database(path, "INSERT INTO presets(name, operator_id, weapon_id) VALUES ('Intact', 1, 1);")

    def broken(conn):
        conn.execute("DROP TABLE presets")
        raise RuntimeError("panne simulée")

    with pytest.raises(MigrationError, match="panne simulée"):
        migrate(path, tmp_path / "backups", MIGRATIONS[:1] + [(2, "cassée", broken)])
    assert user_version(path) == 1  # migration 1 validée, migration 2 annulée
    conn = sqlite3.connect(path)
    assert conn.execute("SELECT name FROM presets").fetchall() == [("Intact",)]
    conn.close()
    assert len(list((tmp_path / "backups").glob("*.db"))) == 1


def test_database_from_newer_version_is_refused(tmp_path):
    path = tmp_path / "future.db"
    conn = sqlite3.connect(path)
    conn.execute(f"PRAGMA user_version = {LATEST_VERSION + 1}")
    conn.close()
    with pytest.raises(DatabaseTooNewError):
        build_context(path)


def test_foreign_keys_are_enforced(ctx):
    with pytest.raises(sqlite3.IntegrityError):
        with ctx.db.connection() as conn:
            conn.execute("INSERT INTO operator_weapons(operator_id, weapon_id) VALUES (999, 999)")


def test_connections_are_closed_so_file_can_be_renamed(ctx, draft, tmp_path):
    ctx.presets.create(draft())
    ctx.presets.search(PresetFilter(text="x"))
    moved = tmp_path / "moved.db"
    os.replace(ctx.db.path, moved)  # échoue sous Windows si une connexion reste ouverte
    assert moved.exists()


def test_data_dir_uses_override_then_localappdata(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(tmp_path / "custom"))
    assert paths.database_path() == tmp_path / "custom" / paths.DB_FILENAME
    monkeypatch.delenv(paths.ENV_DATA_DIR)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert paths.data_dir() == tmp_path / "local" / paths.APP_DIR_NAME


def test_legacy_database_is_copied_not_moved(tmp_path):
    legacy = tmp_path / "old" / "r6_profiles.db"
    legacy.parent.mkdir()
    make_v02_database(legacy, "INSERT INTO presets(name, operator_id, weapon_id) VALUES ('Ancien', 1, 1);")
    target = tmp_path / "new" / "r6_profiles.db"
    ctx = build_context(target, legacy_path=legacy)
    assert ctx.adopted_legacy_db == legacy and legacy.exists()
    assert [p.name for p in ctx.presets.search()] == ["Ancien"]
    assert adopt_legacy_database(target, legacy) is None  # jamais d'écrasement d'une base existante
