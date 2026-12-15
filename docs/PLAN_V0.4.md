# Plan V0.4 (2026-12-14)

Ce plan suit la V0.3.0, complète (lots A à F). Ses trois lots portent la suite des lettres.

> **État : V0.4.0 livrée le 2026-12-15 (lots G, H et I). Détail et résultats dans le CHANGELOG.**
>
> Écarts par rapport au plan :
> - **Lot G.** Le nom de l'ordinateur est masqué en plus du compte Windows. Le rapport est affiché dans la page avant d'être copié ou enregistré. Le banc d'essai mesure aussi l'export.
> - **Lot I.** Le filtre par côté s'applique aussi à la vue Liste, et le choix de vue est mémorisé. Le bouton « Créer un preset » est placé en haut du détail, pour rester visible sans défilement.
> - **Lot I, non fait.** Le détail ne liste pas les accessoires de chaque arme dans le panneau : il en donne le nombre, et la liste figure dans l'infobulle de la carte d'arme.

## Lot G — Profil de diagnostic (Q7, et mesures de Q1)
1. **Mode diagnostic**, désactivé par défaut et activable dans la page Diagnostic.
   - Une fois activé, il mesure le démarrage phase par phase (migration, sauvegarde, catalogue, corbeille, images), la recherche de presets, les imports et exports, l'application d'un catalogue, l'import d'images et les vignettes.
   - Ces durées vont dans le journal, préfixées `[diag]`. Une statistique par opération (nombre, moyenne, maximum) est gardée en mémoire.
   - Désactivé, il ne mesure que le démarrage, une seule fois.
2. **Page Diagnostic**, quatrième onglet :
   - version et environnement ;
   - nombre d'objets : presets, corbeille, versions, étiquettes, opérateurs, armes, accessoires, images ;
   - tailles : base, images, vignettes, sauvegardes, journal ;
   - mémoire du processus et temps processeur ;
   - durées du démarrage et des opérations.
3. **Rapport exportable** au format texte, sans donnée personnelle :
   - aucun nom de preset, de note ni d'étiquette ;
   - les chemins sont réduits à `%LOCALAPPDATA%` et `%USERPROFILE%`, et le nom du compte Windows est masqué, y compris dans les dernières lignes du journal jointes au rapport.
4. **Banc d'essai** `tools/benchmark.py` : 1 000 presets, chargement de l'interface, recherches. Il mesure les durées et la mémoire, pour vérifier le critère « RAM < 200 Mo » de Q1.
- *Tests :* mode désactivé par défaut, aucune mesure quand il est désactivé, rapport sans nom de preset ni nom de compte, compteurs exacts, aucun minuteur répétitif au repos.

## Lot H — Mise à jour du catalogue par fichier vérifié (Q9)
1. Un fichier catalogue peut porter une empreinte SHA-256 de son contenu (`integrity.sha256`, calculée sur le JSON en forme canonique).
   - Empreinte présente mais différente : le fichier est refusé, car il a été modifié ou endommagé.
   - Pas d'empreinte : l'aperçu le signale.
2. L'aperçu affiche aussi l'empreinte SHA-256 du fichier lui-même, à comparer avec celle publiée par la source.
3. `tools/build_catalog.py` ajoute l'empreinte au catalogue livré. `tools/seal_catalog.py` l'ajoute à n'importe quel catalogue.
4. **Limite assumée.** Une empreinte prouve que le fichier n'a pas changé depuis son scellement. Elle ne prouve pas *qui* l'a produit : n'importe qui peut sceller un fichier. Une vraie signature demanderait une paire de clés et une bibliothèque de cryptographie supplémentaire. Elle n'est pas faite ici et le document le dit.
- *Tests :* fichier scellé accepté, fichier modifié après scellement refusé, fichier non scellé signalé, catalogue livré intact.

## Lot I — Interface : grilles de cartes
1. **Page Catalogue**, deux vues : Liste (l'arbre actuel) et Cartes.
   - La vue Cartes affiche une grille d'opérateurs : vignette ou monogramme, nom, côté, nombre d'armes. Des filtres par côté et une recherche s'y appliquent.
2. **Panneau de détail** d'un opérateur :
   - grande image, statut des données et sources ;
   - ses armes en cartes, avec leurs vignettes et leurs accessoires ;
   - choix et retrait des images ;
   - bouton « Créer un preset avec cet opérateur », qui ouvre l'éditeur prérempli.
3. Le style reprend la charte en place (Midnight, bleu électrique, navigation horizontale). Aucune illustration du jeu n'est ajoutée.
- *Tests :* grille complète et filtrée, détail juste, création de preset préremplie, images prises en compte.

## Version
Une seule version, 0.4.0, en fin de lots, avec une entrée de CHANGELOG par lot.
