"""Historique des presets : instantanés, comparaison champ par champ.

Un instantané contient le *contenu* d'un preset (ce que l'éditeur modifie). Le favori est un
classement et la corbeille un état : ni l'un ni l'autre ne crée de révision.
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import Preset, PresetDraft

REVISION_REASONS = {
    "baseline": "État avant le premier historique",
    "create": "Création",
    "update": "Modification",
    "duplicate": "Copie d'un autre preset",
    "import": "Import",
    "replace": "Remplacé par un import",
    "restore": "Restauration d'une version",
}

# (clé de l'instantané, libellé) dans l'ordre de l'éditeur.
SNAPSHOT_FIELDS = (
    ("name", "Nom"), ("operator_name", "Opérateur"), ("weapon_name", "Arme"), ("optic", "Optique"),
    ("barrel", "Canon"), ("grip", "Poignée"), ("underbarrel", "Sous le canon"), ("tags", "Étiquettes"),
    ("notes", "Notes"),
)


@dataclass(frozen=True)
class Revision:
    id: int
    preset_id: int
    revision: int
    reason: str
    created_at: str
    snapshot: dict

    @property
    def reason_label(self) -> str:
        return REVISION_REASONS.get(self.reason, self.reason)


@dataclass(frozen=True)
class FieldChange:
    label: str
    before: str
    after: str


def snapshot_of(preset: Preset) -> dict:
    return {
        "name": preset.name,
        "operator_id": preset.operator_id, "operator_name": preset.operator_name,
        "weapon_id": preset.weapon_id, "weapon_name": preset.weapon_name,
        "optic": preset.optic, "barrel": preset.barrel, "grip": preset.grip, "underbarrel": preset.underbarrel,
        "notes": preset.notes, "tags": list(preset.tags),
    }


def draft_from_snapshot(snapshot: dict) -> PresetDraft:
    return PresetDraft(
        name=snapshot.get("name", ""), operator_id=snapshot.get("operator_id"),
        weapon_id=snapshot.get("weapon_id"), optic=snapshot.get("optic", ""), barrel=snapshot.get("barrel", ""),
        grip=snapshot.get("grip", ""), notes=snapshot.get("notes", ""),
        underbarrel=snapshot.get("underbarrel", ""), tags=tuple(snapshot.get("tags", ())),
    )


def _display(key: str, snapshot: dict) -> str:
    value = snapshot.get(key)
    if key == "tags":
        return ", ".join(value or ())
    return "" if value is None else str(value)


def same_content(a: dict, b: dict) -> bool:
    """Deux versions identiques ? Comparées par identifiants : un nom d'arme corrigé n'est pas un changement."""
    ignored = ("operator_name", "weapon_name")
    return {k: v for k, v in a.items() if k not in ignored} == {k: v for k, v in b.items() if k not in ignored}


def changes(before: dict, after: dict) -> list[FieldChange]:
    out = []
    for key, label in SNAPSHOT_FIELDS:
        old, new = _display(key, before), _display(key, after)
        if old != new:
            out.append(FieldChange(label, old, new))
    return out
