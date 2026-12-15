# Plan d'exécution V0.3 — catalogue, presets avancés, protection des données

**Point de départ :** V0.2.1 (audit corrigé, 56 tests verts).
**Règle de livraison :** chaque lot = migration (si besoin) + service + interface + tests + entrée CHANGELOG. Un lot n'est « terminé » que testé et vérifié à l'écran.

## Lot A — Catalogue sourcé (priorité 3 de ta liste) — ✅ livré en 0.3.0a1 (voir CHANGELOG)
> Écarts par rapport au plan :
> - Les sources retenues sont Ubisoft et SiegeGG : Fandom et Liquipedia refusent les accès automatisés.
> - Les armes données par une seule source communautaire sont exclues au lieu d'être marquées « à vérifier ».

1. Format `catalog/r6_catalog.json` versionné : `catalog_version`, `generated_at` et des entrées `{name, side, weapons[], source_url, verified_at, status}`. Données uniquement, jamais de code.
2. Collecte par recherche web sur des sources publiques identifiables (site officiel, wiki communautaire), avec URL et date pour chaque opérateur. Ce qui n'est pas recoupé reste en `to_verify`.
3. `CatalogImportService` : aperçu des différences (ajouts, changements, désactivations), application en une transaction. Les opérateurs retirés sont **désactivés**, jamais supprimés : les presets restent valides (Q9).
4. Le catalogue de démonstration est remplacé, les presets existants sont conservés.
- *Tests :* import du catalogue, idempotence, aperçu, désactivation sans orphelin, rejet d'un fichier malformé.
- *Limite connue :* le jeu évolue à chaque saison, d'où la date affichée et le statut par entrée.

## Lot B — Accessoires et compatibilités (priorité 4) — ✅ livré en 0.3.0a2 (voir CHANGELOG)
> Écarts par rapport au plan :
> - Aucune source publique consultée ne publie les accessoires par arme. Ubisoft et SiegeGG ne listent que les armes. r6data.com redirige vers arenyze, dont l'API ne documente pas de compatibilité. Le catalogue livré ne contient donc **aucun** accessoire.
> - Les compatibilités sont rattachées au couple **opérateur + arme**, et non à l'arme seule : Ubisoft indique que les optiques varient selon cette combinaison (dev blog Y5S3).
> - Les compatibilités ont deux origines possibles : le fichier catalogue (schéma 2, sourcé) ou ta propre validation. Les champs texte des presets sont conservés, sans table `preset_attachments`, pour garder un export lisible et rétrocompatible.

1. Migration 3 : `attachments(category, name)`, `weapon_attachments`, `preset_attachments`. Les champs texte existants sont conservés comme saisie libre.
2. Dans l'éditeur, une liste déroulante filtrée par arme quand la compatibilité est vérifiée, sinon la saisie libre reste possible avec la mention « non vérifié ».
3. Filtre par accessoire dans la Bibliothèque.
- *Tests :* compatibilité respectée, accessoire incompatible refusé, presets V0.2.1 intacts après migration.

## Lot C — Favoris, recherche et filtres avancés (priorités 5–6) — ✅ livré en 0.3.0a3 (voir CHANGELOG)
> Écarts par rapport au plan :
> - La migration porte le numéro 5, car la 4 a servi aux accessoires.
> - Les étiquettes sont stockées dans les tables `tags` et `preset_tags`, sans colonne texte.
> - Le favori est un classement : le basculer ne change pas la date de modification.
1. Migration 4 : `presets.is_favorite`, `presets.tags` (table `preset_tags`).
2. Étoile dans la liste, filtre « Favoris », tri (récents, nom, opérateur), étiquettes.
3. Recherche différée de 200 ms (Q1). Catalogue en cache mémoire, invalidé à chaque changement (Q2).
- *Tests :* favoris persistants, tri, étiquettes à l'import/export (schéma v3 rétro-compatible v2), cache invalidé.

