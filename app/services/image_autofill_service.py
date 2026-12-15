"""Remplissage automatique des images manquantes du catalogue (opérateurs, armes).

Une source peut avoir une méthode `load(fetch)` (lecture de son index, une fois par recherche) et
`why_missing(kind, name)` (motif précis quand elle n'a rien pour un élément).

Déroulement :
1. `missing_targets` (fil principal) : éléments du catalogue sans image ;
2. `search` (fil de travail, sans accès à la base) : pour chaque élément, chaque source propose des
   candidats ; chaque fichier est téléchargé (ou lu), contrôlé, converti en PNG et mis en cache ;
3. l'utilisateur choisit dans l'aperçu ;
4. `apply` (fil principal) : passe par l'import existant (`ImageService.set_image`), et n'écrase jamais
   une image déjà associée, y compris si l'utilisateur en a ajouté une pendant la recherche.

Le cache garde les conversions réussies 30 jours et les absences 7 jours : une seconde recherche ne
recontacte pas le réseau pour ce qui est déjà connu.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Protocol

from PySide6.QtGui import QImage

from ..domain.errors import NotFoundError, ValidationError
from ..infra.diagnostics import measured
from ..infra.image_store import MAX_FILE_BYTES, decode_checked, encode_png
from ..infra.svg_raster import looks_like_svg, rasterize
from .attachment_service import AttachmentService
from .catalog_service import CatalogService
from .image_service import ImageService
from .image_sources import Candidate

log = logging.getLogger(__name__)

AUTOFILL_KINDS = ("operator", "weapon", "attachment")
CACHE_TTL_FOUND = timedelta(days=30)
CACHE_TTL_MISSING = timedelta(days=7)
MIN_SIDE = 32
MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024
INDEX_FILE = "index.json"


class Source(Protocol):
    id: str
    name: str

    def candidates(self, kind: str, name: str) -> list[Candidate]: ...


@dataclass(frozen=True)
class Target:
    kind: str
    entity_id: int
    name: str
    category: str = ""          # accessoires seulement : optic, barrel, grip, underbarrel

    @property
    def key(self) -> str:
        """Ce que reçoivent les sources : le nom, préfixé de la catégorie pour un accessoire."""
        return f"{self.category}|{self.name}" if self.category else self.name


@dataclass(frozen=True)
class Prepared:
    candidate: Candidate
    png_path: Path
    sha: str
    width: int
    height: int


@dataclass
class Found:
    target: Target
    options: list[Prepared]


@dataclass
class SearchReport:
    missing: int = 0
    found: list[Found] = field(default_factory=list)
    not_found: list[Target] = field(default_factory=list)
    errors: list[tuple[Target, str]] = field(default_factory=list)
    downloaded: int = 0
    from_cache: int = 0
    cancelled: bool = False
    missing_reasons: dict[Target, str] = field(default_factory=dict)   # motif précis, quand une source le connaît
    source_errors: list[str] = field(default_factory=list)              # source inutilisable (index illisible…)


@dataclass
class ApplyReport:
    imported: list[Target] = field(default_factory=list)
    skipped: list[Target] = field(default_factory=list)       # une image existait déjà : rien d'écrasé
    errors: list[tuple[Target, str]] = field(default_factory=list)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _message(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return " ".join(exc.messages)
    return str(exc) or type(exc).__name__


def prepare_image(data: bytes, content_type: str = "") -> QImage:
    """Octets reçus → image contrôlée. Refuse les pages HTML, les fichiers corrompus, trop petits ou vides."""
    head = data[:512].lstrip().lower()
    if content_type == "text/html" or head.startswith((b"<!doctype html", b"<html")):
        raise ValidationError(["Page web reçue à la place d'une image."])
    if content_type == "image/svg+xml" or looks_like_svg(data):
        image = rasterize(data)
    else:
        image = decode_checked(data)
    if min(image.width(), image.height()) < MIN_SIDE:
        raise ValidationError([f"Image trop petite ({image.width()}×{image.height()} px, minimum {MIN_SIDE} px)."])
    probe = image.scaled(16, 16).convertToFormat(QImage.Format_ARGB32)
    if image.hasAlphaChannel() and all(probe.pixelColor(x, y).alpha() == 0 for x in range(16) for y in range(16)):
        raise ValidationError(["Image vide (entièrement transparente)."])
    return image


class DownloadCache:
    """Conversions PNG nommées par empreinte, et index adresse → résultat avec date."""

    def __init__(self, root: Path, clock: Callable[[], datetime] = _utc_now) -> None:
        self.root = Path(root)
        self.clock = clock
        self._index: dict[str, dict] | None = None
        self._dirty = False

    def _entries(self) -> dict[str, dict]:
        if self._index is None:
            try:
                loaded = json.loads((self.root / INDEX_FILE).read_text(encoding="utf-8"))
                self._index = loaded if isinstance(loaded, dict) else {}
            except (OSError, ValueError):
                self._index = {}       # cache absent ou abîmé : on repart de zéro, rien n'est perdu
        return self._index

    def path_for(self, sha: str) -> Path:
        return self.root / f"{sha}.png"

    def lookup(self, location: str) -> dict | None:
        entry = self._entries().get(location)
        if not isinstance(entry, dict):
            return None
        try:
            age = self.clock() - datetime.fromisoformat(entry["at"])
        except (KeyError, TypeError, ValueError):
            return None
        if entry.get("status") in ("missing", "invalid"):
            return entry if age < CACHE_TTL_MISSING else None
        if entry.get("status") == "found" and age < CACHE_TTL_FOUND and self.path_for(entry.get("sha", "")).is_file():
            return entry
        return None

    def store_image(self, image: QImage, location: str | None) -> tuple[str, Path]:
        payload = encode_png(image)
        sha = hashlib.sha256(payload).hexdigest()
        target = self.path_for(sha)
        if not target.exists():
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(f".{target.name}.tmp")
            tmp.write_bytes(payload)
            os.replace(tmp, target)
        if location is not None:
            self._entries()[location] = {"status": "found", "sha": sha, "w": image.width(), "h": image.height(),
                                         "at": self.clock().isoformat()}
            self._dirty = True
        return sha, target

    def get_blob(self, location: str) -> bytes | None:
        entry = self._entries().get(location)
        if not isinstance(entry, dict) or entry.get("status") != "blob":
            return None
        try:
            if self.clock() - datetime.fromisoformat(entry["at"]) >= CACHE_TTL_FOUND:
                return None
            return self._blob_path(location).read_bytes()
        except (KeyError, TypeError, ValueError, OSError):
            return None

    def _blob_path(self, location: str) -> Path:
        """Nom dérivé de l'adresse, jamais lu dans l'index : un index modifié ne peut pas viser un autre fichier."""
        return self.root / f"blob-{hashlib.sha256(location.encode()).hexdigest()}.bin"

    def put_blob(self, location: str, data: bytes) -> None:
        target = self._blob_path(location)
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.tmp")
        tmp.write_bytes(data)
        os.replace(tmp, target)
        self._entries()[location] = {"status": "blob", "at": self.clock().isoformat()}
        self._dirty = True

    def store_missing(self, location: str) -> None:
        self._entries()[location] = {"status": "missing", "at": self.clock().isoformat()}
        self._dirty = True

    def store_invalid(self, location: str, message: str) -> None:
        """Fichier reçu mais refusé : pas retéléchargé avant l'expiration, le motif est gardé."""
        self._entries()[location] = {"status": "invalid", "reason": message[:300], "at": self.clock().isoformat()}
        self._dirty = True

    def save(self) -> None:
        if not self._dirty:
            return
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.root / f".{INDEX_FILE}.tmp"
        tmp.write_text(json.dumps(self._entries(), ensure_ascii=False, indent=0), encoding="utf-8")
        os.replace(tmp, self.root / INDEX_FILE)
        self._dirty = False


