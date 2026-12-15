"""Mises à jour de l'application depuis les versions publiées sur GitHub.

Rien ne part au démarrage : la recherche n'a lieu que lorsque l'utilisateur clique sur « Rechercher une mise
à jour ». Le module réseau (app/infra/web_fetch.py) n'est chargé qu'à ce moment-là.

Garde-fous :
- seuls api.github.com (description de la dernière version) et github.com, avec ses deux hôtes de
  téléchargement, sont contactés, en HTTPS, sans identifiant ni donnée de l'utilisateur ;
- la version doit être strictement plus récente que celle installée ;
- l'installateur doit porter le nom attendu, être publié dans ce dépôt sous l'étiquette de la version, et sa
  taille est plafonnée ;
- son empreinte SHA-256 est comparée à celle du fichier .sha256 publié avec lui, et son en-tête doit être celui
  d'un exécutable Windows. Un fichier qui ne passe pas ces contrôles est supprimé et n'est jamais lancé ;
- l'installation reste l'installateur habituel, visible, que l'utilisateur fait avancer lui-même.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .. import __version__

log = logging.getLogger(__name__)

GITHUB_REPOSITORY = "q3tra/R6-Profile-Manager"     # dépôt public où sont publiées les versions
API_HOSTS = frozenset({"api.github.com"})
DOWNLOAD_HOSTS = frozenset({"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"})
MAX_RELEASE_BYTES = 512 * 1024
MAX_CHECKSUM_BYTES = 4 * 1024
MAX_INSTALLER_BYTES = 150 * 1024 * 1024
MAX_NOTES_CHARS = 4000

_VERSION = re.compile(r"^v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})$")
_REPOSITORY = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")
_CHECKSUM = re.compile(r"^([0-9a-fA-F]{64}) [ *]?(\S+)\s*$")


class UpdateError(Exception):
    """Erreur de mise à jour, avec un message en français destiné à l'utilisateur."""


@dataclass(frozen=True)
class Release:
    version: str
    tag: str
    notes: str
    published_at: str
    installer_name: str
    installer_url: str
    installer_size: int
    checksum_url: str


@dataclass(frozen=True)
class UpdateCheck:
    current: str
    latest: Release

    @property
    def available(self) -> bool:
        return parse_version(self.latest.version) > parse_version(self.current)


def parse_version(text: str) -> tuple[int, int, int]:
    match = _VERSION.match(text.strip())
    if not match:
        raise UpdateError(f"Numéro de version illisible : « {text[:40]} ».")
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def installer_name(version: str) -> str:
    return f"R6ProfileManager-{version}-setup.exe"


class _Network:
    """Accès réseau réel, chargé à la première utilisation (remplaçable dans les tests)."""

    def get(self, url: str, max_bytes: int, hosts: frozenset[str], accept: str) -> bytes:
        from ..infra.web_fetch import FetchError, fetch
        try:
            return fetch(url, max_bytes=max_bytes, allowed_hosts=hosts, accept=accept).data
        except FetchError as exc:
            raise UpdateError(str(exc)) from None

    def download(self, url: str, dest: Path, max_bytes: int, hosts: frozenset[str],
                 progress: Callable[[int, int], None] | None, cancelled: Callable[[], bool] | None) -> None:
        from ..infra.web_fetch import FetchError, fetch_to_file
        try:
            fetch_to_file(url, dest, max_bytes=max_bytes, allowed_hosts=hosts, progress=progress, cancelled=cancelled)
        except FetchError as exc:
            raise UpdateError(str(exc)) from None


