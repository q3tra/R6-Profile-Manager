"""V0.6 : remplissage automatique des images manquantes (sources, contrôles, cache, import, fenêtre)."""
from __future__ import annotations

import http.server
import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from app.bootstrap import build_context
from app.domain.errors import ValidationError
from app.infra import web_fetch
from app.infra.web_fetch import Fetched, FetchError, check_url, fetch
from app.services.image_autofill_service import (CACHE_TTL_MISSING, ImageAutofillService, Target,
                                                 prepare_image)
from app.services.image_sources import LocalFolderSource, R6OperatorsSource, match_key, operator_slug

ROOT = Path(__file__).resolve().parents[1]


def svg(color: str = "#3979ed", extra: str = "") -> bytes:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">'
            f'<circle cx="32" cy="32" r="28" fill="{color}"/>{extra}</svg>').encode()


def png(size: int = 64, color: str = "#22aa55", alpha: bool = False) -> bytes:
    image = QImage(size, size, QImage.Format_ARGB32 if alpha else QImage.Format_RGB32)
    image.fill(QColor(0, 0, 0, 0) if alpha else QColor(color))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


class FakeFetcher:
    """Réponses par fragment d'adresse : (type, octets), exception, ou absent → 404."""

    def __init__(self, routes: dict | None = None, delay: float = 0.0) -> None:
        self.routes = routes or {}
        self.calls: list[str] = []
        self.delay = delay

    def __call__(self, url: str, max_bytes: int) -> Fetched:
        self.calls.append(url)
        if self.delay:
            time.sleep(self.delay)
        for fragment, answer in self.routes.items():
            if fragment in url:
                if isinstance(answer, Exception):
                    raise answer
                return Fetched(url, answer[0], answer[1])
        raise FetchError("Réponse HTTP 404", not_found=True)


@pytest.fixture
def ctx(qapp, tmp_path):
    return build_context(tmp_path / "r6.db")


def service(ctx, fetcher, tmp_path, clock=None) -> ImageAutofillService:
    kwargs = {"clock": clock} if clock else {}
    return ImageAutofillService(ctx.catalog, ctx.images, tmp_path / "cache", fetcher=fetcher,
                                attachments=ctx.attachments, **kwargs)


def op_target(ctx, name: str) -> Target:
    op = next(o for o in ctx.catalog.operators() if o.name == name)
    return Target("operator", op.id, op.name)


FORK = "@zerobertoo/r6operators@2.0.0/dist/icons/"
ORIGIN = "/npm/r6operators@2.12.0/dist/icons/"


# --- Correspondance des noms -------------------------------------------------------------------

@pytest.mark.parametrize("name, slug", [
    ("Nøkk", "nokk"), ("Solid Snake", "solid_snake"), ("Skopós", "skopos"), ("Capitão", "capitao"),
    ("Jäger", "jager"), ("Tubarão", "tubarao"), ("Ash", "ash"),
])
def test_operator_slug(name, slug):
    assert operator_slug(name) == slug


def test_every_catalog_operator_has_a_slug(ctx):
    for op in ctx.catalog.operators():
        assert re.fullmatch(r"[a-z0-9_]+", operator_slug(op.name)), op.name


def test_match_key():
    assert match_key("L85A2") == match_key("l85a2") == match_key("L-85 A2") == "l85a2"
    assert match_key("Jäger") == "jager" and match_key("Nøkk") == "nokk"


def test_r6operators_candidates_are_pinned_https_urls():
    found = R6OperatorsSource().candidates("operator", "Jäger")
    assert [c.location for c in found] == [
        "https://cdn.jsdelivr.net/npm/@zerobertoo/r6operators@2.0.0/dist/icons/jager.svg",
        "https://cdn.jsdelivr.net/npm/r6operators@2.12.0/dist/icons/jager.svg"]
    assert all(c.remote and c.license == "MIT" for c in found)
    assert R6OperatorsSource().candidates("weapon", "L85A2") == []


# --- Contrôle des fichiers reçus ---------------------------------------------------------------

def test_prepare_accepts_png_and_svg(qapp):
    assert prepare_image(png(), "image/png").width() == 64
    image = prepare_image(svg(), "image/svg+xml")
    assert (image.width(), image.height()) == (512, 512)


def test_empty_illustrator_foreign_object_is_tolerated(qapp):
    """Les icônes de r6operators 2.12.0 contiennent une balise vide laissée par Adobe Illustrator."""
    marker = ('<switch><foreignObject width="1" height="1" x="0" y="0" '
              'requiredExtensions="http://ns.adobe.com/AdobeIllustrator/10.0/"/><g>'
              '<circle cx="32" cy="32" r="28" fill="#3979ed"/></g></switch>')
    plain = prepare_image(svg(), "image/svg+xml")
    tolerated = prepare_image(svg(color="#3979ed", extra=marker), "image/svg+xml")
    assert tolerated.size() == plain.size()
    with pytest.raises(ValidationError):
        prepare_image(svg(extra='<foreignObject width="9" height="9"><div>texte</div></foreignObject>'))


