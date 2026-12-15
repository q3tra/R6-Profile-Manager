"""Mises à jour depuis GitHub : lecture de la version publiée, téléchargement vérifié, interface."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from app.infra import web_fetch
from app.services import update_service as us
from app.services.update_service import UpdateError, UpdateService
from app.ui.settings_page import SettingsPage

REPO = "joueur/R6-Profile-Manager"
INSTALLER = b"MZ" + b"\x90" * 5000


def release_json(version="0.9.0", tag=None, repo=REPO, data=INSTALLER, **changes) -> dict:
    tag = tag or f"v{version}"
    name = f"R6ProfileManager-{version}-setup.exe"
    base = f"https://github.com/{repo}/releases/download/{tag}/"
    body = {"tag_name": tag, "draft": False, "prerelease": False, "body": "Nouveautés de test",
            "published_at": "2026-12-16T10:00:00Z",
            "assets": [{"name": name, "size": len(data), "browser_download_url": base + name},
                       {"name": name + ".sha256", "size": 100, "browser_download_url": base + name + ".sha256"}]}
    body.update(changes)
    return body


class FakeNetwork:
    def __init__(self, release: dict | None = None, data: bytes = INSTALLER, checksum: str | None = None) -> None:
        self.release = release if release is not None else release_json(data=data)
        self.data = data
        self.checksum = checksum
        self.calls: list[tuple[str, frozenset]] = []

    def get(self, url, max_bytes, hosts, accept):
        self.calls.append((url, hosts))
        if url.endswith("/releases/latest"):
            return json.dumps(self.release).encode()
        if url.endswith(".sha256"):
            name = url.rsplit("/", 1)[1][:-len(".sha256")]
            return (self.checksum or f"{hashlib.sha256(INSTALLER).hexdigest()}  {name}\n").encode()
        raise UpdateError("Réponse HTTP 404")

    def download(self, url, dest, max_bytes, hosts, progress, cancelled):
        self.calls.append((url, hosts))
        dest.write_bytes(self.data)
        if progress:
            progress(len(self.data), len(self.data))


def service(tmp_path, network=None, current="0.8.0", repository=REPO) -> UpdateService:
    return UpdateService(tmp_path / "updates", repository, current, network or FakeNetwork())


# --- Recherche ----------------------------------------------------------------------------------

def test_check_reads_the_latest_release_from_the_api_only(tmp_path):
    net = FakeNetwork()
    check = service(tmp_path, net).check()
    assert check.available and check.latest.version == "0.9.0" and check.latest.published_at == "2026-12-16"
    assert check.latest.installer_url == (f"https://github.com/{REPO}/releases/download/v0.9.0/"
                                          "R6ProfileManager-0.9.0-setup.exe")
    assert net.calls == [(f"https://api.github.com/repos/{REPO}/releases/latest", us.API_HOSTS)]


@pytest.mark.parametrize("current, available", [("0.8.0", True), ("0.9.0", False), ("0.10.0", False),
                                                ("0.8.9", True), ("1.0.0", False)])
def test_only_a_strictly_newer_version_is_offered(tmp_path, current, available):
    assert service(tmp_path, current=current).check().available is available


@pytest.mark.parametrize("release, message", [
    (release_json(draft=True), "brouillon"),
    (release_json(prerelease=True), "préversion"),
    (release_json(tag="dernière"), "illisible"),
    (release_json(assets=[]), "ne contient pas"),
    (release_json(repo="autre/depot"), "Adresse de téléchargement inattendue"),
    (release_json(tag="v0.9.0", version="0.9.1"), "ne contient pas"),
    ({"message": "Not Found"}, "aucune version publiée"),
])
def test_unexpected_releases_are_refused(tmp_path, release, message):
    with pytest.raises(UpdateError, match=message):
        service(tmp_path, FakeNetwork(release)).check()


def test_assets_from_another_tag_are_refused(tmp_path):
    release = release_json()
    release["assets"][0]["browser_download_url"] = release["assets"][0]["browser_download_url"].replace(
        "/v0.9.0/", "/v0.1.0/")
    with pytest.raises(UpdateError, match="Adresse de téléchargement inattendue"):
        service(tmp_path, FakeNetwork(release)).check()


def test_oversized_installer_is_refused_before_download(tmp_path):
    release = release_json()
    release["assets"][0]["size"] = us.MAX_INSTALLER_BYTES + 1
    with pytest.raises(UpdateError, match="Taille"):
        service(tmp_path, FakeNetwork(release)).check()


@pytest.mark.parametrize("repository", ["", "OWNER/R6-Profile-Manager", "pas un dépôt", "a/b/c", "-x/y"])
def test_unconfigured_repository_contacts_nothing(tmp_path, repository):
    net = FakeNetwork()
    svc = service(tmp_path, net, repository=repository)
    assert not svc.configured
    with pytest.raises(UpdateError, match="configuré"):
        svc.check()
    assert net.calls == []


def test_shipped_repository_is_configured():
    assert UpdateService(Path("x")).configured, "GITHUB_REPOSITORY doit nommer le dépôt de publication"


# --- Téléchargement vérifié -----------------------------------------------------------------------

def test_download_verifies_and_keeps_the_installer(tmp_path):
    net = FakeNetwork()
    svc = service(tmp_path, net)
    release = svc.check().latest
    seen = []
    path = svc.download(release, progress=lambda d, t: seen.append((d, t)))
    assert path == tmp_path / "updates" / "R6ProfileManager-0.9.0-setup.exe" and path.read_bytes() == INSTALLER
    assert seen == [(len(INSTALLER), len(INSTALLER))]
    assert [hosts for _url, hosts in net.calls[1:]] == [us.DOWNLOAD_HOSTS, us.DOWNLOAD_HOSTS]
    assert not list((tmp_path / "updates").glob("*.part"))
    net.calls.clear()
    assert svc.download(release) == path                       # déjà vérifié : pas de second téléchargement
    assert len(net.calls) == 1


@pytest.mark.parametrize("data, checksum, message", [
    (b"MZ" + b"\x00" * 5000, None, "empreinte SHA-256 différente"),
    (b"PK" + b"\x90" * 5000, None, "pas un programme Windows"),
    (INSTALLER + b"!", None, "taille différente"),
    (INSTALLER, "0" * 64 + "  autre-setup.exe", "ne correspond pas"),
    (INSTALLER, "pas une empreinte", "ne correspond pas"),
])
def test_a_suspicious_installer_is_deleted_and_never_kept(tmp_path, data, checksum, message):
    release = release_json(data=INSTALLER)
    svc = service(tmp_path, FakeNetwork(release, data=data, checksum=checksum))
    with pytest.raises(UpdateError, match=message):
        svc.download(svc.check().latest)
    assert not any((tmp_path / "updates").glob("*")) if (tmp_path / "updates").exists() else True


def test_old_installers_are_cleaned_at_startup(tmp_path):
    from app.bootstrap import build_context
    updates = tmp_path / "cache" / "updates"
    updates.mkdir(parents=True)
    (updates / "R6ProfileManager-0.8.0-setup.exe").write_bytes(INSTALLER)
    ctx = build_context(tmp_path / "r6.db")
    assert ctx.updates.download_dir == updates and not any(updates.iterdir())


def test_fetch_to_file_removes_the_partial_file_when_cancelled(tmp_path, monkeypatch):
    def stream(url, sink, **kwargs):
        sink(b"abc")
        sink(b"def")
        return url, "application/octet-stream"
    monkeypatch.setattr(web_fetch, "_stream", stream)
    dest = tmp_path / "f.part"
    calls = []
    with pytest.raises(web_fetch.FetchError, match="annulé"):
        web_fetch.fetch_to_file("https://github.com/x", dest, max_bytes=10, allowed_hosts=us.DOWNLOAD_HOSTS,
                                cancelled=lambda: len(calls) > 0, progress=lambda d, t: calls.append(d))
    assert calls == [3] and not dest.exists()
    assert web_fetch.fetch_to_file("https://github.com/x", dest, max_bytes=10,
                                   allowed_hosts=us.DOWNLOAD_HOSTS) == 6
    assert dest.read_bytes() == b"abcdef"


def test_redirects_outside_the_download_hosts_are_refused():
    with pytest.raises(web_fetch.FetchError, match="Hôte non autorisé"):
        web_fetch.check_url("https://evil.example/setup.exe", us.DOWNLOAD_HOSTS)
    with pytest.raises(web_fetch.FetchError, match="HTTPS"):
        web_fetch.check_url("http://github.com/x", us.DOWNLOAD_HOSTS)


# --- Interface ----------------------------------------------------------------------------------

def make_page(qtbot, ctx, tmp_path, network, answers):
    ctx.updates = service(tmp_path, network)
    page = SettingsPage(ctx)
    qtbot.addWidget(page)
    page.questions, page.warnings, page.launched, page.quits = [], [], [], []

    def confirm(title, text):
        page.questions.append((title, text))
        return answers.pop(0)
    page.confirm = confirm
    page.warn = lambda title, text: page.warnings.append(text)
    page.launch_installer = lambda path: page.launched.append(path) or True
    page.quit_app = lambda: page.quits.append(True)
    return page


def run_update(qtbot, page):
    assert page.check_updates()
    qtbot.waitUntil(lambda: not page.update_busy and bool(page.launched or page.warnings or page.questions),
                    timeout=5000)
    qtbot.waitUntil(lambda: not page.update_busy, timeout=5000)


def test_ui_checks_downloads_then_launches_the_verified_installer(qtbot, ctx, tmp_path):
    page = make_page(qtbot, ctx, tmp_path, FakeNetwork(), [True, True])
    assert page.update_btn.isEnabled()
    run_update(qtbot, page)
    qtbot.waitUntil(lambda: bool(page.quits), timeout=5000)  # noqa: PT
    assert [t for t, _ in page.questions] == ["Mise à jour disponible", "Installer la mise à jour"]
    assert "Nouveautés de test" in page.questions[0][1] and "0.9.0" in page.questions[0][1]
    assert page.launched == [tmp_path / "updates" / "R6ProfileManager-0.9.0-setup.exe"]


def test_ui_does_nothing_when_the_user_declines(qtbot, ctx, tmp_path):
    net = FakeNetwork()
    page = make_page(qtbot, ctx, tmp_path, net, [False])
    run_update(qtbot, page)
    assert len(net.calls) == 1 and page.launched == [] and page.quits == []
    assert "0.9.0 disponible" in page.update_label.text()


def test_ui_reports_when_already_up_to_date(qtbot, ctx, tmp_path):
    page = make_page(qtbot, ctx, tmp_path, FakeNetwork(release_json(version="0.8.0")), [])
    assert page.check_updates()
    qtbot.waitUntil(lambda: not page.update_busy, timeout=5000)
    assert "dernière version (0.8.0)" in page.update_label.text() and page.questions == []


def test_ui_shows_refusals_and_never_launches(qtbot, ctx, tmp_path):
    page = make_page(qtbot, ctx, tmp_path, FakeNetwork(data=b"MZ" + b"\x00" * 5000), [True])
    run_update(qtbot, page)
    qtbot.waitUntil(lambda: bool(page.warnings), timeout=5000)
    assert "empreinte SHA-256" in page.warnings[0] and page.launched == [] and page.quits == []
    assert page.update_btn.isEnabled()


def test_ui_without_repository_disables_the_button(qtbot, ctx, tmp_path):
    ctx.updates = UpdateService(tmp_path / "u", "", "0.8.0", FakeNetwork())
    page = SettingsPage(ctx)
    qtbot.addWidget(page)
    assert not page.update_btn.isEnabled() and not page.check_updates()