class UpdateService:
    def __init__(self, download_dir: Path, repository: str = GITHUB_REPOSITORY, current: str = __version__,
                 network: _Network | None = None) -> None:
        self.download_dir = Path(download_dir)
        self.repository = repository
        self.current = current
        self.network = network or _Network()

    @property
    def configured(self) -> bool:
        return bool(_REPOSITORY.match(self.repository)) and not self.repository.startswith("OWNER/")

    @property
    def releases_page(self) -> str:
        return f"https://github.com/{self.repository}/releases"

    # --- Recherche -----------------------------------------------------------------------------

    def check(self) -> UpdateCheck:
        if not self.configured:
            raise UpdateError("Aucun dépôt GitHub n'est configuré pour les mises à jour.")
        url = f"https://api.github.com/repos/{self.repository}/releases/latest"
        raw = self.network.get(url, MAX_RELEASE_BYTES, API_HOSTS, "application/vnd.github+json")
        release = self.parse_release(raw)
        log.info("Mise à jour : dernière version publiée %s (installée %s)", release.version, self.current)
        return UpdateCheck(self.current, release)

    def parse_release(self, raw: bytes) -> Release:
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise UpdateError("Réponse de GitHub illisible.") from None
        if not isinstance(data, dict) or not isinstance(data.get("tag_name"), str):
            raise UpdateError("Réponse de GitHub inattendue (aucune version publiée ?).")
        if data.get("draft") or data.get("prerelease"):
            raise UpdateError("La dernière version publiée est un brouillon ou une préversion.")
        tag = data["tag_name"]
        major, minor, patch = parse_version(tag)
        version = f"{major}.{minor}.{patch}"
        name = installer_name(version)
        assets = {a.get("name"): a for a in data.get("assets") or [] if isinstance(a, dict)}
        installer, checksum = assets.get(name), assets.get(f"{name}.sha256")
        if installer is None or checksum is None:
            raise UpdateError(f"La version {version} ne contient pas {name} et son empreinte {name}.sha256.")
        size = installer.get("size")
        if not isinstance(size, int) or not 0 < size <= MAX_INSTALLER_BYTES:
            raise UpdateError(f"Taille d'installateur inattendue pour la version {version}.")
        base = f"https://github.com/{self.repository}/releases/download/{tag}/"
        for asset in (installer, checksum):
            if asset.get("browser_download_url") != base + asset["name"]:
                raise UpdateError("Adresse de téléchargement inattendue : elle doit venir de ce dépôt et de cette "
                                  "version.")
        notes = data.get("body") if isinstance(data.get("body"), str) else ""
        published = data.get("published_at") if isinstance(data.get("published_at"), str) else ""
        return Release(version, tag, notes.strip()[:MAX_NOTES_CHARS], published[:10], name,
                       installer["browser_download_url"], size, checksum["browser_download_url"])

    # --- Téléchargement -------------------------------------------------------------------------

    def expected_sha256(self, release: Release) -> str:
        raw = self.network.get(release.checksum_url, MAX_CHECKSUM_BYTES, DOWNLOAD_HOSTS, "application/octet-stream")
        try:
            line = raw.decode("ascii").strip().splitlines()[0]
        except (UnicodeDecodeError, IndexError):
            raise UpdateError("Fichier d'empreinte illisible.") from None
        match = _CHECKSUM.match(line)
        if not match or match.group(2) != release.installer_name:
            raise UpdateError("Le fichier d'empreinte ne correspond pas à l'installateur.")
        return match.group(1).lower()

    def download(self, release: Release, progress: Callable[[int, int], None] | None = None,
                 cancelled: Callable[[], bool] | None = None) -> Path:
        """Télécharge et vérifie l'installateur ; renvoie son chemin. Rien n'est lancé ici."""
        expected = self.expected_sha256(release)
        self.download_dir.mkdir(parents=True, exist_ok=True)
        final = self.download_dir / release.installer_name
        if final.is_file() and _sha256(final) == expected:
            return final                                    # déjà téléchargé et vérifié
        partial = final.with_suffix(".part")
        self.network.download(release.installer_url, partial, min(release.installer_size, MAX_INSTALLER_BYTES),
                              DOWNLOAD_HOSTS, progress, cancelled)
        try:
            problem = self._problem(partial, release, expected)
            if problem:
                raise UpdateError(f"Installateur refusé : {problem}. Il a été supprimé.")
            final.unlink(missing_ok=True)
            partial.replace(final)
        finally:
            partial.unlink(missing_ok=True)
        log.info("Mise à jour : installateur %s téléchargé et vérifié", release.installer_name)
        return final

    @staticmethod
    def _problem(path: Path, release: Release, expected: str) -> str | None:
        if not path.is_file() or path.stat().st_size != release.installer_size:
            return "taille différente de celle annoncée"
        with open(path, "rb") as handle:
            if handle.read(2) != b"MZ":
                return "ce n'est pas un programme Windows"
        if _sha256(path) != expected:
            return "empreinte SHA-256 différente de celle publiée"
        return None

    def clean_downloads(self) -> None:
        """Supprime les installateurs téléchargés (appelé au démarrage suivant)."""
        if self.download_dir.is_dir():
            for path in self.download_dir.glob("R6ProfileManager-*"):
                try:
                    path.unlink(missing_ok=True)
                except OSError:                              # installateur encore ouvert : au prochain démarrage
                    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()