class ImageAutofillService:
    def __init__(self, catalog: CatalogService, images: ImageService, cache_dir: Path,
                 fetcher: Callable[..., object] | None = None, clock: Callable[[], datetime] = _utc_now,
                 attachments: AttachmentService | None = None) -> None:
        self.catalog = catalog
        self.attachments = attachments
        self.images = images
        self.cache = DownloadCache(cache_dir, clock)
        self._fetcher = fetcher

    # --- Fil principal -----------------------------------------------------------------------

    def missing_targets(self, kinds: Iterable[str] = AUTOFILL_KINDS) -> list[Target]:
        targets: list[Target] = []
        for kind in kinds:
            if kind not in AUTOFILL_KINDS:
                raise ValueError(f"type d'élément non pris en charge : {kind}")
            have = self.images.images_of(kind)
            if kind == "attachment":
                known = self.attachments.all_attachments() if self.attachments else []
                targets += [Target(kind, a_id, name, category) for a_id, category, name in known if a_id not in have]
                continue
            items = self.catalog.operators() if kind == "operator" else self.catalog.all_weapons()
            targets += [Target(kind, item.id, item.name) for item in items if item.id not in have]
        return targets

    @measured("images.import_auto")
    def apply(self, selections: Iterable[tuple[Target, Prepared]]) -> ApplyReport:
        report = ApplyReport()
        for target, prepared in selections:
            if self.images.image_of(target.kind, target.entity_id) is not None:
                report.skipped.append(target)          # jamais d'écrasement sans validation
                continue
            try:
                self.images.set_image(target.kind, target.entity_id, prepared.png_path)
                report.imported.append(target)
            except (ValidationError, NotFoundError, OSError) as exc:
                report.errors.append((target, _message(exc)))
        log.info("Images automatiques : %s importée(s), %s ignorée(s) (déjà présentes), %s erreur(s)",
                 len(report.imported), len(report.skipped), len(report.errors))
        return report

    # --- Fil de travail (aucun accès à la base) ----------------------------------------------

    @measured("images.recherche_auto")
    def search(self, targets: list[Target], sources: list[Source],
               progress: Callable[[int, int], None] | None = None,
               cancelled: Callable[[], bool] | None = None) -> SearchReport:
        report = SearchReport(missing=len(targets))
        try:
            usable = []
            wanted = {t.kind for t in targets}
            for source in sources:
                if not wanted & set(getattr(source, "kinds", AUTOFILL_KINDS)):
                    continue                     # rien à chercher chez elle : pas même son index
                if hasattr(source, "load"):
                    try:
                        source.load(lambda url, limit: self._fetch_bytes(url, limit, report))
                    except Exception as exc:  # noqa: BLE001 — une source en panne n'empêche pas les autres
                        report.source_errors.append(f"{source.name} : {_message(exc)}")
                        continue
                usable.append(source)
            sources = usable
            for done, target in enumerate(targets, start=1):
                if cancelled and cancelled():
                    report.cancelled = True
                    break
                options: list[Prepared] = []
                problems: list[str] = []
                for source in sources:
                    for candidate in source.candidates(target.kind, target.key):
                        try:
                            prepared = self._obtain(candidate, report)
                        except Exception as exc:  # noqa: BLE001 — un fichier refusé n'arrête pas la recherche
                            problems.append(f"{candidate.label} : {_message(exc)}")
                            continue
                        if prepared is not None and all(p.sha != prepared.sha for p in options):
                            options.append(prepared)     # doublon (même image chez deux sources) écarté
                if options:
                    report.found.append(Found(target, options))
                elif problems:
                    report.errors.append((target, " ; ".join(problems)))
                else:
                    report.not_found.append(target)
                    reasons = [r for r in (getattr(s, "why_missing", lambda k, n: None)(target.kind, target.key)
                                           for s in sources) if r]
                    if reasons:
                        report.missing_reasons[target] = " ; ".join(reasons)
                if progress:
                    progress(done, len(targets))
        finally:
            try:
                self.cache.save()
            except OSError as exc:
                log.warning("Cache d'images non enregistré : %s", exc)
        log.info("Recherche d'images : %s manquante(s), %s trouvée(s), %s introuvable(s), %s erreur(s), "
                 "%s téléchargement(s), %s depuis le cache", report.missing, len(report.found),
                 len(report.not_found), len(report.errors), report.downloaded, report.from_cache)
        return report

    def _fetch_bytes(self, url: str, max_bytes: int, report: SearchReport) -> bytes:
        """Fichier de données d'une source (index JSON…), mis en cache comme les images."""
        cached = self.cache.get_blob(url)
        if cached is not None:
            report.from_cache += 1
            return cached
        fetched = self._fetch(url, max_bytes=max_bytes)
        report.downloaded += 1
        self.cache.put_blob(url, fetched.data)
        return fetched.data

    def _fetch(self, url: str, max_bytes: int):
        if self._fetcher is None:
            from ..infra.web_fetch import fetch     # réseau chargé seulement à la première recherche
            self._fetcher = fetch
        return self._fetcher(url, max_bytes=max_bytes)

    def _obtain(self, candidate: Candidate, report: SearchReport) -> Prepared | None:
        if not candidate.remote:
            path = Path(candidate.location)
            if path.stat().st_size > MAX_FILE_BYTES:
                raise ValidationError(["Image trop lourde : 5 Mo maximum."])
            image = prepare_image(path.read_bytes())
            sha, png = self.cache.store_image(image, None)     # un fichier local peut changer : pas d'index
            return Prepared(candidate, png, sha, image.width(), image.height())

        entry = self.cache.lookup(candidate.location)
        if entry is not None:
            report.from_cache += 1
            if entry["status"] == "missing":
                return None
            if entry["status"] == "invalid":
                raise ValidationError([str(entry.get("reason") or "Fichier refusé.")])
            return Prepared(candidate, self.cache.path_for(entry["sha"]), entry["sha"],
                            int(entry.get("w", 0)), int(entry.get("h", 0)))
        from ..infra.web_fetch import FetchError
        try:
            fetched = self._fetch(candidate.location, max_bytes=MAX_DOWNLOAD_BYTES)
        except FetchError as exc:
            if exc.not_found:
                self.cache.store_missing(candidate.location)
                return None
            raise
        report.downloaded += 1
        try:
            image = prepare_image(fetched.data, fetched.content_type)
        except ValidationError as exc:
            self.cache.store_invalid(candidate.location, _message(exc))
            raise
        sha, png = self.cache.store_image(image, candidate.location)
        return Prepared(candidate, png, sha, image.width(), image.height())
