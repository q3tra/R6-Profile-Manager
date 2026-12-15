# Composants tiers et licences (exigence Q5)

*Relevé le 2026-12-14 à partir des métadonnées des paquets installés depuis `requirements.lock`.*

| Composant | Version | Licence | Rôle |
|---|---|---|---|
| PySide6-Essentials (Qt for Python) | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | Interface graphique |
| shiboken6 | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | Liaison Python ↔ Qt |
| Qt (QtCore, QtGui, QtWidgets, QtSvg, modules d'images) | 6.12.1 | LGPL-3.0 (et licences propres des bibliothèques qu'il embarque : zlib, libpng, libjpeg-turbo, libwebp, FreeType, HarfBuzz, PCRE2…) | Fourni dans PySide6-Essentials |
| Python | 3.12.10 | PSF License | Interpréteur, embarqué dans l'exécutable depuis la V0.5 |
| SQLite | 3.49.1 | Domaine public | Base de données, fournie avec Python |
| OpenSSL (`libcrypto-3.dll`, `libssl-3.dll`) | 3.x, celle de Python 3.12.10 | Apache-2.0 | Fournie avec Python : `hashlib`, et HTTPS de la recherche d'images (depuis la V0.6) |

### Contenu téléchargé à la demande, non distribué
| Contenu | Source | Licence | Usage |
|---|---|---|---|
| Icônes d'opérateurs (SVG) | Paquets npm `@zerobertoo/r6operators` 2.0.0 et `r6operators` 2.12.0 (https://github.com/marcopixel/r6operators), servis par cdn.jsdelivr.net | MIT, vérifiée le 2026-12-15 | Téléchargées seulement quand l'utilisateur lance « Compléter les images manquantes », converties en PNG et gardées dans son dossier de données. Le projet n'est pas affilié à Ubisoft ; « Rainbow Six » et le logo Ubisoft sont des marques d'Ubisoft |

**Accessoires — R6Data** (https://github.com/danielwerg/r6data, commit `b9f028576b9d02a262fdf324f2fd46e28ee5f64e`, relevé le 2026-12-15) :
- **Code et données** : MIT (fichier `license` du dépôt, © 2023 Daniel Werg). Les listes d'accessoires par opérateur et par arme sont reprises dans le catalogue livré, avec leur source et leur date.
- **Icônes d'accessoires** : redessins d'icônes du jeu, propriété d'Ubisoft. Elles ne sont jamais livrées : téléchargées à la demande, pour un usage personnel.

**Icône de l'application** : créée par l'utilisateur et fournie pour ce projet.

**Visuels d'armes — r6-loadout-db** (https://github.com/Bmat9000/r6-loadout-db, commit `a762b97164e27e23c16b665b56b8fb2e5bb926d8`, vérifié le 2026-12-15) :
- **Code et données** : MIT, déclarée dans `README.md` et `package.json`. Le dépôt n'a pas de fichier LICENSE.
- **Images** : visuels du jeu, propriété d'Ubisoft. La licence MIT du dépôt ne s'étend pas à ces visuels : il n'existe aucune licence de réutilisation.
- **Usage dans l'application** : les images ne sont jamais livrées. Elles sont téléchargées seulement à la demande de l'utilisateur, et conservées dans son dossier de données pour son usage personnel, non commercial. Seule la table de correspondance (identifiants, écrite pour ce projet) est livrée.

Outils de construction et de développement, non distribués : PyInstaller 6.22.3 (GPL-2.0 avec exception pour les programmes construits ; son chargeur peut être distribué sous n'importe quelle licence), Inno Setup 6.7.3 (licence Inno Setup, qui autorise l'usage commercial), pytest (MIT), pytest-qt (MIT), pip-tools (BSD-3-Clause).

## Comment les obligations sont remplies (V0.5)
- **Qt et PySide6** sont utilisés sous **LGPL-3.0** :
  - **texte de la licence** : `licenses/lgpl-3.0.txt` et `licenses/gpl-3.0.txt` (la LGPL v3 complète la GPL v3), récupérés le 2026-12-15 sur gnu.org ;
  - **code source** : https://code.qt.io/, indiqué dans `LISEZ-MOI.txt` et dans la notice de l'installateur ;
  - **remplacement des bibliothèques** : l'exécutable est construit en mode dossier ; les DLL Qt et les modules PySide6 sont des fichiers séparés dans `_internal\PySide6` et `_internal\shiboken6`, remplaçables par une version compatible.
- **Python** : `licenses/python-LICENSE.txt`, copié de l'installation Python 3.12.10 utilisée pour la construction. Il couvre aussi les composants livrés avec Python.
- Ce document est livré à côté de l'exécutable (`THIRD_PARTY_LICENSES.md`), puis installé avec lui.
- La construction échoue si un texte de licence manque ou ne commence pas comme prévu.
- Aucune illustration ni aucun contenu du jeu n'est distribué. L'icône est un monogramme original. Les images affichées sont celles que l'utilisateur ajoute lui-même.

Le projet lui-même n'a pas encore de licence : c'est au propriétaire du projet de la choisir.
