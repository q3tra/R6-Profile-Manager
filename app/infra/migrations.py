"""Migrations SQLite numérotées (PRAGMA user_version).

Règles :
- sauvegarde du fichier avant toute migration d'une base existante ;
- chaque migration s'exécute dans sa propre transaction ;
- contrôle des clés étrangères avant validation ;
- une base plus récente que l'application est refusée.
"""
from __future__ import annotations

import logging
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)


class MigrationError(Exception):
    pass


class DatabaseTooNewError(MigrationError):
    pass


@dataclass(frozen=True)
class MigrationReport:
    from_version: int
    to_version: int
    backup_path: Path | None

    @property
    def migrated(self) -> bool:
        return self.from_version != self.to_version


def _run_script(conn: sqlite3.Connection, script: str) -> None:
    # executescript() valide la transaction en cours : on exécute instruction par instruction.
    for statement in script.split(";"):
        if statement.strip():
            conn.execute(statement)


# --- Migration 1 : schéma V0.2 (no-op sur une base V0.2 existante) -------------------------

def _m1_baseline_v02(conn: sqlite3.Connection) -> None:
    _run_script(conn, """
        CREATE TABLE IF NOT EXISTS operators (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
            side TEXT NOT NULL CHECK(side IN ('Attaque','Défense'))
        );
        CREATE TABLE IF NOT EXISTS weapons (
            id INTEGER PRIMARY KEY, operator_id INTEGER NOT NULL REFERENCES operators(id) ON DELETE CASCADE,
            name TEXT NOT NULL, slot TEXT NOT NULL DEFAULT 'Principale'
        );
        CREATE TABLE IF NOT EXISTS presets (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL,
            operator_id INTEGER REFERENCES operators(id) ON DELETE SET NULL,
            weapon_id INTEGER REFERENCES weapons(id) ON DELETE SET NULL,
            optic TEXT DEFAULT '', barrel TEXT DEFAULT '', grip TEXT DEFAULT '',
            notes TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)


# --- Migration 2 : armes partagées, traçabilité, identifiants stables -----------------------

def _normalize_timestamp(value: object) -> str:
    """'YYYY-MM-DD HH:MM:SS' (CURRENT_TIMESTAMP, UTC) -> 'YYYY-MM-DDTHH:MM:SSZ'."""
    text = str(value or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            continue
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _m2_catalog_relations(conn: sqlite3.Connection) -> None:
    _run_script(conn, """
        CREATE TABLE operators_new (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            side TEXT NOT NULL CHECK(side IN ('Attaque','Défense')),
            icon_path TEXT,
            is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)),
            data_status TEXT NOT NULL DEFAULT 'to_verify' CHECK(data_status IN ('demo','to_verify','verified')),
            source_name TEXT, source_url TEXT, verified_at TEXT
        );
        CREATE TABLE weapons_new (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            slot TEXT NOT NULL CHECK(slot IN ('Principale','Secondaire')),
            icon_path TEXT,
            data_status TEXT NOT NULL DEFAULT 'to_verify' CHECK(data_status IN ('demo','to_verify','verified')),
            source_name TEXT, source_url TEXT, verified_at TEXT,
            UNIQUE(name, slot)
        );
        CREATE TABLE presets_new (
            id INTEGER PRIMARY KEY,
            uuid TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            operator_id INTEGER REFERENCES operators(id) ON DELETE RESTRICT,
            weapon_id INTEGER REFERENCES weapons(id) ON DELETE RESTRICT,
            optic TEXT NOT NULL DEFAULT '',
            barrel TEXT NOT NULL DEFAULT '',
            grip TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        INSERT INTO operators_new(id, name, side, data_status)
            SELECT id, name, side, 'demo' FROM operators
    """)

    # Fusion des armes de même nom et même emplacement (une arme peut être partagée).
    canonical: dict[tuple[str, str], int] = {}
    remap: dict[int, int] = {}
    links: set[tuple[int, int]] = set()
    for row in conn.execute("SELECT id, operator_id, name, slot FROM weapons ORDER BY id"):
        weapon_id, operator_id, name, slot = row
        slot = "Secondaire" if slot == "Secondaire" else "Principale"
        key = (name, slot)
        if key not in canonical:
            canonical[key] = weapon_id
            conn.execute(
                "INSERT INTO weapons_new(id, name, slot, data_status) VALUES (?,?,?,'demo')",
                (weapon_id, name, slot),
            )
        remap[weapon_id] = canonical[key]
        links.add((operator_id, canonical[key]))

    for row in conn.execute(
        "SELECT id, name, operator_id, weapon_id, optic, barrel, grip, notes, created_at, updated_at "
        "FROM presets ORDER BY id"
    ).fetchall():
        (pid, name, operator_id, weapon_id, optic, barrel, grip, notes, created, updated) = row
        conn.execute(
            "INSERT INTO presets_new(id, uuid, name, operator_id, weapon_id, optic, barrel, grip, notes,"
            " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (pid, str(uuid.uuid4()), name, operator_id, remap.get(weapon_id, weapon_id) if weapon_id else None,
             optic or "", barrel or "", grip or "", notes or "",
             _normalize_timestamp(created), _normalize_timestamp(updated)),
        )

    _run_script(conn, """
        DROP TABLE presets;
        DROP TABLE weapons;
        DROP TABLE operators;
        ALTER TABLE operators_new RENAME TO operators;
        ALTER TABLE weapons_new RENAME TO weapons;
        ALTER TABLE presets_new RENAME TO presets;
        CREATE TABLE operator_weapons (
            operator_id INTEGER NOT NULL REFERENCES operators(id) ON DELETE CASCADE,
            weapon_id INTEGER NOT NULL REFERENCES weapons(id) ON DELETE CASCADE,
            PRIMARY KEY(operator_id, weapon_id)
        );
        CREATE INDEX idx_operator_weapons_weapon ON operator_weapons(weapon_id);
        CREATE INDEX idx_presets_operator ON presets(operator_id);
        CREATE INDEX idx_presets_weapon ON presets(weapon_id)
    """)
    conn.executemany("INSERT INTO operator_weapons(operator_id, weapon_id) VALUES (?,?)", sorted(links))


# --- Migration 3 : catalogue versionné, liens actifs/retirés, sources par opérateur -----------

def _m3_catalog_versioning(conn: sqlite3.Connection) -> None:
    _run_script(conn, """
        ALTER TABLE operator_weapons ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1));
        ALTER TABLE operator_weapons ADD COLUMN data_status TEXT NOT NULL DEFAULT 'demo'
            CHECK(data_status IN ('demo','to_verify','verified'));
        ALTER TABLE weapons ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1));
        CREATE TABLE operator_sources (
            operator_id INTEGER NOT NULL REFERENCES operators(id) ON DELETE CASCADE,
            source_name TEXT NOT NULL,
            url TEXT NOT NULL,
            PRIMARY KEY(operator_id, url)
        );
        CREATE TABLE catalog_info (
            id INTEGER PRIMARY KEY CHECK(id = 1),
            catalog_version TEXT NOT NULL,
            generated_at TEXT NOT NULL,
            imported_at TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE catalog_sources (
            name TEXT NOT NULL,
            url TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT '',
            retrieved_at TEXT NOT NULL DEFAULT '',
            PRIMARY KEY(url)
        )
    """)


# --- Migration 4 : accessoires et compatibilités par opérateur + arme ------------------------

def _m4_attachments(conn: sqlite3.Connection) -> None:
    _run_script(conn, """
        ALTER TABLE presets ADD COLUMN underbarrel TEXT NOT NULL DEFAULT '';
        CREATE TABLE attachments (
            id INTEGER PRIMARY KEY,
            category TEXT NOT NULL CHECK(category IN ('optic','barrel','grip','underbarrel')),
            name TEXT NOT NULL,
            UNIQUE(category, name)
        );
        CREATE TABLE link_attachments (
            operator_id INTEGER NOT NULL,
            weapon_id INTEGER NOT NULL,
            attachment_id INTEGER NOT NULL REFERENCES attachments(id) ON DELETE CASCADE,
            origin TEXT NOT NULL CHECK(origin IN ('catalog','user')),
            data_status TEXT NOT NULL CHECK(data_status IN ('demo','to_verify','verified','user')),
            created_at TEXT NOT NULL,
            PRIMARY KEY(operator_id, weapon_id, attachment_id),
            FOREIGN KEY(operator_id, weapon_id) REFERENCES operator_weapons(operator_id, weapon_id) ON DELETE CASCADE
        );
        CREATE INDEX idx_link_attachments_attachment ON link_attachments(attachment_id)
    """)


# --- Migration 5 : favoris et étiquettes ------------------------------------------------------

def _m5_favorites_tags(conn: sqlite3.Connection) -> None:
    _run_script(conn, """
        ALTER TABLE presets ADD COLUMN is_favorite INTEGER NOT NULL DEFAULT 0 CHECK(is_favorite IN (0, 1));
        CREATE TABLE tags (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            fold_key TEXT NOT NULL UNIQUE
        );
        CREATE TABLE preset_tags (
            preset_id INTEGER NOT NULL REFERENCES presets(id) ON DELETE CASCADE,
            tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
            PRIMARY KEY(preset_id, tag_id)
        );
        CREATE INDEX idx_preset_tags_tag ON preset_tags(tag_id);
        CREATE INDEX idx_presets_favorite ON presets(is_favorite)
    """)


# --- Migration 6 : historique des presets et corbeille -----------------------------------------

def _m6_history_trash(conn: sqlite3.Connection) -> None:
    _run_script(conn, """
        ALTER TABLE presets ADD COLUMN deleted_at TEXT;
        CREATE INDEX idx_presets_deleted ON presets(deleted_at);
        CREATE TABLE preset_revisions (
            id INTEGER PRIMARY KEY,
            preset_id INTEGER NOT NULL REFERENCES presets(id) ON DELETE CASCADE,
            revision INTEGER NOT NULL,
            reason TEXT NOT NULL CHECK(reason IN
                ('baseline','create','update','duplicate','import','replace','restore')),
            snapshot_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(preset_id, revision)
        )
    """)


# --- Migration 7 : images locales fournies par l'utilisateur ------------------------------------

def _m7_images(conn: sqlite3.Connection) -> None:
    # Une image par opérateur, arme ou preset ; le fichier est désigné par son empreinte SHA-256.
    # Pas de clé étrangère possible sur trois tables : un déclencheur retire l'image d'un preset supprimé
    # définitivement (opérateurs et armes ne sont jamais supprimés, seulement désactivés).
    _run_script(conn, """
        CREATE TABLE entity_images (
            kind TEXT NOT NULL CHECK(kind IN ('operator','weapon','preset')),
            entity_id INTEGER NOT NULL,
            image_sha TEXT NOT NULL CHECK(length(image_sha) = 64 AND image_sha NOT GLOB '*[^0-9a-f]*'),
            updated_at TEXT NOT NULL,
            PRIMARY KEY(kind, entity_id)
        );
        CREATE INDEX idx_entity_images_sha ON entity_images(image_sha)
    """)
    # Exécuté seul : le corps du déclencheur contient un « ; » que _run_script découperait.
    conn.execute("""
        CREATE TRIGGER trg_presets_image_cleanup AFTER DELETE ON presets BEGIN
            DELETE FROM entity_images WHERE kind = 'preset' AND entity_id = OLD.id;
        END
    """)


# --- Migration 8 : réglages de l'application --------------------------------------------------

def _m8_settings(conn: sqlite3.Connection) -> None:
    # Valeurs validées par SettingsService ; la table ne stocke que du texte.
    _run_script(conn, """
        CREATE TABLE settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)


