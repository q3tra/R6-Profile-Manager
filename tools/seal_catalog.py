"""Scelle un fichier catalogue : ajoute l'empreinte SHA-256 de son contenu (bloc « integrity »).

Usage :
    python tools/seal_catalog.py chemin/catalogue.json            # vérifie puis scelle sur place
    python tools/seal_catalog.py entree.json sortie.json

Le catalogue est d'abord validé comme à l'import. Le script affiche ensuite l'empreinte du fichier
écrit : publie-la à côté du fichier pour que chacun puisse la comparer avec celle de l'aperçu d'import.
Une empreinte prouve que le contenu n'a pas changé ; elle ne prouve pas qui l'a produit.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services.catalog_import_service import (INTEGRITY_KEY, CatalogError, parse_catalog,  # noqa: E402
                                                  seal)


def write_sealed(source: Path, target: Path) -> str:
    payload = json.loads(source.read_bytes().decode("utf-8-sig"))
    if not isinstance(payload, dict):
        raise CatalogError("Structure inattendue : un objet JSON est attendu à la racine.")
    payload.pop(INTEGRITY_KEY, None)          # on rescelle : l'ancienne empreinte n'a plus de sens
    parse_catalog(payload)                    # mêmes règles qu'à l'import
    data = (json.dumps(seal(payload), ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(target)
    return hashlib.sha256(data).hexdigest()


def main(argv: list[str]) -> int:
    if len(argv) not in (1, 2):
        print(__doc__)
        return 2
    source = Path(argv[0])
    target = Path(argv[1]) if len(argv) == 2 else source
    try:
        digest = write_sealed(source, target)
    except (OSError, ValueError, CatalogError) as exc:
        print(f"Échec : {exc}")
        return 1
    print(f"Catalogue scellé : {target}\nEmpreinte SHA-256 du fichier : {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
