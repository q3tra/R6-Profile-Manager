"""Import et mise à jour du catalogue à partir d'un fichier JSON de données.

Principes :
- le fichier ne contient que des données : il est validé strictement et jamais exécuté ;
- rien n'est supprimé : un opérateur ou une arme absents du nouveau catalogue sont *retirés*
  (désactivés), les presets qui les utilisent restent valides ;
- l'aperçu exécute exactement les mêmes opérations que l'import, dans une transaction annulée ;
- un fichier peut être scellé (bloc « integrity », SHA-256 du contenu canonique) : s'il l'est, toute
  modification ultérieure le fait refuser. Une empreinte prouve l'intégrité, pas l'auteur : n'importe
  qui peut sceller un fichier (ce n'est pas une signature).
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

from ..domain.errors import DomainError
from ..domain.models import ATTACHMENT_CATEGORIES, SIDES, SLOTS, CatalogInfo, CatalogSource
from ..domain.validation import ATTACHMENT_MAX
from ..infra.db import Database, fold
from ..infra.diagnostics import measured
from ..repositories.attachment_repo import AttachmentRepository
from ..repositories.catalog_repo import CatalogRepository
from .preset_service import utc_now

log = logging.getLogger(__name__)

FORMAT_ID = "r6pm-catalog"
SCHEMA_VERSION = 2          # 2 : listes d'accessoires facultatives par opérateur + arme
SUPPORTED_SCHEMAS = (1, 2)
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_OPERATORS = 500
MAX_WEAPONS_PER_OPERATOR = 20
MAX_ATTACHMENTS_PER_CATEGORY = 40
STATUSES = ("demo", "to_verify", "verified")
_VERSION = re.compile(r"^\d{4}\.\d{1,2}\.\d{1,2}(?:\.\d{1,3})?$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
INTEGRITY_KEY = "integrity"


class CatalogError(DomainError):
    pass


@dataclass(frozen=True)
class CatalogWeaponEntry:
    name: str
    slot: str
    status: str
    attachments: tuple[tuple[str, str], ...] = ()   # (catégorie, nom)
    attachments_status: str | None = None           # statut propre aux accessoires ; sinon celui de l'association


@dataclass(frozen=True)
class CatalogOperatorEntry:
    name: str
    side: str
    status: str
    verified_at: str | None
    sources: tuple[CatalogSource, ...]
    weapons: tuple[CatalogWeaponEntry, ...]


@dataclass(frozen=True)
class CatalogFile:
    catalog_version: str
    generated_at: str
    description: str
    sources: tuple[CatalogSource, ...]
    operators: tuple[CatalogOperatorEntry, ...]
    sealed: bool = False        # empreinte de contenu présente et vérifiée
    file_sha256: str = ""       # empreinte du fichier lu, à comparer avec celle publiée par la source


@dataclass
class CatalogDiff:
    current_version: str | None
    new_version: str
    added_operators: list[str] = field(default_factory=list)
    updated_operators: list[str] = field(default_factory=list)
    reactivated_operators: list[str] = field(default_factory=list)
    retired_operators: list[str] = field(default_factory=list)
    added_weapons: list[str] = field(default_factory=list)
    retired_links: list[str] = field(default_factory=list)
    attachment_changes: list[str] = field(default_factory=list)   # "Op : Arme" dont la liste sourcée change
    newly_affected_presets: int = 0
    sealed: bool = False
    file_sha256: str = ""

    @property
    def has_changes(self) -> bool:
        return any((self.added_operators, self.updated_operators, self.reactivated_operators,
                    self.retired_operators, self.added_weapons, self.retired_links, self.attachment_changes))

    @property
    def is_downgrade(self) -> bool:
        return self.current_version is not None and version_tuple(self.new_version) < version_tuple(
            self.current_version)


def version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


# --- Lecture et validation du fichier ---------------------------------------------------------

def _str(data: dict, key: str, where: str, max_len: int = 120, required: bool = True) -> str:
    value = data.get(key)
    if value is None and not required:
        return ""
    if not isinstance(value, str) or (required and not value.strip()) or len(value) > max_len:
        raise CatalogError(f"{where} : champ « {key} » invalide.")
    return value.strip()


def _url(data: dict, where: str) -> str:
    url = _str(data, "url", where, max_len=300)
    if not url.startswith("https://"):
        raise CatalogError(f"{where} : l'URL de source doit commencer par https://")
    return url


def _sources(items: object, where: str) -> tuple[CatalogSource, ...]:
    if not isinstance(items, list) or not items:
        raise CatalogError(f"{where} : au moins une source est obligatoire.")
    out = []
    for i, s in enumerate(items, start=1):
        if not isinstance(s, dict):
            raise CatalogError(f"{where}, source {i} : objet attendu.")
        out.append(CatalogSource(_str(s, "name", f"{where}, source {i}"), _url(s, f"{where}, source {i}"),
                                 _str(s, "role", where, required=False),
                                 _str(s, "retrieved_at", where, required=False)))
    return tuple(out)


def _attachments(value: object, where: str, schema: int) -> tuple[tuple[str, str], ...]:
    if value is None:
        return ()
    if schema < 2:
        raise CatalogError(f"{where} : les accessoires demandent un catalogue au schéma 2.")
    if not isinstance(value, dict) or not set(value) <= set(ATTACHMENT_CATEGORIES):
        raise CatalogError(f"{where} : « attachments » doit associer {', '.join(ATTACHMENT_CATEGORIES)} "
                           "à des listes de noms.")
    out = []
    for category in ATTACHMENT_CATEGORIES:
        names = value.get(category, [])
        if not isinstance(names, list) or len(names) > MAX_ATTACHMENTS_PER_CATEGORY:
            raise CatalogError(f"{where}, {category} : liste de noms invalide.")
        seen: set[str] = set()
        for name in names:
            if not isinstance(name, str) or not name.strip() or len(name) > ATTACHMENT_MAX:
                raise CatalogError(f"{where}, {category} : nom d'accessoire invalide.")
            if fold(name) in seen:
                raise CatalogError(f"{where}, {category} : « {name} » présent plusieurs fois.")
            seen.add(fold(name))
            out.append((category, name.strip()))
    return tuple(out)


def content_digest(payload: dict) -> str:
    """Empreinte SHA-256 du contenu en forme canonique (clés triées, sans espaces), hors bloc « integrity »."""
    body = {k: v for k, v in payload.items() if k != INTEGRITY_KEY}
    canonical = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def seal(payload: dict) -> dict:
    """Copie du catalogue avec son empreinte de contenu (voir tools/seal_catalog.py)."""
    body = {k: v for k, v in payload.items() if k != INTEGRITY_KEY}
    return {**body, INTEGRITY_KEY: {"algorithm": "sha256", "content": content_digest(body)}}


def _check_integrity(payload: dict) -> bool:
    """True si le fichier est scellé et intact, False s'il n'est pas scellé ; refus s'il a été modifié."""
    block = payload.get(INTEGRITY_KEY)
    if block is None:
        return False
    if (not isinstance(block, dict) or block.get("algorithm") != "sha256"
            or not isinstance(block.get("content"), str) or not _DIGEST.match(block["content"])):
        raise CatalogError("Catalogue : bloc « integrity » invalide (empreinte SHA-256 attendue).")
    if block["content"] != content_digest(payload):
        raise CatalogError("Empreinte incorrecte : le contenu du catalogue a été modifié depuis son scellement, "
                           "ou le fichier est endommagé. Rien n'a été importé.")
    return True