## Lot D — Historique et restauration (priorité 8, Q3) — ✅ livré en 0.3.0a4 (voir CHANGELOG)
> Écarts par rapport au plan :
> - La migration porte le numéro 6.
> - Les créations et les imports créent aussi une version. Un preset antérieur reçoit une « Version initiale » avant sa première modification.
> - Au plus 50 versions sont gardées par preset.
> - Le nombre de sauvegardes gardées (10) n'est pas encore réglable : ce sera dans les Paramètres, lot F.
> - La restauration guidée d'une sauvegarde quotidienne est aussi reportée au lot F.
1. Migration 5 : `preset_revisions(preset_id, revision, snapshot_json, created_at, reason)`. Une révision est créée à chaque modification, duplication, import (remplacement) et restauration.
2. Panneau Historique dans l'éditeur : liste datée, comparaison avec la version actuelle, « Restaurer cette version » (qui crée elle-même une nouvelle révision).
3. Corbeille : la suppression devient réversible pendant 30 jours.
4. Sauvegarde quotidienne de la base au démarrage, rotation sur les 10 dernières.
- *Tests :* révisions créées, restauration exacte, corbeille, rotation des sauvegardes.

## Lot E — Images locales (priorité 10) — ✅ livré en 0.3.0a5 (voir CHANGELOG)
> Écarts par rapport au plan :
> - Les images sont stockées par contenu, une seule fois même si plusieurs éléments l'utilisent. La table `entity_images` relie chaque opérateur, arme ou preset à l'empreinte de son image.
> - Une image de plus de 2048 px est réduite, au lieu d'être refusée. Le refus ne s'applique qu'au-delà de 8192 px ou de 40 mégapixels.
> - Le nettoyage des images inutilisées se fait au démarrage.
> - Les images ne sont pas incluses dans l'export JSON ni dans les sauvegardes de la base.
1. Dossier `%LOCALAPPDATA%\R6ProfileManager\images\` avec un fichier par entité, nommé par empreinte SHA-256.
2. Import d'image par l'utilisateur, vérifié par le décodeur Qt (PNG/JPEG/WebP uniquement, 5 Mo maximum, 2048 px maximum), réencodé en PNG. Jamais d'exécutable, jamais de SVG avec script.
3. Vignettes mises en cache sur disque (Q2), chargées à la demande (Q1). Un monogramme est affiché par défaut.
4. Aucune illustration officielle embarquée : l'utilisateur fournit ses propres images.
- *Tests :* fichier non-image refusé, taille limitée, nettoyage des images orphelines.

## Lot F — Page Paramètres et qualité (Q4–Q8, Q10) — ✅ livré en 0.3.0 (voir CHANGELOG)
> Écarts par rapport au plan :
> - L'emplacement de la base est affiché, mais ne se change pas depuis l'application : on le change avec la variable `R6PM_DATA_DIR`. Déplacer une base ouverte serait risqué pour peu de bénéfice.
> - Ajouts : sauvegarde manuelle ; tri mémorisé et nombre de sauvegardes réglable, reportés des lots C et D ; passage à `PySide6-Essentials` ; `docs/THIRD_PARTY_LICENSES.md` ; test de fonctionnement avec le réseau bloqué.
1. Paramètres : emplacement de la base, sauvegarde et restauration guidées, ouverture du dossier des journaux, version.
2. `requirements.lock` avec empreintes (Q5). `docs/COMPATIBILITY.md` (Q8).
3. Test « hors ligne » : aucun module réseau importé par `app/` (Q10).
4. Journal enrichi des événements d'import/export (nombres seulement).

## Après la V0.3
- **V0.4 :** interface premium (grilles de cartes opérateurs/armes avec vignettes, inspirée de ta maquette côté style uniquement), profil de diagnostic (Q7), mise à jour du catalogue par fichier.
- **V0.5 (priorité 13) :** build PyInstaller `--onedir` reproductible depuis `requirements.lock`, installateur Inno Setup **par utilisateur, sans droits administrateur** (Q6), désinstallation qui conserve les données sauf choix explicite, vérification sur une VM Windows 11 propre, documentation utilisateur.

## Hors périmètre (rappel)
La reconnaissance visuelle (priorité 11) et tout ce qui concerne le recul ne sont pas développés. Voir `TECHNICAL_SPEC.md` §9.

## Ordre proposé
A → B → C → D → E → F. Les lots A et B dépendent l'un de l'autre (le catalogue apporte les accessoires). C et D sont indépendants de E.