def test_rejected_file_is_cached(ctx, tmp_path):
    fetcher = FakeFetcher({"/ash.svg": ("image/svg+xml", svg(extra="<script>x</script>"))})
    first = service(ctx, fetcher, tmp_path).search([op_target(ctx, "Ash")], [R6OperatorsSource()])
    again = service(ctx, fetcher, tmp_path).search([op_target(ctx, "Ash")], [R6OperatorsSource()])
    assert len(fetcher.calls) == 2                        # un seul téléchargement par adresse
    assert "non autorisé" in first.errors[0][1] and "non autorisé" in again.errors[0][1]


@pytest.mark.parametrize("data, content_type, message", [
    (b"<!DOCTYPE html><html><body>Not found</body></html>", "text/html", "Page web"),
    (b"<html><body>captcha</body></html>", "application/octet-stream", "Page web"),
    (png()[:40] + b"\x00" * 200, "image/png", "illisible"),
    (b"GIF89a" + b"\x00" * 50, "image/gif", "PNG, JPEG ou WebP"),
    (png(size=8), "image/png", "trop petite"),
    (png(alpha=True), "image/png", "transparente"),
    (svg(extra="<script>alert(1)</script>"), "image/svg+xml", "non autorisé"),
    (svg(extra='<image href="file:///C:/Windows/win.ini"/>'), "image/svg+xml", "non autorisé"),
    (svg(extra='<use href="https://example.com/x.svg#a"/>'), "image/svg+xml", "externe"),
    (svg(extra='<rect fill="url(http://example.com/p)"/>'), "image/svg+xml", "externe"),
    (b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "aaaa">]>' + svg(), "image/svg+xml", "non autorisé"),
    (svg(extra="<!--" + "x" * 600_000 + "-->"), "image/svg+xml", "trop lourde"),
    (b"<svg xmlns='http://www.w3.org/2000/svg'><circle", "image/svg+xml", "illisible"),
])
def test_prepare_rejects(qapp, data, content_type, message):
    with pytest.raises(ValidationError) as caught:
        prepare_image(data, content_type)
    assert message in str(caught.value)


# --- Éléments manquants ------------------------------------------------------------------------

def test_missing_targets_skip_elements_with_an_image(ctx, tmp_path):
    svc = service(ctx, FakeFetcher(), tmp_path)
    total_ops, total_weapons = len(ctx.catalog.operators()), len(ctx.catalog.all_weapons())
    total_attachments = len(ctx.attachments.all_attachments())
    assert len(svc.missing_targets()) == total_ops + total_weapons + total_attachments
    ash = op_target(ctx, "Ash")
    (tmp_path / "a.png").write_bytes(png())
    ctx.images.set_image("operator", ash.entity_id, tmp_path / "a.png")
    targets = svc.missing_targets(["operator"])
    assert len(targets) == total_ops - 1 and ash not in targets
    assert {t.kind for t in svc.missing_targets(["weapon"])} == {"weapon"}
    with pytest.raises(ValueError):
        svc.missing_targets(["preset"])


# --- Recherche ---------------------------------------------------------------------------------

def test_search_merges_identical_images_and_keeps_distinct_ones(ctx, tmp_path):
    fetcher = FakeFetcher({FORK + "ash.svg": ("image/svg+xml", svg()), ORIGIN + "ash.svg": ("image/svg+xml", svg()),
                           FORK + "thermite.svg": ("image/svg+xml", svg("#ff0000")),
                           ORIGIN + "thermite.svg": ("image/svg+xml", svg("#00ff00"))})
    report = service(ctx, fetcher, tmp_path).search(
        [op_target(ctx, "Ash"), op_target(ctx, "Thermite")], [R6OperatorsSource()])
    options = {f.target.name: f.options for f in report.found}
    assert len(options["Ash"]) == 1                   # même icône chez les deux sources : un seul choix
    assert len(options["Thermite"]) == 2              # deux icônes différentes : l'utilisateur choisit
    assert options["Thermite"][0].png_path.read_bytes()[:4] == b"\x89PNG"
    assert report.downloaded == 4 and report.missing == 2


def test_search_reports_not_found_errors_and_progress(ctx, tmp_path):
    fetcher = FakeFetcher({FORK + "ash.svg": ("image/svg+xml", svg()),
                           "thermite": ("text/html", b"<!doctype html><title>Erreur</title>"),
                           "sledge": FetchError("Connexion impossible : délai dépassé")})
    progress = []
    targets = [op_target(ctx, n) for n in ("Ash", "Thermite", "Sledge", "Thatcher")]
    report = service(ctx, fetcher, tmp_path).search(targets, [R6OperatorsSource()],
                                                    progress=lambda d, t: progress.append((d, t)))
    assert [f.target.name for f in report.found] == ["Ash"]
    assert [t.name for t in report.not_found] == ["Thatcher"]
    errors = dict((t.name, m) for t, m in report.errors)
    assert "Page web" in errors["Thermite"] and "délai dépassé" in errors["Sledge"]
    assert progress == [(1, 4), (2, 4), (3, 4), (4, 4)]