def parse_catalog(payload: object) -> CatalogFile:
    if not isinstance(payload, dict):
        raise CatalogError("Structure inattendue : un objet JSON est attendu à la racine.")
    if payload.get("format") != FORMAT_ID:
        raise CatalogError("Ce fichier n'est pas un catalogue R6 Profile Manager.")
    sealed = _check_integrity(payload)   # avant toute autre lecture : un fichier modifié est refusé d'emblée
    schema = payload.get("schema_version")
    if isinstance(schema, bool) or schema not in SUPPORTED_SCHEMAS:
        raise CatalogError(f"Version de schéma de catalogue non prise en charge : {schema!r}.")
    version = _str(payload, "catalog_version", "Catalogue", max_len=20)
    if not _VERSION.match(version):
        raise CatalogError("Catalogue : « catalog_version » doit être de la forme AAAA.M.J.")
    generated = _str(payload, "generated_at", "Catalogue", max_len=10)
    if not _DATE.match(generated):
        raise CatalogError("Catalogue : « generated_at » doit être une date AAAA-MM-JJ.")
    operators = payload.get("operators")
    if not isinstance(operators, list) or not operators:
        raise CatalogError("Catalogue : la liste « operators » est vide ou absente.")
    if len(operators) > MAX_OPERATORS:
        raise CatalogError(f"Catalogue : trop d'opérateurs ({len(operators)}, maximum {MAX_OPERATORS}).")

    seen_ops: set[str] = set()
    weapon_slots: dict[str, str] = {}
    entries = []
    for i, op in enumerate(operators, start=1):
        if not isinstance(op, dict):
            raise CatalogError(f"Opérateur {i} : objet attendu.")
        name = _str(op, "name", f"Opérateur {i}", max_len=60)
        where = f"Opérateur {name}"
        if fold(name) in seen_ops:
            raise CatalogError(f"{where} : présent plusieurs fois.")
        seen_ops.add(fold(name))
        side = _str(op, "side", where)
        status = _str(op, "status", where)
        if side not in SIDES or status not in STATUSES:
            raise CatalogError(f"{where} : côté ou statut inconnu.")
        verified_at = _str(op, "verified_at", where, required=False) or None
        if verified_at and not _DATE.match(verified_at):
            raise CatalogError(f"{where} : « verified_at » doit être une date AAAA-MM-JJ.")
        weapons = op.get("weapons")
        if not isinstance(weapons, list) or len(weapons) > MAX_WEAPONS_PER_OPERATOR:
            raise CatalogError(f"{where} : liste d'armes invalide.")
        parsed = []
        for j, w in enumerate(weapons, start=1):
            if not isinstance(w, dict):
                raise CatalogError(f"{where}, arme {j} : objet attendu.")
            w_name = _str(w, "name", f"{where}, arme {j}", max_len=60)
            slot, w_status = _str(w, "slot", where), _str(w, "status", where)
            if slot not in SLOTS or w_status not in STATUSES:
                raise CatalogError(f"{where}, arme {w_name} : emplacement ou statut inconnu.")
            if weapon_slots.setdefault(fold(w_name), slot) != slot:
                raise CatalogError(f"Arme {w_name} : déclarée à la fois principale et secondaire.")
            a_status = _str(w, "attachments_status", where, required=False) or None
            if a_status is not None and (a_status not in STATUSES or schema < 2):
                raise CatalogError(f"{where}, arme {w_name} : « attachments_status » invalide.")
            parsed.append(CatalogWeaponEntry(w_name, slot, w_status,
                                             _attachments(w.get("attachments"), f"{where}, arme {w_name}", schema),
                                             a_status))
        entries.append(CatalogOperatorEntry(name, side, status, verified_at,
                                            _sources(op.get("sources"), where), tuple(parsed)))
    return CatalogFile(version, generated, _str(payload, "description", "Catalogue", 500, required=False),
                       _sources(payload.get("sources"), "Catalogue"), tuple(entries), sealed=sealed)


