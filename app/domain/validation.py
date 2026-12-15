"""Règles de validation des saisies (indépendantes de la base)."""
from __future__ import annotations

import re

from .errors import ValidationError
from .models import PresetDraft
from .text import fold

NAME_MAX = 80
ATTACHMENT_MAX = 60
NOTES_MAX = 2000
TAG_MAX = 30
TAGS_MAX = 10

_LINE_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_NOTES_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _single_line(value: object, label: str, max_len: int, errors: list[str], required: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        errors.append(f"{label} : texte attendu.")
        return ""
    text = " ".join(_LINE_CONTROL.sub(" ", value).split())
    if required and not text:
        errors.append(f"{label} : obligatoire.")
    if len(text) > max_len:
        errors.append(f"{label} : {max_len} caractères maximum ({len(text)} saisis).")
    return text


def _notes(value: object, errors: list[str]) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        errors.append("Notes : texte attendu.")
        return ""
    text = _NOTES_CONTROL.sub("", value.replace("\r\n", "\n")).strip()
    if len(text) > NOTES_MAX:
        errors.append(f"Notes : {NOTES_MAX} caractères maximum ({len(text)} saisis).")
    return text


def _reference(value: object, label: str, errors: list[str]) -> int | None:
    if value is None:
        errors.append(f"{label} : sélection obligatoire.")
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        errors.append(f"{label} : identifiant invalide.")
        return None
    return value


def parse_tags(text: str) -> tuple[str, ...]:
    """« rush, Site B ,, rush » -> ("rush", "Site B") : séparées par des virgules, sans doublon."""
    return tuple(part for part in (p.strip() for p in (text or "").split(",")) if part)


def _tags(value: object, errors: list[str]) -> tuple[str, ...]:
    if isinstance(value, str) or not isinstance(value, (tuple, list)):
        errors.append("Étiquettes : liste attendue.")
        return ()
    out: dict[str, str] = {}
    for tag in value:
        text = _single_line(tag, "Étiquette", TAG_MAX, errors)
        if "," in text:
            errors.append(f"Étiquette « {text} » : la virgule est réservée comme séparateur.")
        elif text:
            out.setdefault(fold(text), text)
    if len(out) > TAGS_MAX:
        errors.append(f"Étiquettes : {TAGS_MAX} maximum ({len(out)} saisies).")
    return tuple(sorted(out.values(), key=fold))


def normalize_draft(draft: PresetDraft) -> PresetDraft:
    """Nettoie et valide un brouillon. Lève ValidationError avec tous les problèmes trouvés."""
    errors: list[str] = []
    cleaned = PresetDraft(
        name=_single_line(draft.name, "Nom", NAME_MAX, errors, required=True),
        operator_id=_reference(draft.operator_id, "Opérateur", errors),
        weapon_id=_reference(draft.weapon_id, "Arme", errors),
        optic=_single_line(draft.optic, "Optique", ATTACHMENT_MAX, errors),
        barrel=_single_line(draft.barrel, "Canon", ATTACHMENT_MAX, errors),
        grip=_single_line(draft.grip, "Poignée", ATTACHMENT_MAX, errors),
        notes=_notes(draft.notes, errors),
        underbarrel=_single_line(draft.underbarrel, "Sous le canon", ATTACHMENT_MAX, errors),
        tags=_tags(draft.tags, errors),
    )
    if errors:
        raise ValidationError(errors)
    return cleaned
