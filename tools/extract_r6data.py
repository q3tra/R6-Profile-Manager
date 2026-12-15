"""Relevé brut des accessoires par opérateur et par arme, depuis R6Data (danielwerg/r6data, MIT).

Entrée : un dossier contenant les fichiers sources de R6Data au commit COMMIT (téléchargés tels quels, les
« / » des chemins remplacés par « __ »), plus COMMIT.txt. Le TypeScript est seulement LU : aucun code du
dépôt n'est exécuté. Seules les formes rencontrées sont acceptées (liste de chaînes, constante de
src/operators/constants.ts, listes « ...CONSTANTE ») ; toute autre forme arrête le relevé.

Sorties :
- docs/sources/r6data_<date>.json : relevé brut daté, utilisé par tools/build_catalog.py ;
- app/resources/image_sources/r6data_attachments.json : nom d'accessoire → icône PNG du dépôt au même commit
  (vérifiée présente dans assets_tree.json, liste des fichiers du dépôt fournie par l'API GitHub).

Usage : python tools/extract_r6data.py <dossier>
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RETRIEVED_AT = "2026-12-15"
REPO = "danielwerg/r6data"
OUTPUT = ROOT / "docs" / "sources" / f"r6data_{RETRIEVED_AT}.json"
ICONS_OUTPUT = ROOT / "app" / "resources" / "image_sources" / "r6data_attachments.json"
ASSET_FOLDERS = {"optic": "sights", "barrel": "barrels", "grip": "grips", "underbarrel": "under_barrels"}
CATEGORIES = {"sights": "optic", "barrels": "barrel", "grips": "grip", "underBarrels": "underbarrel"}

_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_CONST = re.compile(r"export const (\w+) = \[(.*?)\]\s*satisfies", re.S)
_STRING = re.compile(r"'([^'\\]*)'")
_SLUG_NAME = re.compile(r"slug:\s*'([^']+)',\s*name:\s*'((?:[^'\\]|\\.)*)'")


class ExtractError(Exception):
    pass


def clean_attachment_name(raw: str) -> str:
    """Nom d'accessoire de R6Data, sans le point final parasite de « Telescopic A. »."""
    return raw.strip().rstrip(".").strip()


def icon_table(record: dict, asset_paths: set[str]) -> dict:
    """« catégorie|nom » → chemin de l'icône PNG, pour chaque accessoire présent dans le relevé."""
    icons: dict[str, str] = {}
    for op in record["operators"]:
        for w in op["weapons"]:
            for category, items in w["attachments"].items():
                for item in items or []:
                    path = f"src/assets/attachments/{ASSET_FOLDERS[category]}/pngs/{item['slug']}.png"
                    if path not in asset_paths:
                        raise ExtractError(f"icône absente du dépôt : {path}")
                    icons[f"{category}|{clean_attachment_name(item['name'])}"] = path
    return {"source": "R6Data", "repository": record["repository"], "commit": record["commit"],
            "checked_at": record["retrieved_at"],
            "code_license": "MIT (fichier license du dépôt)",
            "images_license": "icônes du jeu redessinées ; visuels d'Ubisoft, usage personnel seulement",
            "icons": dict(sorted(icons.items()))}


def _strings(body: str, where: str) -> list[str]:
    items = [part.strip() for part in body.split(",") if part.strip()]
    out = []
    for item in items:
        match = _STRING.fullmatch(item)
        if not match:
            raise ExtractError(f"{where} : élément inattendu « {item} »")
        out.append(match.group(1))
    return out


def constants(text: str) -> dict[str, list[str]]:
    return {name: _strings(body, f"constante {name}") for name, body in _CONST.findall(_COMMENT.sub("", text))}


def names(files: list[Path]) -> dict[str, str]:
    """slug → nom, d'après les définitions (armes ou accessoires)."""
    found: dict[str, str] = {}
    for path in files:
        for slug, name in _SLUG_NAME.findall(_COMMENT.sub("", path.read_text(encoding="utf-8"))):
            found[slug] = name.replace("\\'", "'")
    return found


def _value(expr: str, consts: dict[str, list[str]], where: str) -> list[str] | None:
    expr = expr.strip().rstrip(",").strip()
    if expr == "null":
        return None
    if re.fullmatch(r"[A-Z_]+", expr):
        if expr not in consts:
            raise ExtractError(f"{where} : constante inconnue {expr}")
        return list(consts[expr])
    if expr.startswith("[") and expr.endswith("]"):
        out: list[str] = []
        for part in [p.strip() for p in expr[1:-1].split(",") if p.strip()]:
            if part.startswith("..."):
                name = part[3:]
                if name not in consts:
                    raise ExtractError(f"{where} : constante inconnue {name}")
                out += consts[name]
            elif _STRING.fullmatch(part):
                out.append(_STRING.fullmatch(part).group(1))
            else:
                raise ExtractError(f"{where} : élément inattendu « {part} »")
        return out
    raise ExtractError(f"{where} : expression inattendue « {expr} »")