# --- Migration 9 : images d'accessoires -----------------------------------------------------------

def _m9_attachment_images(conn: sqlite3.Connection) -> None:
    # SQLite ne sait pas modifier une contrainte CHECK : table reconstruite, contenu recopié à l'identique.
    conn.execute("DROP TRIGGER trg_presets_image_cleanup")
    _run_script(conn, """
        CREATE TABLE entity_images_new (
            kind TEXT NOT NULL CHECK(kind IN ('operator','weapon','preset','attachment')),
            entity_id INTEGER NOT NULL,
            image_sha TEXT NOT NULL CHECK(length(image_sha) = 64 AND image_sha NOT GLOB '*[^0-9a-f]*'),
            updated_at TEXT NOT NULL,
            PRIMARY KEY(kind, entity_id)
        );
        INSERT INTO entity_images_new(kind, entity_id, image_sha, updated_at)
            SELECT kind, entity_id, image_sha, updated_at FROM entity_images;
        DROP TABLE entity_images;
        ALTER TABLE entity_images_new RENAME TO entity_images;
        CREATE INDEX idx_entity_images_sha ON entity_images(image_sha)
    """)
    conn.execute("""
        CREATE TRIGGER trg_presets_image_cleanup AFTER DELETE ON presets BEGIN
            DELETE FROM entity_images WHERE kind = 'preset' AND entity_id = OLD.id;
        END
    """)


