"""Seul module de l'application autorisé à accéder au réseau (contrôlé par un test).

Il n'est importé qu'au moment où l'utilisateur lance lui-même une recherche d'images ou de mise à jour :
au démarrage et pendant l'utilisation normale, aucun module réseau n'est chargé (vérifié par
l'auto-vérification).

Garde-fous :
- HTTPS uniquement, vers une liste fermée d'hôtes ; une redirection vers un autre hôte est refusée ;
- aucun cookie, aucun identifiant, aucune donnée de l'utilisateur dans les requêtes ;
- taille de réponse plafonnée pendant la lecture (jamais de lecture complète d'un fichier démesuré) ;
- délai d'attente court.
"""
from __future__ import annotations

import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from .. import __version__

ALLOWED_HOSTS = frozenset({"cdn.jsdelivr.net"})
IMAGE_ACCEPT = "image/png,image/jpeg,image/webp,image/svg+xml"
USER_AGENT = f"R6ProfileManager/{__version__}"
DEFAULT_TIMEOUT = 15
_CHUNK = 64 * 1024


class FetchError(Exception):
    def __init__(self, message: str, *, not_found: bool = False) -> None:
        super().__init__(message)
        self.not_found = not_found


@dataclass(frozen=True)
class Fetched:
    url: str
    content_type: str
    data: bytes


def check_url(url: str, allowed_hosts: frozenset[str], require_https: bool = True) -> None:
    parts = urlsplit(url)
    if require_https and parts.scheme != "https":
        raise FetchError(f"Adresse refusée (HTTPS obligatoire) : {url}")
    if parts.scheme not in ("https", "http"):
        raise FetchError(f"Adresse refusée : {url}")
    if (parts.hostname or "").lower() not in allowed_hosts:
        raise FetchError(f"Hôte non autorisé : {parts.hostname}")
    if parts.username or parts.password:
        raise FetchError("Adresse refusée (identifiants dans l'adresse).")


class _GuardedRedirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed_hosts: frozenset[str], require_https: bool) -> None:
        self.allowed_hosts = allowed_hosts
        self.require_https = require_https

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001 (signature urllib)
        check_url(newurl, self.allowed_hosts, self.require_https)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str, *, max_bytes: int, timeout: float = DEFAULT_TIMEOUT,
          allowed_hosts: frozenset[str] = ALLOWED_HOSTS, require_https: bool = True,
          accept: str = IMAGE_ACCEPT) -> Fetched:
    """Télécharge `url` (au plus `max_bytes` octets). Lève FetchError avec un message en français."""
    chunks: list[bytes] = []
    final_url, content_type = _stream(url, chunks.append, max_bytes=max_bytes, timeout=timeout,
                                      allowed_hosts=allowed_hosts, require_https=require_https, accept=accept)
    return Fetched(final_url, content_type, b"".join(chunks))


def fetch_to_file(url: str, dest: Path, *, max_bytes: int, allowed_hosts: frozenset[str],
                  progress: Callable[[int, int], None] | None = None,
                  cancelled: Callable[[], bool] | None = None, timeout: float = 30,
                  accept: str = "application/octet-stream") -> int:
    """Écrit `url` dans `dest` au fil de la lecture ; renvoie le nombre d'octets. `dest` est supprimé en cas
    d'échec ou d'annulation."""
    written = 0

    def write(chunk: bytes) -> None:
        nonlocal written
        if cancelled and cancelled():
            raise FetchError("Téléchargement annulé.")
        handle.write(chunk)
        written += len(chunk)
        if progress:
            progress(written, expected[0])
    expected = [0]
    try:
        with open(dest, "wb") as handle:
            _stream(url, write, max_bytes=max_bytes, timeout=timeout, allowed_hosts=allowed_hosts,
                    require_https=True, accept=accept, on_length=lambda n: expected.__setitem__(0, n))
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return written


def _stream(url: str, sink: Callable[[bytes], None], *, max_bytes: int, timeout: float,
            allowed_hosts: frozenset[str], require_https: bool, accept: str,
            on_length: Callable[[int], None] | None = None) -> tuple[str, str]:
    check_url(url, allowed_hosts, require_https)
    opener = urllib.request.build_opener(_GuardedRedirects(allowed_hosts, require_https))
    opener.addheaders = [("User-Agent", USER_AGENT), ("Accept", accept)]
    try:
        with opener.open(url, timeout=timeout) as response:
            content_type = (response.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            declared = response.headers.get("Content-Length")
            if declared and declared.isdigit():
                if int(declared) > max_bytes:
                    raise FetchError(f"Fichier trop lourd ({int(declared) // 1024} Ko, maximum {max_bytes // 1024} Ko).")
                if on_length:
                    on_length(int(declared))
            total = 0
            while True:
                chunk = response.read(_CHUNK)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise FetchError(f"Fichier trop lourd (plus de {max_bytes // 1024} Ko).")
                sink(chunk)
            return response.geturl(), content_type
    except FetchError:
        raise
    except urllib.error.HTTPError as exc:
        raise FetchError(f"Réponse HTTP {exc.code}", not_found=exc.code in (404, 410)) from None
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, FetchError):
            raise reason from None
        raise FetchError(f"Connexion impossible : {reason}") from None
    except (OSError, ValueError) as exc:
        raise FetchError(f"Connexion impossible : {exc}") from None