def _block(text: str, start: int) -> str:
    """Contenu entre l'accolade/crochet ouvrant à `start` et son pendant."""
    opening = text[start]
    closing = {"{": "}", "[": "]"}[opening]
    depth = 0
    for i in range(start, len(text)):
        if text[i] == opening:
            depth += 1
        elif text[i] == closing:
            depth -= 1
            if depth == 0:
                return text[start + 1:i]
    raise ExtractError("bloc non fermé")


def operator(path: Path, consts: dict[str, list[str]]) -> dict:
    text = _COMMENT.sub("", path.read_text(encoding="utf-8"))
    head = re.search(r"export const \w+ = \{\s*slug:\s*'([^']+)',\s*name:\s*'([^']+)',\s*side:\s*'(\w+)'", text)
    if not head:
        raise ExtractError(f"{path.name} : en-tête d'opérateur introuvable")
    slug, name, side = head.groups()
    weapons_at = text.find("weapons: {")
    if weapons_at < 0:
        raise ExtractError(f"{path.name} : bloc « weapons » introuvable")
    weapons = _block(text, text.index("{", weapons_at))
    out = []
    for slot in ("primary", "secondary"):
        at = re.search(rf"\b{slot}:\s*\[", weapons)
        if not at:
            raise ExtractError(f"{path.name} : liste « {slot} » introuvable")
        items = _block(weapons, at.end() - 1)
        pos = 0
        while (brace := items.find("{", pos)) >= 0:
            body = _block(items, brace)
            pos = brace + len(body) + 2
            where = f"{slug}, {slot}"
            w_slug = re.search(r"slug:\s*'([^']+)'", body)
            if not w_slug:
                raise ExtractError(f"{where} : arme sans identifiant")
            entry = {"slug": w_slug.group(1), "slot": slot, "attachments": {}}
            for key, category in CATEGORIES.items():
                match = re.search(rf"\b{key}:\s*(null|[A-Z_]+|\[[^\]]*\])", body)
                if not match:
                    raise ExtractError(f"{where} {entry['slug']} : champ « {key} » introuvable")
                values = _value(match.group(1), consts, f"{where} {entry['slug']} {key}")
                entry["attachments"][category] = values
            out.append(entry)
    return {"slug": slug, "name": name, "side": side, "weapons": out}


def extract(folder: Path) -> dict:
    commit = (folder / "COMMIT.txt").read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ExtractError("COMMIT.txt : empreinte de commit attendue")
    consts = constants((folder / "src__operators__constants.ts").read_text(encoding="utf-8"))
    weapon_names = names(sorted(folder.glob("src__weapons__*.ts")))
    attachment_names = names(sorted(folder.glob("src__attachments__*.ts")))
    operators = []
    for path in sorted(folder.glob("src__operators__*__index.ts")):
        op = operator(path, consts)
        if op["slug"].startswith("recruit"):
            continue
        for w in op["weapons"]:
            if w["slug"] not in weapon_names:
                raise ExtractError(f"{op['slug']} : arme {w['slug']} sans définition")
            w["name"] = weapon_names[w["slug"]]
            for category, slugs in w["attachments"].items():
                if slugs is None:
                    continue
                missing = [s for s in slugs if s not in attachment_names]
                if missing:
                    raise ExtractError(f"{op['slug']} {w['slug']} : accessoire sans définition {missing}")
                w["attachments"][category] = [{"slug": s, "name": attachment_names[s]} for s in slugs]
        op["source_url"] = f"https://github.com/{REPO}/blob/{commit}/src/operators/{op['slug']}/index.ts"
        operators.append(op)
    return {
        "source": "R6Data",
        "repository": f"https://github.com/{REPO}",
        "license": "MIT (fichier license du dépôt)",
        "commit": commit,
        "retrieved_at": RETRIEVED_AT,
        "method": "lecture du TypeScript sans exécution (tools/extract_r6data.py)",
        "note": "null = emplacement absent pour cette arme ; [] n'apparaît pas dans la source.",
        "operators": operators,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    try:
        result = extract(Path(argv[0]))
    except ExtractError as exc:
        print(f"Relevé interrompu : {exc}")
        return 1
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    assets = {e["path"] for e in json.loads((Path(argv[0]) / "assets_tree.json").read_text(encoding="utf-8-sig"))}
    try:
        icons = icon_table(result, assets)
    except ExtractError as exc:
        print(f"Table d'icônes interrompue : {exc}")
        return 1
    ICONS_OUTPUT.write_text(json.dumps(icons, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(icons['icons'])} icônes d'accessoires -> {ICONS_OUTPUT.relative_to(ROOT)}")
    links = sum(len(o["weapons"]) for o in result["operators"])
    print(f"{len(result['operators'])} opérateurs, {links} couples opérateur + arme -> {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