def load_catalog_file(path: Path | str) -> CatalogFile:
    path = Path(path)
    try:
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            raise CatalogError(f"Fichier trop volumineux ({size // 1024} Ko, maximum {MAX_FILE_BYTES // 1024} Ko).")
        raw = path.read_bytes()
        text = raw.decode("utf-8-sig")
    except OSError as exc:
        raise CatalogError(f"Lecture impossible : {exc.strerror or exc}") from exc
    except UnicodeDecodeError:
        raise CatalogError("Le fichier n'est pas encodé en UTF-8.") from None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CatalogError(f"JSON invalide (ligne {exc.lineno}, colonne {exc.colno}).") from None
    return replace(parse_catalog(payload), file_sha256=hashlib.sha256(raw).hexdigest())


# --- Application -------------------------------------------------------------------------------

_RANK = {"demo": 0, "to_verify": 1, "verified": 2}


def _apply(conn: sqlite3.Connection, catalog: CatalogFile, now: str) -> CatalogDiff:
    repo = CatalogRepository(conn)
    attachments = AttachmentRepository(conn)
    current = repo.info()
    diff = CatalogDiff(current.catalog_version if current else None, catalog.catalog_version)
    affected_before = repo.count_presets_on_retired_items()

    # Statut global d'une arme : le meilleur de ses liens.
    weapon_status: dict[tuple[str, str], str] = {}
    for op in catalog.operators:
        for w in op.weapons:
            key = (fold(w.name), w.slot)
            previous = weapon_status.get(key)
            if previous is None or _RANK[w.status] > _RANK[previous]:
                weapon_status[key] = w.status

    weapon_ids: dict[tuple[str, str], int] = {}
    for op in catalog.operators:
        for w in op.weapons:
            key = (fold(w.name), w.slot)
            if key in weapon_ids:
                continue
            existing = repo.find_weapon(w.name, w.slot)
            if existing is None:
                weapon_ids[key] = repo.insert_weapon(w.name, w.slot, weapon_status[key])
                diff.added_weapons.append(w.name)
            else:
                repo.update_weapon(existing.id, w.name, weapon_status[key])
                weapon_ids[key] = existing.id

    seen: set[int] = set()
    for op in catalog.operators:
        existing = repo.find_operator(op.name)
        if existing is None:
            op_id = repo.insert_operator(op.name, op.side, op.status, op.verified_at)
            diff.added_operators.append(op.name)
            changed = False
        else:
            op_id = existing.id
            changed = (existing.name, existing.side, existing.data_status) != (op.name, op.side, op.status)
            repo.update_operator(op_id, op.name, op.side, op.status, op.verified_at)
            if not existing.is_active:
                diff.reactivated_operators.append(op.name)
        seen.add(op_id)
        repo.replace_operator_sources(op_id, list(op.sources))

        links = repo.links_of(op_id)
        wanted = {weapon_ids[(fold(w.name), w.slot)]: w for w in op.weapons}
        for weapon_id, w in wanted.items():
            if links.get(weapon_id) != (True, w.status):
                changed = True
            repo.set_link(op_id, weapon_id, True, w.status)
            before = attachments.catalog_names(op_id, weapon_id)
            if before != {(cat, fold(name)) for cat, name in w.attachments}:
                diff.attachment_changes.append(f"{op.name} : {w.name}")
            attachments.replace_catalog(op_id, weapon_id, list(w.attachments), w.attachments_status or w.status, now)
        for weapon_id, (active, _) in links.items():
            if active and weapon_id not in wanted:
                repo.deactivate_link(op_id, weapon_id)
                weapon = repo.get_weapon(weapon_id)
                diff.retired_links.append(f"{op.name} : {weapon.name if weapon else weapon_id}")
                changed = True
        if existing is not None and existing.is_active and changed:
            diff.updated_operators.append(op.name)

    for operator in repo.list_operators(include_inactive=True):
        if operator.id not in seen and operator.is_active:
            repo.deactivate_operator(operator.id)
            diff.retired_operators.append(operator.name)

    repo.refresh_weapon_activity()
    repo.save_info(CatalogInfo(catalog.catalog_version, catalog.generated_at, now, catalog.description,
                               catalog.sources))
    diff.newly_affected_presets = max(0, repo.count_presets_on_retired_items() - affected_before)
    return diff