def test_search_can_be_cancelled(ctx, tmp_path):
    calls = []
    targets = [op_target(ctx, n) for n in ("Ash", "Thermite", "Sledge")]
    report = service(ctx, FakeFetcher(), tmp_path).search(
        targets, [R6OperatorsSource()], progress=lambda d, t: calls.append(d), cancelled=lambda: len(calls) >= 1)
    assert report.cancelled and calls == [1]


def test_cache_avoids_repeated_downloads(ctx, tmp_path):
    fetcher = FakeFetcher({FORK + "ash.svg": ("image/svg+xml", svg())})
    targets = [op_target(ctx, "Ash"), op_target(ctx, "Thatcher")]
    service(ctx, fetcher, tmp_path).search(targets, [R6OperatorsSource()])
    assert len(fetcher.calls) == 4
    again = service(ctx, fetcher, tmp_path).search(targets, [R6OperatorsSource()])   # nouvelle instance
    assert len(fetcher.calls) == 4                     # rien de retéléchargé, absences comprises
    assert again.from_cache == 4 and again.downloaded == 0
    assert [f.target.name for f in again.found] == ["Ash"] and [t.name for t in again.not_found] == ["Thatcher"]


def test_cache_expires_and_survives_corruption(ctx, tmp_path):
    fetcher = FakeFetcher()
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    targets = [op_target(ctx, "Thatcher")]
    service(ctx, fetcher, tmp_path, clock=lambda: now).search(targets, [R6OperatorsSource()])
    later = now + CACHE_TTL_MISSING + timedelta(minutes=1)
    service(ctx, fetcher, tmp_path, clock=lambda: later).search(targets, [R6OperatorsSource()])
    assert len(fetcher.calls) == 4                     # absence périmée : nouvelle tentative
    (tmp_path / "cache" / "index.json").write_text("{pas du json", encoding="utf-8")
    service(ctx, fetcher, tmp_path).search(targets, [R6OperatorsSource()])
    assert len(fetcher.calls) == 6
    json.loads((tmp_path / "cache" / "index.json").read_text(encoding="utf-8"))   # réécrit proprement


# --- Import ------------------------------------------------------------------------------------

def test_apply_uses_existing_import_and_never_overwrites(ctx, tmp_path):
    fetcher = FakeFetcher({"/ash.svg": ("image/svg+xml", svg()), "/thermite.svg": ("image/svg+xml", svg("#ff0000"))})
    svc = service(ctx, fetcher, tmp_path)
    ash, thermite = op_target(ctx, "Ash"), op_target(ctx, "Thermite")
    report = svc.search([ash, thermite], [R6OperatorsSource()])
    (tmp_path / "mine.png").write_bytes(png())
    mine = ctx.images.set_image("operator", thermite.entity_id, tmp_path / "mine.png")   # ajoutée entre-temps
    result = svc.apply([(f.target, f.options[0]) for f in report.found])
    assert result.imported == [ash] and result.skipped == [thermite] and result.errors == []
    assert ctx.images.image_of("operator", thermite.entity_id) == mine
    sha = ctx.images.image_of("operator", ash.entity_id)
    assert ctx.images.store.has(sha) and ctx.images.thumbnail(sha, 96) is not None


def test_same_image_for_two_elements_is_stored_once(ctx, tmp_path):
    fetcher = FakeFetcher({"/ash.svg": ("image/svg+xml", svg()), "/thermite.svg": ("image/svg+xml", svg())})
    svc = service(ctx, fetcher, tmp_path)
    report = svc.search([op_target(ctx, "Ash"), op_target(ctx, "Thermite")], [R6OperatorsSource()])
    svc.apply([(f.target, f.options[0]) for f in report.found])
    stored = [p for p in ctx.images.store.root.glob("*.png")]
    assert len(stored) == 1


def test_manual_replacement_still_possible(ctx, tmp_path):
    svc = service(ctx, FakeFetcher({"/ash.svg": ("image/svg+xml", svg())}), tmp_path)
    ash = op_target(ctx, "Ash")
    found = svc.search([ash], [R6OperatorsSource()]).found[0]
    svc.apply([(ash, found.options[0])])
    (tmp_path / "other.png").write_bytes(png(color="#aa0000"))
    new = ctx.images.set_image("operator", ash.entity_id, tmp_path / "other.png")
    assert ctx.images.image_of("operator", ash.entity_id) == new != found.options[0].sha


# --- Dossier local -----------------------------------------------------------------------------

