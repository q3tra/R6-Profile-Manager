"""Objets métier (sans dépendance Qt ni SQLite)."""
from __future__ import annotations

from dataclasses import dataclass

SIDES = ("Attaque", "Défense")
SLOTS = ("Principale", "Secondaire")
DATA_STATUS_LABELS = {"demo": "Démonstration", "to_verify": "À vérifier", "verified": "Vérifié",
                      "user": "Validé par toi"}
# Catégories d'accessoires : clé technique -> libellé ; même ordre que les champs du preset.
ATTACHMENT_CATEGORIES = {"optic": "Optique", "barrel": "Canon", "grip": "Poignée", "underbarrel": "Sous le canon"}


@dataclass(frozen=True)
class CompatibleAttachment:
    """Accessoire connu pour un couple opérateur + arme, avec son origine."""
    id: int
    category: str
    name: str
    origin: str        # 'catalog' (fichier catalogue sourcé) ou 'user' (validé par l'utilisateur)
    data_status: str   # 'verified' / 'to_verify' / 'demo' pour le catalogue, 'user' sinon


@dataclass(frozen=True)
class Operator:
    id: int
    name: str
    side: str
    is_active: bool = True
    data_status: str = "to_verify"


@dataclass(frozen=True)
class Weapon:
    """Arme. Lue pour un opérateur, data_status et is_active décrivent le lien opérateur-arme."""
    id: int
    name: str
    slot: str
    data_status: str = "to_verify"
    is_active: bool = True


@dataclass(frozen=True)
class CatalogSource:
    name: str
    url: str
    role: str = ""
    retrieved_at: str = ""


@dataclass(frozen=True)
class CatalogInfo:
    catalog_version: str
    generated_at: str
    imported_at: str
    description: str
    sources: tuple[CatalogSource, ...] = ()


@dataclass(frozen=True)
class PresetDraft:
    """Saisie utilisateur d'un preset, avant validation."""
    name: str
    operator_id: int | None
    weapon_id: int | None
    optic: str = ""
    barrel: str = ""
    grip: str = ""
    notes: str = ""
    underbarrel: str = ""
    tags: tuple[str, ...] = ()

    def attachment(self, category: str) -> str:
        return getattr(self, category)


SORT_ORDERS = {"recent": "Plus récents", "name": "Nom", "operator": "Opérateur"}


@dataclass(frozen=True)
class Preset:
    id: int
    uuid: str
    name: str
    operator_id: int | None
    operator_name: str | None
    operator_side: str | None
    weapon_id: int | None
    weapon_name: str | None
    weapon_slot: str | None
    optic: str
    barrel: str
    grip: str
    notes: str
    created_at: str
    updated_at: str
    reference_ok: bool
    underbarrel: str = ""
    is_favorite: bool = False
    tags: tuple[str, ...] = ()
    deleted_at: str | None = None   # dans la corbeille depuis cette date

    def attachment(self, category: str) -> str:
        return getattr(self, category)

    def to_draft(self) -> PresetDraft:
        return PresetDraft(self.name, self.operator_id, self.weapon_id,
                           self.optic, self.barrel, self.grip, self.notes, self.underbarrel, self.tags)


@dataclass(frozen=True)
class PresetFilter:
    text: str = ""
    side: str | None = None
    operator_id: int | None = None
    weapon_id: int | None = None
    attachment: str | None = None   # nom d'accessoire, toutes catégories confondues
    tag: str | None = None
    favorites_only: bool = False
    sort: str = "recent"            # clé de SORT_ORDERS ; n'est pas un filtre

    @property
    def is_active(self) -> bool:
        return bool(self.text.strip() or self.side or self.operator_id or self.weapon_id or self.attachment
                    or self.tag or self.favorites_only)
