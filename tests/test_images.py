"""Lot E : images locales (import vérifié, stockage par empreinte, vignettes, nettoyage, interface)."""
import sqlite3
import struct
import zlib
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage

from app.bootstrap import build_context
from app.domain.errors import NotFoundError, ValidationError
from app.infra.image_store import ImageStore, sniff_format
from app.infra.paths import images_dir_for
from app.ui.catalog_page import ENTITY_ROLE, CatalogPage
from app.ui.images import initials
from app.ui.main_window import MainWindow


def make_image(path: Path, fmt: str = "PNG", size=(64, 48), color="#3d7bff") -> Path:
    image = QImage(size[0], size[1], QImage.Format_RGB32)
    image.fill(QColor(color))
    assert image.save(str(path), fmt)
    return path


def png_with_text_chunk(path: Path, secret: bytes) -> Path:
    """PNG valide portant une métadonnée tEXt (comme un logiciel qui y écrit l'auteur ou un lieu)."""
    data = make_image(path.with_suffix(".base.png")).read_bytes()
    body = b"Comment\x00" + secret
    chunk = struct.pack(">I", len(body)) + b"tEXt" + body + struct.pack(">I", zlib.crc32(b"tEXt" + body))
    end_of_ihdr = 8 + 25
    path.write_bytes(data[:end_of_ihdr] + chunk + data[end_of_ihdr:])
    return path


def stored_files(root: Path) -> list[str]:
    return sorted(p.name for p in root.glob("*.png"))


@pytest.fixture
def store(qapp, tmp_path) -> ImageStore:
    return ImageStore(tmp_path / "images")


# --- Contrôle à l'import ---------------------------------------------------------------------

@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_supported_formats_are_reencoded_as_png(store, tmp_path, fmt):
    source = make_image(tmp_path / f"source.{fmt.lower()}", fmt)
    sha = store.ingest(source)
    stored = store.path_for(sha)
    assert stored.name == f"{sha}.png" and stored.read_bytes().startswith(b"\x89PNG")
    assert QImage(str(stored)).size().toTuple() == (64, 48)


def test_same_image_is_stored_once(store, tmp_path):
    a = store.ingest(make_image(tmp_path / "a.png"))
    b = store.ingest(make_image(tmp_path / "b.png"))
    assert a == b and stored_files(store.root) == [f"{a}.png"]


def test_format_comes_from_content_not_extension(store, tmp_path):
    disguised = tmp_path / "photo.jpg"
    disguised.write_bytes(make_image(tmp_path / "real.png").read_bytes())
    assert store.ingest(disguised)                                     # un vrai PNG nommé .jpg : accepté


@pytest.mark.parametrize("name, payload", [
    ("script.png", b"@echo off\r\ndel *.*\r\n"),
    ("vector.png", b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'),
    ("program.png", b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 64),
    ("anim.png", b"GIF89a\x01\x00\x01\x00\x00\x00\x00;"),
    ("empty.png", b""),
])
def test_non_images_are_refused_and_nothing_is_written(store, tmp_path, name, payload):
    path = tmp_path / name
    path.write_bytes(payload)
    with pytest.raises(ValidationError, match="PNG, JPEG ou WebP"):
        store.ingest(path)
    assert not store.root.exists()


def test_damaged_image_is_refused(store, tmp_path):
    data = make_image(tmp_path / "ok.png").read_bytes()
    broken = tmp_path / "broken.png"
    broken.write_bytes(data[:40])
    with pytest.raises(ValidationError, match="illisible"):
        store.ingest(broken)


def test_file_size_is_limited_before_reading_anything(store, tmp_path, monkeypatch):
    big = tmp_path / "big.png"
    big.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * (5 * 1024 * 1024))

    def no_read(*args, **kwargs):
        raise AssertionError("le fichier ne doit pas être lu")
    monkeypatch.setattr(Path, "open", no_read)
    with pytest.raises(ValidationError, match="5 Mo"):
        store.ingest(big)


def test_huge_dimensions_are_refused_before_decoding(store, tmp_path):
    with pytest.raises(ValidationError, match="trop grande"):
        store.ingest(make_image(tmp_path / "wide.png", size=(8193, 2)))


def test_large_images_are_reduced_to_2048(store, tmp_path):
    sha = store.ingest(make_image(tmp_path / "large.jpg", "JPEG", size=(3000, 1500)))
    assert QImage(str(store.path_for(sha))).size().toTuple() == (2048, 1024)


def test_metadata_is_not_kept(store, tmp_path):
    sha = store.ingest(png_with_text_chunk(tmp_path / "tagged.png", b"48.8566N 2.3522E"))
    assert b"48.8566N" not in store.path_for(sha).read_bytes()


