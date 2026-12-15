"""Lot H : empreinte des fichiers catalogue (Q9) — scellé accepté, modifié refusé, non scellé signalé."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

from app.bootstrap import BUNDLED_CATALOG
from app.services.catalog_import_service import (CatalogError, content_digest, load_catalog_file, parse_catalog,
                                                  seal)
from app.ui.catalog_page import CatalogPage, describe_diff

from .test_catalog import operator, variant

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import seal_catalog  # noqa: E402

sys.path.pop(0)


def write(path: Path, payload: dict, **dump) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False, **dump), encoding="utf-8")
    return path


def test_bundled_catalog_is_sealed_and_intact():
    catalog = load_catalog_file(BUNDLED_CATALOG)
    assert catalog.sealed is True
    assert catalog.file_sha256 == hashlib.sha256(BUNDLED_CATALOG.read_bytes()).hexdigest()


def test_sealed_file_is_accepted_whatever_its_formatting(tmp_path):
    sealed = seal(variant(catalog_version="2027.1.1"))
    compact = load_catalog_file(write(tmp_path / "a.json", sealed))
    # Autre ordre des clés et autre indentation : même contenu, même empreinte de contenu.
    reordered = dict(reversed(list(sealed.items())))
    pretty = load_catalog_file(write(tmp_path / "b.json", reordered, indent=4, sort_keys=True))
    assert compact.sealed and pretty.sealed
    assert compact.file_sha256 != pretty.file_sha256          # fichiers différents octet par octet


@pytest.mark.parametrize("tamper", [
    lambda d: operator(d, "Ash").update(side="Défense"),
    lambda d: d.update(catalog_version="2099.1.1"),
    lambda d: operator(d, "Ash")["weapons"].pop(),
    lambda d: d.update(note_ajoutee="x"),                    # ajout d'une clé inconnue : contenu modifié aussi
    lambda d: d["integrity"].update(content="0" * 64),
])
def test_modified_after_sealing_is_rejected(tmp_path, tamper):
    data = seal(variant(catalog_version="2027.1.1"))
    tamper(data)
    with pytest.raises(CatalogError, match="Empreinte incorrecte"):
        load_catalog_file(write(tmp_path / "t.json", data))


@pytest.mark.parametrize("block", [
    "abc", {"algorithm": "md5", "content": "0" * 32}, {"algorithm": "sha256", "content": "A" * 64},
    {"algorithm": "sha1", "content": "0" * 64},              # seul l'algorithme est faux
    {"algorithm": "sha256"}, {"algorithm": "sha256", "content": 12},
])
def test_malformed_integrity_block_is_rejected(block):
    data = variant(integrity=block)
    with pytest.raises(CatalogError, match="integrity"):
        parse_catalog(data)


def test_unsealed_file_is_flagged_in_the_preview(ctx, tmp_path):
    path = write(tmp_path / "u.json", variant(catalog_version="2027.1.1"))
    diff = ctx.catalog_import.preview(load_catalog_file(path))
    assert diff.sealed is False and diff.file_sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    text = describe_diff(diff)
    assert "non scellé" in text and diff.file_sha256 in text


def test_sealed_file_is_shown_as_such_in_the_preview(ctx, tmp_path):
    path = write(tmp_path / "s.json", seal(variant(catalog_version="2027.1.1")))
    diff = ctx.catalog_import.preview(load_catalog_file(path))
    assert diff.sealed is True and "✓ Fichier scellé" in describe_diff(diff)


def test_page_refuses_a_modified_file_and_changes_nothing(qtbot, ctx, tmp_path):
    page = CatalogPage(ctx)
    qtbot.addWidget(page)
    data = seal(variant(catalog_version="2027.1.1"))
    operator(data, "Ash")["side"] = "Défense"
    path = write(tmp_path / "t.json", data)
    before = ctx.catalog_import.installed_version()
    warnings, asked = [], []
    page.choose_catalog_path = lambda: str(path)
    page.warn = lambda title, text: warnings.append(text)
    page.confirm_import = lambda diff: asked.append(diff) or True
    page.import_catalog()
    assert "Empreinte incorrecte" in warnings[0] and asked == []
    assert ctx.catalog_import.installed_version() == before


def test_seal_tool_seals_and_reseals(tmp_path):
    src = write(tmp_path / "in.json", variant(catalog_version="2027.1.1"))
    out = tmp_path / "out.json"
    digest = seal_catalog.write_sealed(src, out)
    assert digest == hashlib.sha256(out.read_bytes()).hexdigest()
    assert load_catalog_file(out).sealed
    # Un fichier scellé puis modifié à la main peut être rescellé volontairement.
    data = json.loads(out.read_text(encoding="utf-8"))
    data["description"] = "Relu et corrigé"
    write(out, data)
    with pytest.raises(CatalogError):
        load_catalog_file(out)
    assert seal_catalog.main([str(out)]) == 0 and load_catalog_file(out).sealed
    assert not list(tmp_path.glob("*.tmp"))


def test_seal_tool_refuses_an_invalid_catalog_without_writing(tmp_path, capsys):
    data = variant()
    data["operators"] = []
    src = write(tmp_path / "bad.json", data)
    before = src.read_bytes()
    assert seal_catalog.main([str(src)]) == 1
    assert "Échec" in capsys.readouterr().out and src.read_bytes() == before


def test_content_digest_ignores_only_the_integrity_block():
    data = variant()
    assert content_digest(data) == content_digest({**data, "integrity": {"x": 1}})
    assert content_digest(data) != content_digest({**data, "description": data.get("description", "") + "!"})