def test_local_folder_matches_weapons_and_operators_without_network(ctx, tmp_path):
    folder = tmp_path / "mes images"
    (folder / "armes").mkdir(parents=True)
    (folder / "armes" / "l85a2.PNG").write_bytes(png(color="#123456"))
    (folder / "Jäger.png").write_bytes(png(color="#654321"))
    (folder / "notes.txt").write_text("L85A2", encoding="utf-8")
    (folder / "556xi.png").write_bytes(b"<html>pas une image</html>")
    weapon = next(w for w in ctx.catalog.all_weapons() if w.name == "L85A2")
    broken = next(w for w in ctx.catalog.all_weapons() if w.name == "556xi")
    targets = [Target("weapon", weapon.id, weapon.name), Target("weapon", broken.id, broken.name),
               op_target(ctx, "Jäger"), op_target(ctx, "Ash")]

    def no_network(url, max_bytes):
        raise AssertionError("le dossier local ne doit pas utiliser le réseau")
    report = service(ctx, no_network, tmp_path).search(targets, [LocalFolderSource(folder)])
    assert sorted(f.target.name for f in report.found) == ["Jäger", "L85A2"]
    assert [t.name for t in report.not_found] == ["Ash"]
    assert [t.name for t, _ in report.errors] == ["556xi"]


def test_oversized_local_file_is_never_read(ctx, tmp_path, monkeypatch):
    folder = tmp_path / "images"
    folder.mkdir()
    big = folder / "L85A2.png"
    big.write_bytes(png() + b"\0" * (6 * 1024 * 1024))
    read = []
    original = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda self: read.append(self) or original(self))
    weapon = next(w for w in ctx.catalog.all_weapons() if w.name == "L85A2")
    report = service(ctx, FakeFetcher(), tmp_path).search([Target("weapon", weapon.id, weapon.name)],
                                                          [LocalFolderSource(folder)])
    assert "trop lourde" in report.errors[0][1]
    assert big not in read                              # refusé sur sa taille, sans être chargé en mémoire


# --- Accès réseau (serveur local) --------------------------------------------------------------

class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):  # noqa: ANN002
        pass

    def do_GET(self):  # noqa: N802
        if self.path == "/ok.png":
            body = png()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/declared-big":
            self.send_response(200)
            self.send_header("Content-Length", str(10 * 1024 * 1024))
            self.end_headers()
        elif self.path == "/stream-big":
            self.send_response(200)
            self.end_headers()
            for _ in range(40):
                self.wfile.write(b"x" * 65536)
        elif self.path == "/away":
            self.send_response(302)
            self.send_header("Location", "http://example.invalid/x.png")
            self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()


@pytest.fixture
def server():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


LOCAL = frozenset({"127.0.0.1"})


def test_fetch_downloads_within_limits(server):
    got = fetch(f"{server}/ok.png", max_bytes=1 << 20, allowed_hosts=LOCAL, require_https=False)
    assert got.content_type == "image/png" and got.data[:4] == b"\x89PNG"


@pytest.mark.parametrize("path, message, not_found", [
    ("/declared-big", "trop lourd", False),
    ("/stream-big", "trop lourd", False),
    ("/missing", "404", True),
    ("/away", "Hôte non autorisé", False),
])
def test_fetch_refuses(server, path, message, not_found):
    with pytest.raises(FetchError) as caught:
        fetch(f"{server}{path}", max_bytes=512 * 1024, allowed_hosts=LOCAL, require_https=False)
    assert message in str(caught.value) and caught.value.not_found is not_found


@pytest.mark.parametrize("url, message", [
    ("http://cdn.jsdelivr.net/npm/x.svg", "HTTPS obligatoire"),
    ("https://example.com/x.svg", "Hôte non autorisé"),
    ("https://user:pw@cdn.jsdelivr.net/x.svg", "identifiants"),
    ("file:///C:/Windows/win.ini", "HTTPS obligatoire"),
])
def test_check_url(url, message):
    with pytest.raises(FetchError) as caught:
        check_url(url, web_fetch.ALLOWED_HOSTS)
    assert message in str(caught.value)


def test_network_is_not_loaded_until_a_search(tmp_path):
    """Démarrage, fenêtre principale et fenêtre de recherche ouverte : aucun module réseau chargé."""
    code = (
        "import sys\n"
        "from PySide6.QtWidgets import QApplication\n"
        "app = QApplication([])\n"
        "from app.bootstrap import build_context\n"
        "from app.ui.main_window import MainWindow\n"
        f"ctx = build_context(r'{tmp_path / 'r6.db'}')\n"
        "win = MainWindow(ctx)\n"
        "dlg = win.catalog.open_autofill()\n"
        "bad = [m for m in ('urllib.request', 'http.client', 'ssl', 'app.infra.web_fetch') if m in sys.modules]\n"
        "print('CHARGÉS:' + ','.join(bad))\n")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "R6PM_DATA_DIR": str(tmp_path)}
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True,
                         encoding="utf-8", timeout=120)
    assert "CHARGÉS:\n" in out.stdout, out.stdout + out.stderr


# --- Fenêtre -----------------------------------------------------------------------------------

@pytest.fixture
def window(qtbot, ctx):
    from app.ui.main_window import MainWindow
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    return win


