"""Comparaison de textes, indépendante de la base."""
from __future__ import annotations

import unicodedata


def fold(text: object) -> str:
    """Forme de comparaison : sans accents, insensible à la casse."""
    if text is None:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text))
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()