Migration = tuple[int, str, Callable[[sqlite3.Connection], None]]

MIGRATIONS: list[Migration] = [
    (1, "schéma V0.2", _m1_baseline_v02),
    (2, "armes partagées, traçabilité, identifiants stables", _m2_catalog_relations),
    (3, "catalogue versionné et sources", _m3_catalog_versioning),
    (4, "accessoires et compatibilités", _m4_attachments),
    (5, "favoris et étiquettes", _m5_favorites_tags),
    (6, "historique et corbeille", _m6_history_trash),
    (7, "images locales", _m7_images),
    (8, "réglages", _m8_settings),
    (9, "images d'accessoires", _m9_attachment_images),
]
LATEST_VERSION = MIGRATIONS[-1][0]


def _backup(conn: sqlite3.Connection, backups_dir: Path, version: int) -> Path:
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = backups_dir / f"r6_profiles-v{version}-{stamp}.db"
    counter = 1
    while target.exists():
        counter += 1
        target = backups_dir / f"r6_profiles-v{version}-{stamp}-{counter}.db"
    dest = sqlite3.connect(target)
    try:
        conn.backup(dest)
    finally:
        dest.close()
    return target


def migrate(db_path: Path, backups_dir: Path, migrations: list[Migration] | None = None) -> MigrationReport:
    migrations = migrations if migrations is not None else MIGRATIONS
    latest = migrations[-1][0]
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, isolation_level=None)
    try:
        current = conn.execute("PRAGMA user_version").fetchone()[0]
        if current > latest:
            raise DatabaseTooNewError(
                f"La base est en version {current}, cette application ne gère que jusqu'à la version {latest}. "
                "Mets l'application à jour."
            )
        if current == latest:
            return MigrationReport(current, current, None)

        has_tables = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0] > 0
        backup = _backup(conn, backups_dir, current) if has_tables else None
        if backup:
            log.info("Sauvegarde avant migration : %s", backup)

        conn.execute("PRAGMA foreign_keys = OFF")
        version = current
        for number, label, apply in migrations:
            if number <= current:
                continue
            conn.execute("BEGIN")
            try:
                apply(conn)
                violations = conn.execute("PRAGMA foreign_key_check").fetchall()
                if violations:
                    raise MigrationError(f"{len(violations)} violation(s) de clé étrangère")
                conn.execute(f"PRAGMA user_version = {int(number)}")
                conn.execute("COMMIT")
            except Exception as exc:
                conn.execute("ROLLBACK")
                log.exception("Échec de la migration %s (%s)", number, label)
                hint = f" Sauvegarde : {backup}." if backup else ""
                raise MigrationError(
                    f"Échec de la migration {number} ({label}) : {exc}. La base est restée en version {version}.{hint}"
                ) from exc
            version = number
            log.info("Migration %s appliquée (%s)", number, label)
        return MigrationReport(current, version, backup)
    finally:
        conn.close()