def open_dialog(window, fetcher, kinds=("operator",)):
    window.ctx.autofill._fetcher = fetcher
    dialog = window.catalog.open_autofill()
    dialog.weapons_box.setChecked("weapon" in kinds)
    dialog.operators_box.setChecked("operator" in kinds)
    dialog.attachments_box.setChecked("attachment" in kinds)
    return dialog


def run_search(qtbot, dialog):
    with qtbot.waitSignal(dialog.search_finished, timeout=60_000) as blocker:
        assert dialog.start_search()
    return blocker.args[0]


def test_dialog_counts_previews_and_imports(qtbot, window):
    ctx = window.ctx
    fetcher = FakeFetcher({FORK + "thermite.svg": ("image/svg+xml", svg("#ff0000")),
                           ORIGIN + "thermite.svg": ("image/svg+xml", svg("#00ff00")),
                           "/ash.svg": ("image/svg+xml", svg()),
                           "sledge": ("text/html", b"<!doctype html>")})
    dialog = open_dialog(window, fetcher)
    total = len(ctx.catalog.operators())
    run_search(qtbot, dialog)
    assert dialog.missing_label.text() == f"Manquantes : {total}"
    assert dialog.found_label.text() == "Trouvées : 2"
    assert dialog.tabs.tabText(1) == f"Introuvables ({total - 3})"
    assert dialog.tabs.tabText(2) == "Erreurs (1)" and "Page web" in dialog.errors_list.item(0).text()
    rows = {r.found.target.name: r for r in dialog.rows}
    dialog.show()                                             # lignes à leur vraie hauteur, la zone défile
    qtbot.waitUntil(lambda: dialog.rows[0].height() >= dialog.rows[0].minimumSizeHint().height() > 0)
    assert len(rows["Thermite"].buttons) == 2 and len(rows["Ash"].buttons) == 1
    rows["Thermite"].buttons[1].click()                       # l'utilisateur choisit la 2e image
    chosen = rows["Thermite"].found.options[1].sha
    with qtbot.waitSignal(dialog.images_changed):
        assert dialog.import_selected() == 2
    thermite = op_target(ctx, "Thermite")
    assert ctx.images.image_of("operator", thermite.entity_id) == chosen
    assert dialog.imported_label.text() == "Importées : 2"
    assert dialog.missing_label.text() == f"Manquantes : {total - 2}"
    assert dialog.rows == [] and not dialog.import_btn.isEnabled()
    assert window.catalog._operator_images[thermite.entity_id] == chosen       # catalogue rafraîchi


def test_dialog_scrolls_through_many_results(qtbot, window):
    dialog = open_dialog(window, FakeFetcher({"/dist/icons/": ("image/svg+xml", svg())}))
    run_search(qtbot, dialog)
    assert len(dialog.rows) == len(window.ctx.catalog.operators())
    host = dialog.found_host
    qapp = QApplication.instance()
    qapp.processEvents()                        # un seul tour : sans contrainte de taille, lignes écrasées ici
    assert host.height() >= host.minimumSizeHint().height()
    assert all(r.height() >= r.minimumSizeHint().height() for r in dialog.rows)


def test_dialog_unchecked_rows_are_not_imported(qtbot, window):
    dialog = open_dialog(window, FakeFetcher({"/ash.svg": ("image/svg+xml", svg())}))
    run_search(qtbot, dialog)
    dialog.rows[0].check.setChecked(False)
    assert not dialog.import_btn.isEnabled() and dialog.import_selected() == 0
    assert window.ctx.images.images_of("operator") == {}


def test_dialog_stays_responsive_and_can_stop(qtbot, window):
    dialog = open_dialog(window, FakeFetcher(delay=0.02))
    assert dialog.start_search()
    assert dialog.searching() and dialog.stop_btn.isEnabled() and not dialog.search_btn.isEnabled()
    with qtbot.waitSignal(dialog.search_finished, timeout=60_000) as blocker:
        dialog.stop_search()
    assert blocker.args[0].cancelled
    assert not dialog.searching() and dialog.search_btn.isEnabled()


def test_dialog_needs_a_source_and_a_kind(qtbot, window, tmp_path):
    dialog = open_dialog(window, FakeFetcher())
    dialog.remote_box.setChecked(False)
    assert dialog.search_btn.isEnabled()                      # reste la source des armes
    dialog.weapons_remote_box.setChecked(False)
    assert dialog.search_btn.isEnabled()                      # reste la source des accessoires
    dialog.attachments_remote_box.setChecked(False)
    assert not dialog.search_btn.isEnabled() and not dialog.start_search()
    dialog.choose_folder = lambda: tmp_path
    dialog.pick_folder()
    assert dialog.folder_box.isChecked() and dialog.search_btn.isEnabled()
    dialog.operators_box.setChecked(False)
    dialog.weapons_box.setChecked(False)
    assert not dialog.search_btn.isEnabled()


