"""Affichage des images : vignettes (cache disque + mémoire) et monogramme par défaut."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap

from ..services.image_service import ImageService

IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.webp)"
IMAGE_HINT = ("Tes propres images uniquement (PNG, JPEG ou WebP, 5 Mo maximum). Elles sont converties et "
              "restent sur ce PC ; aucune illustration n'est fournie avec l'application.")
MAX_CACHED = 512

_monograms: dict[tuple[str, int], QPixmap] = {}


def initials(text: str) -> str:
    words = [w for w in text.replace("-", " ").replace("_", " ").split() if w[:1].isalnum()]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def monogram(text: str, size: int) -> QPixmap:
    key = (initials(text), size)
    if key not in _monograms:
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(1, 1, size - 2, size - 2)
        painter.setPen(QPen(QColor("#3d7bff"), max(1.0, size / 40)))
        painter.setBrush(QColor("#16233b"))
        painter.drawRoundedRect(rect, size * 0.22, size * 0.22)
        font = QFont()
        font.setBold(True)
        font.setPixelSize(max(8, int(size * 0.38)))
        painter.setFont(font)
        painter.setPen(QColor("#dce8ff"))
        painter.drawText(rect, Qt.AlignCenter, key[0])
        painter.end()
        _monograms[key] = pixmap
    return _monograms[key]


LIGHT_BACKDROP = QColor("#e4eaf4")
DARK_BACKDROP = QColor("#16233b")


def is_dark_artwork(pixmap: QPixmap) -> bool:
    """Vrai si les pixels visibles sont surtout sombres (silhouette noire sur fond transparent)."""
    probe = pixmap.toImage().scaled(32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    total = weight = 0.0
    for y in range(probe.height()):
        for x in range(probe.width()):
            color = probe.pixelColor(x, y)
            alpha = color.alphaF()
            total += alpha * color.lightnessF()
            weight += alpha
    return weight > 0 and total / weight < 0.45


def on_backdrop(pixmap: QPixmap, width: int, height: int) -> QPixmap:
    """Image posée sur un fond arrondi qui la fait ressortir, proportions gardées, sans retouche de l'image.

    Les visuels d'armes de r6-loadout-db sont des silhouettes noires (armes) ou blanches (boucliers) sur
    fond transparent : fond clair pour les premières, sombre pour les secondes."""
    tile = QPixmap(width, height)
    tile.fill(Qt.transparent)
    painter = QPainter(tile)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.setPen(Qt.NoPen)
    painter.setBrush(LIGHT_BACKDROP if is_dark_artwork(pixmap) else DARK_BACKDROP)
    radius = min(width, height) * 0.18
    painter.drawRoundedRect(QRectF(0, 0, width, height), radius, radius)
    pad = max(2, min(width, height) // 10)
    fitted = pixmap.scaled(width - 2 * pad, height - 2 * pad, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    painter.drawPixmap((width - fitted.width()) // 2, (height - fitted.height()) // 2, fitted)
    painter.end()
    return tile


class Pictures:
    """Vignettes chargées à la demande (Q1). Le cache est sûr : une empreinte désigne toujours le même contenu."""

    def __init__(self, images: ImageService) -> None:
        self.images = images
        self._cache: dict[tuple[str, int], QPixmap] = {}

    def pixmap(self, sha: str | None, size: int) -> QPixmap | None:
        if not sha:
            return None
        key = (sha, size)
        if key not in self._cache:
            path = self.images.thumbnail(sha, size)
            if path is None:
                return None
            pixmap = QPixmap(str(path))
            if pixmap.isNull():
                return None
            if len(self._cache) >= MAX_CACHED:
                self._cache.clear()
            self._cache[key] = pixmap
        return self._cache[key]

    def pixmap_or_monogram(self, sha: str | None, fallback_text: str, size: int) -> QPixmap:
        return self.pixmap(sha, size) or monogram(fallback_text, size)

    def icon(self, sha: str | None, fallback_text: str, size: int) -> QIcon:
        return QIcon(self.pixmap_or_monogram(sha, fallback_text, size))
