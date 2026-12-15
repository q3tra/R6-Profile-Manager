"""Stockage local des images fournies par l'utilisateur.

Règles de sécurité :
- le format est déterminé par la signature du contenu, jamais par l'extension ; seuls PNG, JPEG et WebP
  sont acceptés (Qt sait aussi lire SVG, PDF, TIFF… : ils sont refusés d'office, l'autodétection est coupée) ;
- 5 Mo maximum ; dimensions lues AVANT le décodage pour refuser les images démesurées ;
- l'image est décodée puis réencodée en PNG : métadonnées (EXIF, position GPS…) et contenu caché éliminés ;
- le fichier stocké est nommé par l'empreinte SHA-256 du PNG produit : deux imports identiques n'en font qu'un ;
- écriture sous un nom temporaire puis renommage : jamais de fichier partiel.
Rien n'est envoyé sur le réseau.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt
from PySide6.QtGui import QImage, QImageReader

from ..domain.errors import ValidationError
from .diagnostics import measured

log = logging.getLogger(__name__)

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_SOURCE_SIDE = 8192          # au-delà : refusé avant décodage
MAX_SOURCE_PIXELS = 40_000_000
MAX_STORED_SIDE = 2048          # au-delà : réduit à l'import
THUMB_SIZES = (40, 96, 160)

_SHA = re.compile(r"^[0-9a-f]{64}$")
_STORED = re.compile(r"^([0-9a-f]{64})\.png$")
_THUMB = re.compile(r"^([0-9a-f]{64})-(\d+)\.png$")


def sniff_format(head: bytes) -> str | None:
    """Format d'après la signature du fichier (PNG, JPEG ou WebP), sinon None."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


@dataclass
class ThumbStats:
    hits: int = 0
    misses: int = 0


@dataclass
class SweepReport:
    removed: list[Path] = field(default_factory=list)


def _pixels_only(image: QImage) -> QImage:
    """Nouvelle image construite à partir des seuls pixels. QImage garde sinon les textes du fichier
    d'origine (commentaire, auteur, lieu…) et les réécrit dans le PNG."""
    fmt = QImage.Format_ARGB32 if image.hasAlphaChannel() else QImage.Format_RGB32
    source = image.convertToFormat(fmt)
    return QImage(source.constBits(), source.width(), source.height(), source.bytesPerLine(), fmt).copy()


def _encode_png(image: QImage) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise ValidationError(["L'image n'a pas pu être convertie."])
    buffer.close()
    return bytes(data)


def decode_checked(raw: bytes) -> QImage:
    """Mêmes contrôles que l'import (taille, signature, dimensions, intégrité), sur des octets en mémoire.
    Utilisable hors du fil principal (QImage seulement, jamais QPixmap)."""
    if len(raw) > MAX_FILE_BYTES:
        raise ValidationError(["Image trop lourde : 5 Mo maximum."])
    fmt = sniff_format(raw[:16])
    if fmt is None:
        raise ValidationError(["Ce fichier n'est pas une image PNG, JPEG ou WebP."])
    return ImageStore._decode(raw, fmt)


def encode_png(image: QImage) -> bytes:
    return _encode_png(image)


def _write_atomic(target: Path, payload: bytes) -> None:
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.write_bytes(payload)
    os.replace(tmp, target)


class ImageStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.thumbs_dir = self.root / "thumbs"
        self.stats = ThumbStats()

    # --- Import ------------------------------------------------------------------------------

    @measured("images.import")
    def ingest(self, source: str | Path) -> str:
        """Vérifie, réencode et stocke une image. Renvoie son empreinte SHA-256."""
        source = Path(source)
        try:
            if not source.is_file():
                raise ValidationError(["Fichier introuvable."])
            size = source.stat().st_size
            if size > MAX_FILE_BYTES:
                raise ValidationError([f"Image trop lourde ({size / 1048576:.1f} Mo) : 5 Mo maximum."])
            with source.open("rb") as handle:
                raw = handle.read(MAX_FILE_BYTES + 1)
        except OSError as exc:
            raise ValidationError([f"Lecture impossible : {exc.strerror or exc}"]) from exc
        if len(raw) > MAX_FILE_BYTES:
            raise ValidationError(["Image trop lourde : 5 Mo maximum."])
        fmt = sniff_format(raw[:16])
        if fmt is None:
            raise ValidationError(["Ce fichier n'est pas une image PNG, JPEG ou WebP."])
        image = self._decode(raw, fmt)
        payload = _encode_png(image)
        sha = hashlib.sha256(payload).hexdigest()
        target = self.path_for(sha)
        if not target.exists():
            self.root.mkdir(parents=True, exist_ok=True)
            _write_atomic(target, payload)
            log.info("Image importée : %s (%sx%s)", sha[:12], image.width(), image.height())
        return sha

    @staticmethod
    def _decode(raw: bytes, fmt: str) -> QImage:
        data = QByteArray(raw)
        buffer = QBuffer(data)
        buffer.open(QIODevice.ReadOnly)
        reader = QImageReader(buffer, fmt.encode())
        reader.setAutoDetectImageFormat(False)   # jamais de bascule vers un autre décodeur (SVG, PDF…)
        reader.setAutoTransform(True)            # orientation EXIF appliquée avant d'être supprimée
        dims = reader.size()
        if not dims.isValid() or dims.width() <= 0 or dims.height() <= 0:
            raise ValidationError(["Image illisible ou endommagée."])
        if (max(dims.width(), dims.height()) > MAX_SOURCE_SIDE
                or dims.width() * dims.height() > MAX_SOURCE_PIXELS):
            raise ValidationError([f"Image trop grande ({dims.width()}×{dims.height()} px) : "
                                   f"{MAX_SOURCE_SIDE} px de côté maximum."])
        if max(dims.width(), dims.height()) > MAX_STORED_SIDE:
            # Réduite pendant le décodage : l'image pleine taille n'est jamais en mémoire. Une rotation EXIF
            # appliquée ensuite échange largeur et hauteur sans changer le plus grand côté.
            reader.setScaledSize(dims.scaled(MAX_STORED_SIDE, MAX_STORED_SIDE, Qt.KeepAspectRatio))
        image = reader.read()
        if image.isNull():
            raise ValidationError([f"Image illisible ou endommagée ({reader.errorString()})."])
        return _pixels_only(image)

    # --- Lecture -----------------------------------------------------------------------------

    def path_for(self, sha: str) -> Path:
        if not _SHA.match(sha):
            raise ValueError("empreinte invalide")
        return self.root / f"{sha}.png"

    def has(self, sha: str) -> bool:
        return self.path_for(sha).is_file()

    @measured("images.vignette")
    def thumbnail(self, sha: str, size: int) -> Path | None:
        """Vignette carrée au plus `size` px, créée à la première demande puis relue depuis le disque."""
        if size not in THUMB_SIZES:
            raise ValueError(f"taille de vignette non prévue : {size}")
        target = self.thumbs_dir / f"{sha}-{size}.png"
        if target.is_file():
            self.stats.hits += 1
            return target
        self.stats.misses += 1
        original = QImage(str(self.path_for(sha)), "PNG")
        if original.isNull():
            return None
        thumb = original.scaled(QSize(size, size), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        try:
            self.thumbs_dir.mkdir(parents=True, exist_ok=True)
            _write_atomic(target, _encode_png(thumb))
        except (OSError, ValidationError) as exc:
            log.warning("Vignette non enregistrée (%s) : %s", sha[:12], exc)
            return None
        return target

    # --- Nettoyage ---------------------------------------------------------------------------

    def sweep(self, keep: set[str]) -> SweepReport:
        """Supprime les images et vignettes qui ne sont plus utilisées, et les fichiers temporaires.
        Seuls les fichiers au format exact du stockage sont concernés."""
        report = SweepReport()
        for folder, pattern in ((self.root, _STORED), (self.thumbs_dir, _THUMB)):
            if not folder.is_dir():
                continue
            for path in folder.iterdir():
                if not path.is_file():
                    continue
                match = pattern.match(path.name)
                stale_tmp = path.name.startswith(".") and path.name.endswith(".png.tmp")
                if (match and match.group(1) not in keep) or stale_tmp:
                    try:
                        path.unlink()
                        report.removed.append(path)
                    except OSError as exc:
                        log.warning("Suppression impossible : %s (%s)", path, exc)
        if report.removed:
            log.info("%s fichier(s) image inutilisé(s) supprimé(s)", len(report.removed))
        return report