def test_dialog_folder_fills_weapons(qtbot, window, tmp_path):
    folder = tmp_path / "armes"
    folder.mkdir()
    (folder / "L85A2.png").write_bytes(png())
    dialog = open_dialog(window, FakeFetcher(), kinds=("weapon",))
    dialog.remote_box.setChecked(False)
    dialog.weapons_remote_box.setChecked(False)
    dialog.choose_folder = lambda: folder
    dialog.pick_folder()
    run_search(qtbot, dialog)
    assert [r.found.target.name for r in dialog.rows] == ["L85A2"]
    dialog.import_selected()
    weapon = next(w for w in window.ctx.catalog.all_weapons() if w.name == "L85A2")
    assert window.ctx.images.image_of("weapon", weapon.id) is not None


def test_closing_during_search_stops_the_thread(qtbot, window):
    dialog = open_dialog(window, FakeFetcher(delay=0.02))
    dialog.start_search()
    thread = dialog._thread
    dialog.reject()
    assert not thread.isRunning()


# --- r6-loadout-db (visuels d'armes) ---------------------------------------------------------------

from app.services.image_sources import MAPPINGS_DIR, R6LoadoutDbSource  # noqa: E402

LDB_INDEX = json.dumps([
    {"id": "l85a2", "name": "L85A2", "type": "Assault Rifle", "category": "primary",
     "image": "assets/weapons/primary/L85A2.png"},
    {"id": "416_c_carbine", "name": "416-C Carbine", "type": "Assault Rifle", "category": "primary",
     "image": "assets/weapons/primary/416-C_Carbine.png"},
    {"id": "9x19svn", "name": "9X19SVN", "type": "Submachine Gun", "category": "primary",
     "image": "assets/weapons/primary/9X19SVN.png"},
    {"id": "piege", "name": "Piège", "category": "primary", "image": "../../etc/passwd"},
]).encode()


def ldb_fetcher(**extra):
    return FakeFetcher({"/data/weapons.json": ("application/json", LDB_INDEX), **extra})


def weapon_target(ctx, name):
    weapon = next(w for w in ctx.catalog.all_weapons() if w.name == name)
    return Target("weapon", weapon.id, name)


def loaded_source(fetcher=None):
    source = R6LoadoutDbSource()
    source.load(lambda url, limit: (fetcher or ldb_fetcher())(url, limit).data)
    return source


def test_ldb_mapping_covers_the_catalog_by_identifier():
    mapping = json.loads((MAPPINGS_DIR / "r6_loadout_db.json").read_text(encoding="utf-8"))
    catalog = json.loads((ROOT / "app/resources/r6_catalog.json").read_text(encoding="utf-8"))
    names = {w["name"] for w in catalog["weapons"]}
    assert set(mapping["weapons"]) | set(mapping["missing"]) == names          # chaque arme a un sort
    assert not set(mapping["weapons"]) & set(mapping["missing"])
    assert set(mapping["missing"]) == {"MBZ-19", "XK23"}
    assert len(mapping["weapons"]) == 115
    ids = [v["id"] for v in mapping["weapons"].values()]
    assert len(ids) == len(set(ids))                                           # un identifiant, une arme
    assert mapping["weapons"]["9x19VSN"]["id"] == "9x19svn"                    # alias justifié
    assert mapping["weapons"]["LE ROC SHIELD"]["id"] == "extendable_shield"
    assert all(v["match"] for v in mapping["weapons"].values())
    assert len(mapping["commit"]) == 40 and mapping["checked_at"] == "2026-12-15"
    assert "Ubisoft" in mapping["images_license"]


def test_ldb_candidate_uses_the_pinned_commit_and_the_json_image_path():
    source = loaded_source()
    [candidate] = source.candidates("weapon", "L85A2")
    commit = source.mapping["commit"]
    assert candidate.location == (f"https://cdn.jsdelivr.net/gh/Bmat9000/r6-loadout-db@{commit}"
                                  "/assets/weapons/primary/L85A2.png")
    assert candidate.remote and "l85a2" in candidate.label and "Ubisoft" in candidate.license
    assert source.candidates("operator", "L85A2") == []
    assert source.candidates("weapon", "9x19VSN")[0].location.endswith("/9X19SVN.png")


def test_ldb_ignores_unsafe_image_paths_and_explains_what_is_missing():
    source = loaded_source()
    assert "piege" not in source.index
    assert source.candidates("weapon", "F2") == []                       # pas dans l'index reçu
    assert "absent de data/weapons.json" in source.why_missing("weapon", "F2")
    assert source.why_missing("weapon", "MBZ-19") == "absente de r6-loadout-db"
    assert source.why_missing("weapon", "Arme inventée").startswith("arme absente de la table")
    assert source.why_missing("weapon", "L85A2") is None
    assert source.why_missing("operator", "Ash") is None


def test_ldb_rejects_a_mapping_with_a_bad_commit(tmp_path):
    bad = json.loads((MAPPINGS_DIR / "r6_loadout_db.json").read_text(encoding="utf-8"))
    bad["commit"] = "main"
    (tmp_path / "m.json").write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError):
        R6LoadoutDbSource(tmp_path / "m.json")


