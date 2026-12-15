"""Conversion d'une icône SVG téléchargée en image matricielle.

Un SVG est un document XML, pas une image : il peut référencer des fichiers, des entités ou du code.
Seul un sous-ensemble sûr est accepté, puis rendu par Qt SVG (profil « Tiny », sans script) :
- 512 Ko maximum, encodage UTF-8 ;
- aucune déclaration DOCTYPE ni ENTITY (expansion d'entités) ;
- aucun élément <script>, <foreignObject>, <image>, <use> externe, aucune feuille de style importée ;
- les références (href, url(...)) ne peuvent viser que le document lui-même (#identifiant).
Seule exception : une balise <foreignObject .../> vide et autofermante (laissée par Adobe Illustrator
dans les icônes de r6operators 2.12.0) est retirée avant les contrôles ; elle ne contient rien.
Le résultat est ensuite contrôlé comme n'importe quelle image importée.
"""
from __future__ import annotations

import re

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QImage, QPainter

from ..domain.errors import ValidationError

MAX_SVG_BYTES = 512 * 1024
RENDER_SIDE = 512

_FORBIDDEN = re.compile(r"<!DOCTYPE|<!ENTITY|<script|<foreignObject|<image\b|@import|javascript:", re.IGNORECASE)
_HREF = re.compile(r"""(?:xlink:)?href\s*=\s*["']\s*([^"']*)["']""", re.IGNORECASE)
_EMPTY_FOREIGN = re.compile(r"<foreignObject\b[^<>]*/>", re.IGNORECASE)
_URL = re.compile(r"url\(\s*['\"]?\s*([^)'\"]*)", re.IGNORECASE)


def looks_like_svg(data: bytes) -> bool:
    head = data[:2048].lstrip().lower()
    return head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in head)


def check_svg(data: bytes) -> str:
    """Renvoie le texte SVG nettoyé et contrôlé, ou lève ValidationError."""
    if len(data) > MAX_SVG_BYTES:
        raise ValidationError([f"Icône SVG trop lourde (maximum {MAX_SVG_BYTES // 1024} Ko)."])
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValidationError(["Icône SVG illisible (encodage)."]) from None
    if not looks_like_svg(data):
        raise ValidationError(["Ce fichier n'est pas une icône SVG."])
    text = _EMPTY_FOREIGN.sub("", text)
    found = _FORBIDDEN.search(text)
    if found:
        raise ValidationError([f"Icône SVG refusée : contenu non autorisé ({found.group(0)})."])
    for ref in _HREF.findall(text) + _URL.findall(text):
        if ref and not ref.startswith("#"):
            raise ValidationError(["Icône SVG refusée : elle référence un fichier ou une adresse externe."])
    return text


def rasterize(data: bytes, side: int = RENDER_SIDE) -> QImage:
    """SVG contrôlé → image ARGB d'au plus `side` px, proportions gardées, fond transparent."""
    from PySide6.QtSvg import QSvgRenderer   # chargé seulement quand une icône SVG est convertie

    clean = check_svg(data).encode("utf-8")         # c'est le texte contrôlé qui est rendu
    renderer = QSvgRenderer(QByteArray(clean))
    if not renderer.isValid():
        raise ValidationError(["Icône SVG illisible ou endommagée."])
    size = renderer.defaultSize()
    if not size.isValid() or size.isEmpty():
        size = QSize(side, side)
    target = size.scaled(side, side, Qt.KeepAspectRatio)
    image = QImage(target, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    renderer.render(painter, QRectF(0, 0, target.width(), target.height()))
    painter.end()
    return image.convertToFormat(QImage.Format_ARGB32)
