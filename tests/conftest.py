import copy
import json
import os
import sqlite3
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app.bootstrap import AppContext, build_context  # noqa: E402
from app.domain.models import PresetDraft  # noqa: E402

V02_SCHEMA = """
CREATE TABLE operators (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
    side TEXT NOT NULL CHECK(side IN ('Attaque','Défense')));
CREATE TABLE weapons (id INTEGER PRIMARY KEY, operator_id INTEGER NOT NULL REFERENCES operators(id) ON DELETE CASCADE,
    name TEXT NOT NULL, slot TEXT NOT NULL DEFAULT 'Principale');
CREATE TABLE presets (id INTEGER PRIMARY KEY, name TEXT NOT NULL,
    operator_id INTEGER REFERENCES operators(id) ON DELETE SET NULL,
    weapon_id INTEGER REFERENCES weapons(id) ON DELETE SET NULL,
    optic TEXT DEFAULT '', barrel TEXT DEFAULT '', grip TEXT DEFAULT '',
    notes TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""


def make_v02_database(path: Path, extra_sql: str = "") -> None:
    """Base identique à celle créée par la V0.2 (schéma + jeu de démonstration)."""
    conn = sqlite3.connect(path)
    conn.executescript(V02_SCHEMA + """
        INSERT INTO operators(name, side) VALUES ('Ash','Attaque'),('Sledge','Attaque'),('Smoke','Défense'),('Mute','Défense');
        INSERT INTO weapons(operator_id, name, slot) VALUES (1,'R4-C','Principale'),(1,'G36C','Principale'),
            (2,'L85A2','Principale'),(3,'M590A1','Principale'),(4,'MP5K','Principale');
    """ + extra_sql)
    conn.commit()
    conn.close()


def without_r6data(catalog: dict) -> dict:
    """Catalogue livré sans les accessoires R6Data : base neutre pour tester la mécanique des accessoires
    avec des noms fictifs. Le contenu réel est testé à part (fixture `real_ctx`)."""
    from app.services.catalog_import_service import seal
    data = copy.deepcopy(catalog)
    data.pop("integrity", None)
    data["sources"] = [s for s in data["sources"] if s.get("id") != "r6data"]
    for op in data["operators"]:
        op["sources"] = [s for s in op["sources"] if s.get("role") != "accessoires"]
        for weapon in op["weapons"]:
            weapon.pop("attachments", None)
            weapon.pop("attachments_status", None)
    return seal(data)


@pytest.fixture(scope="session")
def neutral_catalog(tmp_path_factory) -> Path:
    from app.bootstrap import BUNDLED_CATALOG
    path = tmp_path_factory.mktemp("catalogue") / "r6_catalog_neutre.json"
    path.write_text(json.dumps(without_r6data(json.loads(BUNDLED_CATALOG.read_text(encoding="utf-8"))),
                               ensure_ascii=False), encoding="utf-8")
    return path


@pytest.fixture
def ctx(tmp_path: Path, neutral_catalog: Path) -> AppContext:
    return build_context(tmp_path / "r6.db", bundled_catalog=neutral_catalog)


@pytest.fixture
def real_ctx(tmp_path: Path) -> AppContext:
    """Catalogue livré tel quel, accessoires R6Data compris (base distincte de celle de `ctx`)."""
    return build_context(tmp_path / "r6_reel.db")


@pytest.fixture
def ids(ctx: AppContext) -> dict:
    """Identifiants du catalogue de démonstration, par nom."""
    ops = {o.name: o.id for o in ctx.catalog.operators()}
    weapons = {w.name: w.id for w in ctx.catalog.all_weapons()}
    return {"op": ops, "w": weapons}


@pytest.fixture
def draft(ids: dict):
    def make(name: str = "Preset", operator: str = "Ash", weapon: str = "R4-C", **fields) -> PresetDraft:
        return PresetDraft(name, ids["op"][operator], ids["w"][weapon], **fields)
    return make