def test_sniff_and_path_safety():
    assert sniff_format(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "webp"
    assert sniff_format(b"RIFF\x00\x00\x00\x00AVI LIST") is None
    for bad in ("../../evil", "A" * 64, "0" * 63):
        with pytest.raises(ValueError):
            ImageStore(Path("x")).path_for(bad)


# --- Vignettes (Q1, Q2) ----------------------------------------------------------------------

def test_thumbnails_are_created_once_then_read_from_disk(store, tmp_path):
    sha = store.ingest(make_image(tmp_path / "a.png", size=(400, 200)))
    first = store.thumbnail(sha, 96)
    assert QImage(str(first)).size().toTuple() == (96, 48)
    assert store.thumbnail(sha, 96) == first
    assert (store.stats.hits, store.stats.misses) == (1, 1)
    with pytest.raises(ValueError):
        store.thumbnail(sha, 97)                                       # tailles prévues uniquement


def test_missing_original_gives_no_thumbnail(store):
    assert store.thumbnail("a" * 64, 40) is None


# --- Associations et nettoyage ---------------------------------------------------------------

@pytest.fixture
def images(qapp, ctx):
    return ctx.images


def test_images_for_operators_weapons_and_presets(images, ctx, ids, draft, tmp_path):
    pid = ctx.presets.create(draft("A"))
    op_sha = images.set_image("operator", ids["op"]["Ash"], make_image(tmp_path / "op.png"))
    w_sha = images.set_image("weapon", ids["w"]["R4-C"], make_image(tmp_path / "w.png", color="#ff0000"))
    p_sha = images.set_image("preset", pid, make_image(tmp_path / "p.png", color="#00ff00"))
    assert len({op_sha, w_sha, p_sha}) == 3
    assert images.images_of("operator") == {ids["op"]["Ash"]: op_sha}
    assert images.image_of("weapon", ids["w"]["R4-C"]) == w_sha
    new_sha = images.set_image("preset", pid, make_image(tmp_path / "p2.png", color="#ffffff"))
    assert images.image_of("preset", pid) == new_sha                   # remplacée
    assert images.remove_image("preset", pid) and images.image_of("preset", pid) is None
    assert not images.remove_image("preset", pid)


def test_unknown_or_trashed_targets_are_refused_without_writing(images, ctx, draft, tmp_path):
    with pytest.raises(NotFoundError):
        images.set_image("operator", 99999, make_image(tmp_path / "a.png"))
    pid = ctx.presets.create(draft("A"))
    ctx.presets.delete(pid)
    with pytest.raises(NotFoundError):
        images.set_image("preset", pid, make_image(tmp_path / "b.png"))
    assert stored_files(images.store.root) == []
    with pytest.raises(ValueError):
        images.image_of("gadget", 1)


def test_image_follows_the_preset_through_trash_and_purge(images, ctx, draft, tmp_path):
    pid = ctx.presets.create(draft("A"))
    sha = images.set_image("preset", pid, make_image(tmp_path / "a.png"))
    ctx.presets.delete(pid)
    images.cleanup_orphans()
    assert images.store.has(sha)                                       # en corbeille : image gardée
    ctx.presets.restore_from_trash(pid)
    assert images.image_of("preset", pid) == sha
    ctx.presets.delete(pid)
    ctx.presets.purge(pid)
    assert images.image_of("preset", pid) is None                     # déclencheur SQL
    images.cleanup_orphans()
    assert not images.store.has(sha)


def test_cleanup_removes_only_unused_storage_files(images, ctx, ids, tmp_path):
    used = images.set_image("operator", ids["op"]["Ash"], make_image(tmp_path / "a.png"))
    unused = images.set_image("operator", ids["op"]["Mute"], make_image(tmp_path / "b.png", color="#ff0000"))
    images.remove_image("operator", ids["op"]["Mute"])
    images.thumbnail(used, 40)
    images.thumbnail(unused, 40)
    root = images.store.root
    foreign = [root / "mon-fond.png", root / "notes.txt", root / "thumbs" / "autre.png"]
    for path in foreign:
        path.write_bytes(b"perso")
    (root / f".{unused}.png.tmp").write_bytes(b"partiel")
    report = images.cleanup_orphans()
    assert sorted(p.name for p in report.removed) == sorted([f"{unused}.png", f"{unused}-40.png",
                                                             f".{unused}.png.tmp"])
    assert images.store.has(used) and (root / "thumbs" / f"{used}-40.png").exists()
    assert all(p.exists() for p in foreign)


def test_startup_cleans_orphans_and_schema_rejects_bad_hashes(qapp, tmp_path):
    ctx = build_context(tmp_path / "r6.db")
    orphan = images_dir_for(tmp_path / "r6.db") / ("b" * 64 + ".png")
    orphan.parent.mkdir(parents=True, exist_ok=True)
    orphan.write_bytes(b"x")
    build_context(tmp_path / "r6.db")
    assert not orphan.exists()
    with ctx.db.connection() as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO entity_images VALUES ('preset', 1, '../../x', '2026-01-01T00:00:00Z')")


# --- Interface -------------------------------------------------------------------------------

@pytest.fixture
def win(qtbot, ctx):
    window = MainWindow(ctx)
    qtbot.addWidget(window)
    window.library.warnings = []
    window.library.warn = lambda title, text: window.library.warnings.append((title, text))
    window.library.confirm = lambda title, text: True
    return window


def test_editor_image_buttons_and_preview(win, ctx, draft, tmp_path):
    page = win.library
    assert not page.image_btn.isEnabled() and not page.remove_image_btn.isEnabled()   # nouveau preset
    pid = ctx.presets.create(draft("A"))
    page.refresh_list()
    page.open_preset(pid)
    page.notes.setPlainText("saisie en cours")
    page.choose_image_path = lambda: str(make_image(tmp_path / "mine.webp", "WEBP"))
    page.choose_preset_image()
    assert ctx.images.image_of("preset", pid) and page.remove_image_btn.isEnabled()
    assert not page.image_preview.pixmap().isNull()
    assert page.notes.toPlainText() == "saisie en cours" and ctx.presets.get(pid).notes == ""   # rien d'autre
    page.remove_preset_image()
    assert ctx.images.image_of("preset", pid) is None and not page.remove_image_btn.isEnabled()


def test_refused_image_shows_the_reason(win, ctx, draft, tmp_path):
    page = win.library
    pid = ctx.presets.create(draft("A"))
    page.open_preset(pid)
    fake = tmp_path / "fake.png"
    fake.write_text("pas une image", encoding="utf-8")
    page.choose_image_path = lambda: str(fake)
    page.choose_preset_image()
    assert page.warnings and page.warnings[-1][0] == "Image refusée"
    assert ctx.images.image_of("preset", pid) is None


def test_list_icons_use_preset_then_operator_image(win, ctx, ids, draft, tmp_path):
    page = win.library
    a = ctx.presets.create(draft("A"))
    ctx.presets.create(draft("B", operator="Mute", weapon="MP5K"))
    ctx.presets.create(draft("C"))                                     # Ash, sans image propre
    page.refresh_list()
    seen = []
    page.pictures.pixmap = lambda sha, size: seen.append(sha) or None
    ash_sha = ctx.images.set_image("operator", ids["op"]["Ash"], make_image(tmp_path / "ash.png"))
    preset_sha = ctx.images.set_image("preset", a, make_image(tmp_path / "a.png", color="#ff0000"))
    page.refresh_list()
    assert sorted(seen, key=str) == sorted([preset_sha, None, ash_sha], key=str)   # Mute : monogramme
    assert not page.preset_list.item(0).icon().isNull()


def test_catalog_context_actions_set_and_remove_images(win, ctx, ids, tmp_path):
    catalog: CatalogPage = win.catalog
    catalog.choose_image_path = lambda: str(make_image(tmp_path / "op.jpg", "JPEG"))
    refreshed = []
    win.library.refresh_list = lambda *_: refreshed.append(True)
    item = next(catalog.tree.topLevelItem(0).child(i) for i in range(catalog.tree.topLevelItem(0).childCount())
                if catalog.tree.topLevelItem(0).child(i).text(0) == "Ash")
    assert item.data(0, ENTITY_ROLE) == ("operator", ids["op"]["Ash"])
    assert catalog.choose_entity_image(item)
    assert ctx.images.image_of("operator", ids["op"]["Ash"]) and refreshed
    item = next(catalog.tree.topLevelItem(0).child(i) for i in range(catalog.tree.topLevelItem(0).childCount())
                if catalog.tree.topLevelItem(0).child(i).text(0) == "Ash")
    weapon = item.child(0)
    assert weapon.data(0, ENTITY_ROLE)[0] == "weapon" and weapon.icon(0).isNull()   # arme : pas de monogramme
    assert catalog.remove_entity_image(item)
    assert ctx.images.image_of("operator", ids["op"]["Ash"]) is None


def test_initials():
    assert initials("Ash") == "AS" and initials("Ash — entrée rapide") == "AE"
    assert initials("R4-C") == "RC" and initials("") == "?"


def test_image_monogram_draws_without_files(win):
    pixmap = win.library.image_preview.pixmap()
    assert not pixmap.isNull() and pixmap.width() == 96
    assert pixmap.toImage().pixelColor(48, 2) != QColor(Qt.transparent)