def test_ldb_search_finds_weapons_and_reports_reasons(ctx, tmp_path):
    fetcher = ldb_fetcher(**{"/L85A2.png": ("image/png", png()), "/416-C_Carbine.png": ("image/png", png(48, "#00f"))})
    svc = service(ctx, fetcher, tmp_path)
    targets = [weapon_target(ctx, n) for n in ("L85A2", "416-C Carbine", "MBZ-19", "F2")]
    report = svc.search(targets, [R6LoadoutDbSource()])
    assert [f.target.name for f in report.found] == ["L85A2", "416-C Carbine"]
    assert {t.name for t in report.not_found} == {"MBZ-19", "F2"}
    assert report.missing_reasons[targets[2]] == "absente de r6-loadout-db"
    assert "absent de data/weapons.json" in report.missing_reasons[targets[3]]
    assert not report.errors and not report.source_errors
    again = svc.search(targets, [R6LoadoutDbSource()])                   # index et images repris du cache
    assert again.downloaded == 0 and len(again.found) == 2
    assert sum("/data/weapons.json" in c for c in fetcher.calls) == 1


def test_ldb_broken_index_is_reported_and_other_sources_still_work(ctx, tmp_path):
    folder = tmp_path / "armes"
    folder.mkdir()
    (folder / "L85A2.png").write_bytes(png())
    svc = service(ctx, FakeFetcher({"/data/weapons.json": ("text/html", b"<!doctype html><p>oups")}), tmp_path)
    report = svc.search([weapon_target(ctx, "L85A2")], [R6LoadoutDbSource(), LocalFolderSource(folder)])
    assert len(report.source_errors) == 1 and "illisible" in report.source_errors[0]
    assert [f.target.name for f in report.found] == ["L85A2"]


def test_sources_without_wanted_kind_are_not_contacted(ctx, tmp_path):
    fetcher = FakeFetcher()
    svc = service(ctx, fetcher, tmp_path)
    svc.search([op_target(ctx, "Ash")], [R6LoadoutDbSource()])
    assert fetcher.calls == []                                           # rien à chercher : index non lu


def test_ldb_import_never_overwrites_an_existing_weapon_image(ctx, tmp_path):
    target = weapon_target(ctx, "L85A2")
    mine = tmp_path / "mine.png"
    mine.write_bytes(png(64, "#123456"))
    ctx.images.set_image("weapon", target.entity_id, mine)
    before = ctx.images.image_of("weapon", target.entity_id)
    svc = service(ctx, ldb_fetcher(**{"/L85A2.png": ("image/png", png())}), tmp_path)
    assert svc.missing_targets(["weapon"]).count(target) == 0
    report = svc.search([target], [R6LoadoutDbSource()])
    assert svc.apply([(target, report.found[0].options[0])]).skipped == [target]
    assert ctx.images.image_of("weapon", target.entity_id) == before


def test_dialog_lists_missing_weapons_with_their_reason(qtbot, window):
    dialog = open_dialog(window, ldb_fetcher(**{"/L85A2.png": ("image/png", png())}), kinds=("weapon",))
    dialog.remote_box.setChecked(False)
    run_search(qtbot, dialog)
    assert [r.found.target.name for r in dialog.rows] == ["L85A2"]
    texts = [dialog.not_found_list.item(i).text() for i in range(dialog.not_found_list.count())]
    assert "MBZ-19 (arme) : absente de r6-loadout-db" in texts
    assert any(t.startswith("F2 (arme) : identifiant") for t in texts)

def test_weapon_artwork_gets_a_contrasting_backdrop(qapp):
    from PySide6.QtGui import QPixmap
    from app.ui.images import DARK_BACKDROP, LIGHT_BACKDROP, is_dark_artwork, on_backdrop

    def silhouette(color):
        image = QImage(290, 100, QImage.Format_ARGB32)
        image.fill(QColor(0, 0, 0, 0))
        for x in range(60, 230):
            for y in range(30, 70):
                image.setPixelColor(x, y, QColor(color))
        return QPixmap.fromImage(image)

    black, white = silhouette("#050505"), silhouette("#ffffff")      # arme (noire) et bouclier (blanc)
    assert is_dark_artwork(black) and not is_dark_artwork(white)
    for pixmap, backdrop in ((black, LIGHT_BACKDROP), (white, DARK_BACKDROP)):
        tile = on_backdrop(pixmap, 112, 56).toImage()
        assert (tile.width(), tile.height()) == (112, 56)
        assert tile.pixelColor(56, 3) == backdrop                       # bord : le fond
        assert tile.pixelColor(56, 28) == pixmap.toImage().pixelColor(145, 50)   # centre : l'image, intacte

# --- Accessoires : icônes R6Data ---------------------------------------------------------------------

from app.domain.models import PresetDraft  # noqa: E402
from app.services.image_sources import R6DataAttachmentSource  # noqa: E402


