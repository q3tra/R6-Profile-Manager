"""Sources d'images pour le remplissage automatique du catalogue.

Une source n'est retenue que si sa licence permet l'usage. Vérifié le 2026-12-15 :
- r6operators (marcopixel) et sa suite maintenue @zerobertoo/r6operators : icônes d'opérateurs
  vectorielles, licence MIT, servies par le CDN jsDelivr depuis le registre npm ;
- visuels d'armes du dépôt communautaire r6-loadout-db (Bmat9000), choisi par l'utilisateur : code et
  données sous MIT, mais les images sont des visuels du jeu (propriété d'Ubisoft) sans licence de
  réutilisation. Elles ne sont jamais livrées avec l'application : téléchargées à la demande, pour un
  usage personnel, dans le dossier de données de l'utilisateur. Correspondance par identifiant, recoupée
  par les équipements (app/resources/image_sources/r6_loadout_db.json, tools/map_r6_loadout_db.py) ;
- dossier local : images de l'utilisateur, associées automatiquement par leur nom de fichier.
Versions de paquet figées : une même adresse donne toujours le même fichier.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

RASTER_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
MAX_FOLDER_FILES = 5000
_SPECIAL = str.maketrans({"ø": "o", "Ø": "o", "æ": "ae", "Æ": "ae", "œ": "oe", "Œ": "oe", "ß": "ss"})


def _ascii(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.translate(_SPECIAL))
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def operator_slug(name: str) -> str:
    """« Nøkk » → nokk, « Solid Snake » → solid_snake, « Skopós » → skopos (identifiants r6operators)."""
    text = re.sub(r"[\s\-]+", "_", _ascii(name).strip())
    return re.sub(r"[^a-z0-9_]", "", text)


def match_key(name: str) -> str:
    """Clé de rapprochement des noms de fichiers : « L85A2 », « l85a2.png », « L-85 A2 » → l85a2."""
    return re.sub(r"[^a-z0-9]", "", _ascii(name))


@dataclass(frozen=True)
class Candidate:
    source_id: str
    source_name: str
    location: str          # adresse https://… ou chemin de fichier local
    label: str             # ce que l'utilisateur voit sous l'aperçu
    license: str
    remote: bool


class R6OperatorsSource:
    id = "r6operators"
    name = "r6operators (icônes d'opérateurs)"
    license = "MIT"
    homepage = "https://github.com/marcopixel/r6operators"
    host = "cdn.jsdelivr.net"
    kinds = ("operator",)
    PACKAGES = (
        ("@zerobertoo/r6operators", "2.0.0", "suite maintenue"),
        ("r6operators", "2.12.0", "projet d'origine"),
    )
    URL = "https://cdn.jsdelivr.net/npm/{package}@{version}/dist/icons/{slug}.svg"
    MAX_BYTES = 512 * 1024

    def candidates(self, kind: str, name: str) -> list[Candidate]:
        if kind not in self.kinds:
            return []
        slug = operator_slug(name)
        if not slug:
            return []
        return [Candidate(self.id, self.name, self.URL.format(package=p, version=v, slug=slug),
                          f"{p} {v} ({why})", self.license, True) for p, v, why in self.PACKAGES]


MAPPINGS_DIR = Path(__file__).resolve().parents[1] / "resources" / "image_sources"
_SAFE_ASSET = re.compile(r"^assets/weapons/(primary|secondary)/[A-Za-z0-9 ._\-]+\.(png|webp|jpe?g)$")


class R6LoadoutDbSource:
    """Visuels d'armes de r6-loadout-db, au commit figé dans la table de correspondance."""
    id = "r6-loadout-db"
    name = "r6-loadout-db (visuels d'armes)"
    license = "code MIT ; images : visuels du jeu, propriété d'Ubisoft, usage personnel"
    homepage = "https://github.com/Bmat9000/r6-loadout-db"
    host = "cdn.jsdelivr.net"
    kinds = ("weapon",)
    MAX_BYTES = 2 * 1024 * 1024
    MAX_INDEX_BYTES = 1024 * 1024

    def __init__(self, mapping_file: Path | None = None) -> None:
        self.mapping = json.loads((mapping_file or MAPPINGS_DIR / "r6_loadout_db.json").read_text(encoding="utf-8"))
        self.commit = self.mapping["commit"]
        if not re.fullmatch(r"[0-9a-f]{40}", self.commit):
            raise ValueError("commit r6-loadout-db invalide dans la table de correspondance")
        self.base = f"https://cdn.jsdelivr.net/gh/Bmat9000/r6-loadout-db@{self.commit}/"
        self.index: dict[str, str] | None = None     # identifiant → chemin de l'image, lu dans data/weapons.json

    @property
    def index_url(self) -> str:
        return self.base + "data/weapons.json"

    def load(self, fetch: Callable[[str, int], bytes]) -> None:
        """Lit data/weapons.json du dépôt (au commit figé) : c'est lui qui donne l'image de chaque identifiant."""
        try:
            entries = json.loads(fetch(self.index_url, self.MAX_INDEX_BYTES).decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ValueError(f"data/weapons.json illisible : {exc}") from None
        if not isinstance(entries, list):
            raise ValueError("data/weapons.json : liste d'armes attendue")
        index = {}
        for entry in entries:
            if (isinstance(entry, dict) and isinstance(entry.get("id"), str) and isinstance(entry.get("image"), str)
                    and _SAFE_ASSET.match(entry["image"]) and ".." not in entry["image"]):
                index[entry["id"]] = entry["image"]
        self.index = index

    def why_missing(self, kind: str, name: str) -> str | None:
        if kind not in self.kinds:
            return None
        if name in self.mapping.get("missing", {}):
            return self.mapping["missing"][name]
        known = self.mapping["weapons"].get(name)
        if known is None:
            return "arme absente de la table de correspondance r6-loadout-db"
        if self.index is not None and known["id"] not in self.index:
            return f"identifiant « {known['id']} » absent de data/weapons.json"
        return None

    def candidates(self, kind: str, name: str) -> list[Candidate]:
        if kind not in self.kinds or self.index is None:
            return []
        known = self.mapping["weapons"].get(name)
        if known is None or known["id"] not in self.index:
            return []
        url = self.base + self.index[known["id"]].replace(" ", "%20")   # seuls caractères admis : voir _SAFE_ASSET
        return [Candidate(self.id, self.name, url, f"r6-loadout-db, identifiant « {known['id']} »",
                          self.license, True)]


class R6DataAttachmentSource:
    """Icônes d'accessoires de R6Data (danielwerg/r6data), au commit figé dans la table d'icônes.

    La clé d'un accessoire est « catégorie|nom » (ex. « optic|Red Dot A »), le nom étant celui du catalogue,
    issu du même relevé R6Data : la correspondance est exacte, sans rapprochement de noms."""
    id = "r6data"
    name = "R6Data (icônes d'accessoires)"
    license = "code MIT ; icônes : visuels du jeu, propriété d'Ubisoft, usage personnel"
    homepage = "https://github.com/danielwerg/r6data"
    host = "cdn.jsdelivr.net"
    kinds = ("attachment",)

    def __init__(self, table_file: Path | None = None) -> None:
        self.table = json.loads((table_file or MAPPINGS_DIR / "r6data_attachments.json").read_text(encoding="utf-8"))
        commit = self.table["commit"]
        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise ValueError("commit R6Data invalide dans la table d'icônes")
        self.base = f"https://cdn.jsdelivr.net/gh/danielwerg/r6data@{commit}/"
        self.icons = {key: path for key, path in self.table["icons"].items() if _SAFE_ICON.match(path)}

    def why_missing(self, kind: str, key: str) -> str | None:
        if kind not in self.kinds or key in self.icons:
            return None
        return "accessoire absent de R6Data (nom saisi à la main, ou plus récent que la source)"

    def candidates(self, kind: str, key: str) -> list[Candidate]:
        if kind not in self.kinds or key not in self.icons:
            return []
        return [Candidate(self.id, self.name, self.base + self.icons[key], f"R6Data, {self.icons[key].rsplit('/', 1)[-1]}",
                          self.license, True)]


_SAFE_ICON = re.compile(r"^src/assets/attachments/(sights|barrels|grips|under_barrels)/pngs/[a-z0-9_.\-]+\.png$")


class LocalFolderSource:
    """Images déjà présentes sur le disque de l'utilisateur, rapprochées par leur nom de fichier."""
    id = "dossier"
    license = "images de l'utilisateur"
    kinds = ("operator", "weapon")

    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self.name = f"dossier « {self.folder.name or self.folder} »"
        self._index: dict[str, list[Path]] | None = None

    def index(self) -> dict[str, list[Path]]:
        if self._index is None:
            found: dict[str, list[Path]] = {}
            count = 0
            for path in sorted(self.folder.rglob("*")) if self.folder.is_dir() else []:
                if count >= MAX_FOLDER_FILES:
                    break
                if path.is_file() and path.suffix.lower() in RASTER_SUFFIXES:
                    count += 1
                    found.setdefault(match_key(path.stem), []).append(path)
            self._index = found
        return self._index

    def candidates(self, kind: str, name: str) -> list[Candidate]:
        if kind not in self.kinds:
            return []
        return [Candidate(self.id, self.name, str(p), p.name, self.license, False)
                for p in self.index().get(match_key(name), [])]