class CatalogImportService:
    def __init__(self, db: Database, clock: Callable[[], str] = utc_now,
                 on_change: Callable[[], None] | None = None) -> None:
        self.db = db
        self.clock = clock
        self.on_change = on_change   # appelé après chaque écriture : invalide le cache du catalogue

    def installed_version(self) -> str | None:
        with self.db.connection() as conn:
            info = CatalogRepository(conn).info()
        return info.catalog_version if info else None

    def preview(self, catalog: CatalogFile) -> CatalogDiff:
        with self.db.dry_run() as conn:
            diff = _apply(conn, catalog, self.clock())
        diff.sealed, diff.file_sha256 = catalog.sealed, catalog.file_sha256
        return diff

    @measured("catalogue.application")
    def apply(self, catalog: CatalogFile) -> CatalogDiff:
        try:
            with self.db.connection() as conn:
                diff = _apply(conn, catalog, self.clock())
            log.info("Catalogue %s appliqué : %s opérateur(s) ajouté(s), %s mis à jour, %s retiré(s), "
                     "%s arme(s) ajoutée(s)", catalog.catalog_version, len(diff.added_operators),
                     len(diff.updated_operators), len(diff.retired_operators), len(diff.added_weapons))
            return diff
        except Exception:
            log.exception("Échec de l'application du catalogue %s : aucune modification", catalog.catalog_version)
            raise
        finally:
            if self.on_change:   # même en cas d'échec : le cache ne doit jamais survivre à une écriture
                self.on_change()

    def ensure_bundled(self, path: Path) -> CatalogDiff | None:
        """Installe le catalogue livré avec l'application s'il est plus récent que celui de la base."""
        catalog = load_catalog_file(path)
        installed = self.installed_version()
        if installed is not None and version_tuple(installed) >= version_tuple(catalog.catalog_version):
            return None
        return self.apply(catalog)
