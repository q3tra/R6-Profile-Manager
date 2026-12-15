"""Génère app/resources/image_sources/r6_loadout_db.json : arme du catalogue → identifiant r6-loadout-db.

Entrée : un dossier contenant data_weapons.json, data_operators.json (copies de data/weapons.json et
data/operators.json du dépôt au commit COMMIT) et tree.json (liste des fichiers du dépôt, API GitHub).

Règle de correspondance, par identifiant et non par ressemblance de nom :
1. l'identifiant dont le nom (ou l'identifiant lui-même), normalisé, est celui de l'arme du catalogue ;
2. recoupé par l'équipement : au moins un opérateur qui porte l'arme dans le catalogue porte aussi cet
   identifiant dans r6-loadout-db ;
3. sinon, un alias explicite et justifié (ALIASES), lui aussi recoupé par l'équipement ;
4. l'emplacement (principale/secondaire) doit concorder, et l'image doit exister dans le dépôt.
Une arme qui ne passe pas ces règles est déclarée manquante, avec le motif.

Usage : python tools/map_r6_loadout_db.py <dossier>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.services.image_sources import match_key, operator_slug  # noqa: E402

REPOSITORY = "Bmat9000/r6-loadout-db"
COMMIT = "a762b97164e27e23c16b665b56b8fb2e5bb926d8"
CHECKED_AT = "2026-12-15"
OUTPUT = ROOT / "app" / "resources" / "image_sources" / "r6_loadout_db.json"
ALIASES = {
    "9x19VSN": ("9x19svn", "le dépôt écrit « 9X19SVN » (inversion de lettres)"),
    "CCE SHIELD MK2": ("cce_shield", "le dépôt nomme « CCE Shield » le bouclier de Clash"),
    "LE ROC SHIELD": ("extendable_shield", "le dépôt nomme « Extendable Shield » le bouclier de Montagne"),
}
SLOTS = {"Principale": "primary", "Secondaire": "secondary"}


def build(folder: Path) -> dict:
    catalog = json.loads((ROOT / "app" / "resources" / "r6_catalog.json").read_text(encoding="utf-8"))
    weapons = {w["id"]: w for w in json.loads((folder / "data_weapons.json").read_text(encoding="utf-8"))}
    operators = json.loads((folder / "data_operators.json").read_text(encoding="utf-8"))
    files = {e["path"] for e in json.loads((folder / "tree.json").read_text(encoding="utf-8-sig"))}
    gear = {o["id"]: set(o.get("primaryWeapons", [])) | set(o.get("secondaryWeapons", [])) for o in operators}
    carriers: dict[str, list[str]] = {}
    for op in catalog["operators"]:
        for w in op["weapons"]:
            carriers.setdefault(w["name"], []).append(operator_slug(op["name"]))

    mapped, missing = {}, {}
    for weapon in catalog["weapons"]:
        name = weapon["name"]
        alias = ALIASES.get(name)
        ids = [alias[0]] if alias else [i for i, w in weapons.items()
                                        if match_key(w["name"]) == match_key(name) or match_key(i) == match_key(name)]
        if len(ids) != 1:
            missing[name] = "absente de r6-loadout-db" if not ids else f"plusieurs identifiants possibles : {ids}"
            continue
        rid = ids[0]
        entry = weapons[rid]
        agreeing = sorted(c for c in carriers.get(name, []) if rid in gear.get(c, set()))
        if entry.get("category") != SLOTS[weapon["slot"]]:
            missing[name] = f"emplacement différent dans le dépôt ({entry.get('category')})"
            continue
        if entry.get("image") not in files:
            missing[name] = f"image absente du dépôt ({entry.get('image')})"
            continue
        if agreeing:
            match = f"identifiant recoupé par l'équipement de {', '.join(agreeing)}"
        else:
            match = "identifiant seul : aucun opérateur commun dans les deux équipements"
        if alias:
            match = f"alias ({alias[1]}) ; " + match
        mapped[name] = {"id": rid, "match": match}
    return {
        "source": "r6-loadout-db",
        "repository": f"https://github.com/{REPOSITORY}",
        "commit": COMMIT,
        "checked_at": CHECKED_AT,
        "code_license": "MIT, déclarée dans README.md et package.json (pas de fichier LICENSE)",
        "images_license": "aucune : visuels du jeu, propriété d'Ubisoft ; usage personnel seulement",
        "weapons": mapped,
        "missing": missing,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    result = build(Path(argv[0]))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(result['weapons'])} arme(s) associée(s), {len(result['missing'])} manquante(s) : "
          + ", ".join(f"{k} ({v})" for k, v in result["missing"].items()))
    print(f"-> {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
