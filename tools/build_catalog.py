"""Construit app/resources/r6_catalog.json à partir des relevés bruts de docs/sources/.

Règles de provenance :
- Ubisoft (éditeur) fait foi : seules ses armes entrent au catalogue, avec son orthographe.
- Arme donnée pour un opérateur par les deux sources -> lien « verified ».
- Arme donnée par Ubisoft seulement -> lien « to_verify ».
- Arme donnée par SiegeGG seulement -> exclue, consignée dans docs/sources/DIVERGENCES.md.
- Opérateur « verified » seulement si le côté et l'équipement complet concordent.
- Accessoires : relevé R6Data (docs/sources/r6data_<date>.json, tools/extract_r6data.py), pour les seules
  armes retenues ci-dessus, rapprochées par identifiant d'arme au sein de l'équipement du même opérateur.
  Une seule source : statut « to_verify ». Armes absentes de R6Data : pas d'accessoires (consigné).

Usage :  python tools/build_catalog.py
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "docs" / "sources"
OUTPUT = ROOT / "app" / "resources" / "r6_catalog.json"
REPORT = SOURCES / "DIVERGENCES.md"
sys.path.insert(0, str(ROOT))

from app.services.catalog_import_service import seal  # noqa: E402  (empreinte du catalogue livré)

RETRIEVED_AT = "2026-12-14"          # relevés Ubisoft et SiegeGG
CATALOG_VERSION = "2026.12.15"
GENERATED_AT = "2026-12-15"
R6DATA_FILE = SOURCES / "r6data_2026-12-15.json"
R6DATA_ALIASES = {
    "cceshield": ("cceshieldmk2", "R6Data (Clash) nomme « CCE Shield » le bouclier que Ubisoft appelle CCE SHIELD MK2"),
}
UBISOFT = {"id": "ubisoft", "name": "Ubisoft — site officiel", "role": "référence",
           "url": "https://www.ubisoft.com/en-us/game/rainbow-six/siege/game-info/operators",
           "page": "https://www.ubisoft.com/en-us/game/rainbow-six/siege/game-info/operators/{slug}",
           "file": f"ubisoft_{RETRIEVED_AT}.txt"}
SIEGEGG = {"id": "siegegg", "name": "SiegeGG", "role": "recoupement",
           "url": "https://siege.gg/operators", "page": "https://siege.gg/operators/{slug}",
           "file": f"siegegg_{RETRIEVED_AT}.txt"}

# Mots de catégorie que SiegeGG ajoute au nom des armes (fautes de frappe du site comprises).
_CATEGORY_WORDS = re.compile(
    r"\b(assault|rifle|riffle|submachine|machine|gun|pistol|handgun|hand|cannon|shotgun|light|"
    r"marksman|marskman|carbine|carabine)\b")

# Variantes d'écriture rapprochées explicitement, avec leur justification.
ALIASES = {
    "l65a2": ("l85a2", "SiegeGG (Sledge) : la même page écrit L85A2 dans son texte"),
    "522comando": ("552commando", "SiegeGG (Grim) : faute de frappe de « 552 Commando »"),
    "552comando": ("552commando", "orthographe « Comando »"),
    "9x19svn": ("9x19vsn", "Ubisoft (Azami) : écrit 9x19VSN sur les pages Kapkan et Tachanka"),
    "vendetta44": ("44vendetta", "ordre des mots inversé"),
    "tacops1911": ("1911tacops", "ordre des mots inversé"),
}


def fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def weapon_key(raw: str) -> str:
    text = _CATEGORY_WORDS.sub(" ", fold(raw))
    key = re.sub(r"[^a-z0-9]", "", text)
    return ALIASES.get(key, (key, ""))[0]


@dataclass
class Entry:
    name: str
    slug: str
    side: str
    primaries: list[str]
    secondaries: list[str]


def parse(path: Path) -> dict[str, Entry]:
    entries: dict[str, Entry] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 5 or parts[2] not in ("Attaque", "Défense"):
            sys.exit(f"{path.name}:{number} : ligne mal formée : {line}")
        name, slug, side, primaries, secondaries = parts
        split = lambda s: [w.strip() for w in s.split(";") if w.strip()]  # noqa: E731
        if slug in entries:
            sys.exit(f"{path.name}:{number} : opérateur en double : {slug}")
        entries[slug] = Entry(name, slug, side, split(primaries), split(secondaries))
    return entries


from extract_r6data import clean_attachment_name as attachment_name  # noqa: E402  (même nettoyage partout)


def r6data_loadouts(raw: dict) -> dict[str, dict[str, dict]]:
    """slug d'opérateur → clé d'arme → {"slot", "attachments": {catégorie: [noms]}}."""
    out: dict[str, dict[str, dict]] = {}
    for op in raw["operators"]:
        weapons = {}
        for w in op["weapons"]:
            key = weapon_key(w["name"])
            key = R6DATA_ALIASES.get(key, (key, ""))[0]
            slot = {"primary": "Principale", "secondary": "Secondaire"}[w["slot"]]
            weapons[key] = {"slot": slot, "attachments": {
                category: [attachment_name(i["name"]) for i in items]
                for category, items in w["attachments"].items() if items}}
        out[op["slug"]] = weapons
    return out


def build() -> tuple[dict, list[str]]:
    ubi = parse(SOURCES / UBISOFT["file"])
    gg = parse(SOURCES / SIEGEGG["file"])
    r6raw = json.loads(R6DATA_FILE.read_text(encoding="utf-8"))
    r6 = r6data_loadouts(r6raw)
    r6urls = {op["slug"]: op["source_url"] for op in r6raw["operators"]}
    no_attachments: list[str] = []
    report: list[str] = []
    if set(ubi) != set(gg):
        report.append(f"- Opérateurs présents dans une seule source : {sorted(set(ubi) ^ set(gg))}")

    # Nom d'affichage = orthographe Ubisoft la plus fréquente ; emplacement unique par arme.
    spellings: dict[str, Counter] = defaultdict(Counter)
    slots: dict[str, set[str]] = defaultdict(set)
    for e in ubi.values():
        for slot, names in (("Principale", e.primaries), ("Secondaire", e.secondaries)):
            for raw in names:
                spellings[weapon_key(raw)][raw] += 1
                slots[weapon_key(raw)].add(slot)
    for key, found in slots.items():
        if len(found) > 1:
            sys.exit(f"Arme {key} à la fois principale et secondaire : à trancher à la main.")
    display = {key: counter.most_common(1)[0][0] for key, counter in spellings.items()}
    gg_keys = {weapon_key(w) for e in gg.values() for w in e.primaries + e.secondaries}

    operators = []
    counts = Counter()
    for slug, e in ubi.items():
        other = gg.get(slug)
        ubi_keys = [weapon_key(w) for w in e.primaries + e.secondaries]
        other_keys = {weapon_key(w) for w in (other.primaries + other.secondaries)} if other else set()
        weapons = []
        loadout = r6.get(slug)
        for key in dict.fromkeys(ubi_keys):
            status = "verified" if key in other_keys else "to_verify"
            counts[status] += 1
            weapon = {"name": display[key], "slot": next(iter(slots[key])), "status": status}
            found = loadout.get(key) if loadout is not None else None
            if found is not None and found["slot"] == weapon["slot"]:
                weapon["attachments"] = found["attachments"]
                weapon["attachments_status"] = "to_verify"
                counts["with_attachments"] += 1
            else:
                no_attachments.append(f"{e.name} : {display[key]}" + ("" if loadout is not None
                                                                     else " (opérateur absent de R6Data)"))
            weapons.append(weapon)
        only_ubi = [display[k] for k in dict.fromkeys(ubi_keys) if k not in other_keys]
        only_gg = sorted({w for w in (other.primaries + other.secondaries if other else [])
                          if weapon_key(w) not in set(ubi_keys)})
        side_ok = other is not None and other.side == e.side
        status = "verified" if side_ok and not only_ubi and not only_gg else "to_verify"
        counts[f"op_{status}"] += 1
        if not side_ok:
            report.append(f"- **{e.name}** : côté différent ou absent chez SiegeGG.")
        if only_ubi or only_gg:
            parts = []
            if only_ubi:
                parts.append("Ubisoft seulement : " + ", ".join(only_ubi))
            if only_gg:
                parts.append("SiegeGG seulement (exclu) : " + ", ".join(only_gg))
            report.append(f"- **{e.name}** — " + " ; ".join(parts))
        operators.append({
            "name": e.name, "side": e.side, "status": status, "verified_at": RETRIEVED_AT,
            "sources": [{"name": UBISOFT["name"], "url": UBISOFT["page"].format(slug=slug)},
                        {"name": SIEGEGG["name"], "url": SIEGEGG["page"].format(slug=slug)}]
                       + ([{"name": "R6Data (accessoires)", "url": r6urls[slug], "role": "accessoires",
                            "retrieved_at": r6raw["retrieved_at"]}] if slug in r6urls else []),
            "weapons": weapons,
        })

    weapon_status = {key: ("verified" if key in gg_keys else "to_verify") for key in display}
    catalog = {
        "format": "r6pm-catalog",
        "schema_version": 2,
        "catalog_version": CATALOG_VERSION,
        "generated_at": GENERATED_AT,
        "description": "Opérateurs et armes de Rainbow Six Siege X relevés sur le site officiel d'Ubisoft "
                       "et recoupés avec SiegeGG. Accessoires par opérateur et arme : R6Data (une seule "
                       "source, à vérifier). Gadgets non inclus.",
        "sources": [{k: s[k] for k in ("id", "name", "url", "role")} | {"retrieved_at": RETRIEVED_AT}
                    for s in (UBISOFT, SIEGEGG)]
                   + [{"id": "r6data", "name": "R6Data", "role": "accessoires",
                       "url": f"{r6raw['repository']}/tree/{r6raw['commit']}",
                       "retrieved_at": r6raw["retrieved_at"]}],
        "weapons": [{"name": display[k], "slot": next(iter(slots[k])), "status": weapon_status[k]}
                    for k in sorted(display, key=lambda k: (next(iter(slots[k])), fold(display[k])))],
        "operators": operators,
    }
    summary = [
        f"Opérateurs : {len(operators)} ({counts['op_verified']} vérifiés, {counts['op_to_verify']} à vérifier).",
        f"Armes : {len(display)} ({sum(1 for s in weapon_status.values() if s == 'verified')} vérifiées).",
        f"Liens opérateur-arme : {counts['verified'] + counts['to_verify']} "
        f"({counts['verified']} vérifiés, {counts['to_verify']} à vérifier).",
    ]
    summary.append(f"Accessoires (R6Data) : {counts['with_attachments']} liens sur "
                   f"{counts['verified'] + counts['to_verify']} ; sans accessoires : {len(no_attachments)}.")
    report.append("")
    report.append("## Liens sans accessoires (absents de R6Data au commit relevé)")
    report += [f"- {line}" for line in no_attachments]
    return catalog, summary + [""] + report


def main() -> None:
    catalog, lines = build()
    OUTPUT.write_text(json.dumps(seal(catalog), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    aliases = [f"- `{a}` → `{t}` : {why}" for a, (t, why) in (ALIASES | R6DATA_ALIASES).items()]
    REPORT.write_text(
        f"# Divergences entre sources — catalogue {CATALOG_VERSION}\n\n"
        "Fichier généré par `tools/build_catalog.py` : ne pas modifier à la main.\n\n"
        "## Bilan\n" + "\n".join(f"- {l}" if l and not l.startswith("-") else l for l in lines[:4]) +
        "\n\n## Rapprochements d'orthographe appliqués\n" + "\n".join(aliases) +
        "\n\n## Divergences par opérateur\n" + ("\n".join(lines[5:]) or "Aucune.") + "\n",
        encoding="utf-8")
    print("\n".join(lines[:4]))
    print(f"-> {OUTPUT.relative_to(ROOT)}\n-> {REPORT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