def attachment_target(ctx, category, name):
    a_id = next(i for i, c, n in ctx.attachments.all_attachments() if (c, n) == (category, name))
    return Target("attachment", a_id, name, category)


def test_attachment_icon_table_matches_every_catalog_attachment():
    table = json.loads((MAPPINGS_DIR / "r6data_attachments.json").read_text(encoding="utf-8"))
    catalog = json.loads((ROOT / "app/resources/r6_catalog.json").read_text(encoding="utf-8"))
    used = {f"{c}|{n}" for o in catalog["operators"] for w in o["weapons"]
            for c, names in w.get("attachments", {}).items() for n in names}
    assert set(table["icons"]) == used and len(used) == 25            # chaque accessoire, et lui seul
    assert table["commit"] == "b9f028576b9d02a262fdf324f2fd46e28ee5f64e" and "Ubisoft" in table["images_license"]


def test_attachment_source_uses_exact_keys_and_pinned_commit():
    source = R6DataAttachmentSource()
    [candidate] = source.candidates("attachment", "optic|Red Dot A")
    assert candidate.location == ("https://cdn.jsdelivr.net/gh/danielwerg/r6data@b9f028576b9d02a262fdf324f2fd46e28ee5f64e"
                                  "/src/assets/attachments/sights/pngs/red_dot_a.png")
    assert source.candidates("attachment", "barrel|Red Dot A") == []          # catégorie comprise dans la clé
    assert source.candidates("attachment", "optic|red dot a") == []           # pas de rapprochement de noms
    assert source.candidates("weapon", "optic|Red Dot A") == []
    assert "absent de R6Data" in source.why_missing("attachment", "optic|Mon viseur")
    assert source.why_missing("attachment", "optic|Red Dot A") is None


def test_attachment_source_ignores_unsafe_paths(tmp_path):
    table = json.loads((MAPPINGS_DIR / "r6data_attachments.json").read_text(encoding="utf-8"))
    table["icons"]["optic|Piège"] = "../../../secret.png"
    (tmp_path / "t.json").write_text(json.dumps(table), encoding="utf-8")
    assert R6DataAttachmentSource(tmp_path / "t.json").candidates("attachment", "optic|Piège") == []


def test_attachment_search_and_import_never_overwrite(real_ctx, tmp_path):
    ctx = real_ctx                                               # catalogue livré : accessoires R6Data compris
    svc = service(ctx, FakeFetcher({"/red_dot_a.png": ("image/png", png(64, "#ffffff")),
                                    "/suppressor.png": ("image/png", png(64, "#eeeeee"))}), tmp_path)
    targets = svc.missing_targets(["attachment"])
    assert len(targets) == 25 and {t.category for t in targets} == {"optic", "barrel", "grip", "underbarrel"}
    keep = [attachment_target(ctx, "optic", "Red Dot A"), attachment_target(ctx, "barrel", "Suppressor"),
            attachment_target(ctx, "grip", "Angled Grip")]
    report = svc.search(keep, [R6DataAttachmentSource()])
    assert [f.target.name for f in report.found] == ["Red Dot A", "Suppressor"]
    assert [t.name for t in report.not_found] == ["Angled Grip"]          # 404 dans le faux réseau
    mine = tmp_path / "mine.png"
    mine.write_bytes(png(64, "#123456"))
    ctx.images.set_image("attachment", keep[1].entity_id, mine)
    before = ctx.images.image_of("attachment", keep[1].entity_id)
    applied = svc.apply([(f.target, f.options[0]) for f in report.found])
    assert applied.imported == [keep[0]] and applied.skipped == [keep[1]]
    assert ctx.images.image_of("attachment", keep[1].entity_id) == before
    assert len(svc.missing_targets(["attachment"])) == 23


def test_migration_9_keeps_existing_images_and_allows_attachments(tmp_path):
    import sqlite3
    from app.infra.migrations import MIGRATIONS
    path = tmp_path / "old.db"
    ctx = build_context(path)
    target = op_target(ctx, "Ash")
    picture = tmp_path / "ash.png"
    picture.write_bytes(png())
    sha = ctx.images.set_image("operator", target.entity_id, picture)
    con = sqlite3.connect(path)
    with pytest.raises(sqlite3.IntegrityError):                   # avant : genre inconnu refusé par la base
        con.execute("INSERT INTO entity_images VALUES ('autre', 1, ?, 'x')", (sha,))
    con.close()
    assert MIGRATIONS[-1][0] == 9 and ctx.migration.to_version == 9
    assert ctx.images.image_of("operator", target.entity_id) == sha
    r4c = next(w.id for w in ctx.catalog.all_weapons() if w.name == "R4-C")
    pid = ctx.presets.create(PresetDraft("P", target.entity_id, r4c))
    ctx.images.set_image("preset", pid, picture)
    ctx.presets.delete(pid)
    ctx.presets.purge(pid)                                       # déclencheur recréé : l'image suit le preset
    assert ctx.images.image_of("preset", pid) is None