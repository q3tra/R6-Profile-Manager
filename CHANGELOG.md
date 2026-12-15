# Changelog

## V0.9.0 — Mises à jour depuis GitHub (2026-12-15)

**Bouton « Rechercher une mise à jour »** (Paramètres, section « À propos et mises à jour »). Les versions sont publiées dans les « Releases » du dépôt public [q3tra/R6-Profile-Manager](https://github.com/q3tra/R6-Profile-Manager).
- Rien ne part au démarrage. Au clic, l'application lit `releases/latest` sur api.github.com et ne propose qu'une version **strictement plus récente**, avec ses notes de version. Brouillons et préversions sont ignorés.
- Après accord : téléchargement avec progression et annulation. L'installateur doit porter le nom attendu, venir de ce dépôt et de cette étiquette, et ne pas dépasser 150 Mo. Sa taille, son en-tête d'exécutable Windows et son **empreinte SHA-256** (comparée au fichier `.sha256` publié à côté) sont vérifiés. Un fichier refusé est supprimé et jamais lancé.
- Puis, après une confirmation et la vérification d'une modification non enregistrée, l'application se ferme et ouvre l'installateur habituel. Les données ne bougent pas. L'installateur téléchargé est effacé au démarrage suivant.
- Réseau : `app/infra/web_fetch.py` reste le seul module réseau, chargé au premier clic. Il gagne `fetch_to_file` (écriture au fil de l'eau, fichier partiel supprimé en cas d'échec ou d'annulation). Les hôtes autorisés pour cette fonction sont api.github.com, github.com et ses deux hôtes de téléchargement ; une redirection ailleurs est refusée.
- Limite : l'empreinte est publiée sur le même compte que l'installateur. Elle protège d'un fichier abîmé ou modifié en route, pas d'un compte GitHub compromis. L'installateur n'est pas signé.

Code source publié sur GitHub, sans les installateurs ni les captures (`.gitignore`).

## V0.8.0 — Accessoires R6Data et icône de l'application (2026-12-15)

**Listes d'accessoires par arme** relevées dans [R6Data](https://github.com/danielwerg/r6data) (MIT, © 2023 Daniel Werg), au commit `b9f028576b9d02a262fdf324f2fd46e28ee5f64e`, le 15/12/2026.
- `tools/extract_r6data.py` lit les fichiers TypeScript du dépôt comme du texte, sans jamais les exécuter : il n'accepte que des constantes, des listes et `null`, et s'arrête sur toute autre forme. Le relevé brut est conservé dans `docs/sources/r6data_2026-12-15.json` (71 opérateurs, 271 couples), avec le lien du fichier source pour chaque opérateur.
- Catalogue livré 2026.12.15 (format 2) : 265 des 317 couples opérateur + arme ont une liste, dont 256 avec au moins un accessoire. Les armes sont associées par identifiant au sein du même opérateur et du même emplacement. Chaque opérateur concerné cite R6Data parmi ses sources, avec la date. Noms anglais, comme dans la source.
- Une seule source, donc statut « à vérifier » (`attachments_status`) : les listes sont **proposées** dans l'éditeur de presets, mais n'en bloquent jamais la saisie. Seules les listes que tu as validées restent contraignantes.
- 52 liens restent sans liste, détaillés dans `docs/sources/DIVERGENCES.md` : 28 pour 7 opérateurs absents de R6Data (Striker, Sentry, Skopós, Denari, Rauora, Noor, Solid Snake) et 24 pour des armes ajoutées depuis à des équipements. Rien n'est supposé.

**Icônes d'accessoires** dans « Compléter les images manquantes » : nouvelle case « Accessoires » et source R6Data (25 icônes, par catégorie et nom exacts, via cdn.jsdelivr.net). Elles s'affichent dans les listes de l'éditeur et dans la vue Liste du catalogue, sur un fond contrasté. La migration 9 autorise le type « accessoire » dans la table des images et conserve les images existantes. Comme pour les armes, ce sont des visuels du jeu : jamais livrés, gardés sur ton PC.

**Icône de l'application** : celle créée par l'utilisateur (7 tailles, 16 à 256 px) remplace le monogramme « PM » pour l'exécutable, l'installateur, la fenêtre et la barre des tâches. `tools/make_icon.py --from` vérifie le fichier avant de l'importer.

Non inclus : les gadgets, et le bouton de mise à jour depuis GitHub.

## V0.7.0 — Visuels d'armes r6-loadout-db (2026-12-15)

**Nouvelle source dans « Compléter les images manquantes »** : visuels d'armes du dépôt communautaire [r6-loadout-db](https://github.com/Bmat9000/r6-loadout-db), demandé par l'utilisateur. Le dépôt est figé au commit `a762b97164e27e23c16b665b56b8fb2e5bb926d8` et servi par cdn.jsdelivr.net, le seul hôte autorisé, comme pour les opérateurs.
- **Correspondance par identifiant** (`app/resources/image_sources/r6_loadout_db.json`, générée par `tools/map_r6_loadout_db.py`) :
  - 111 armes : l'identifiant de `data/weapons.json` est confirmé par l'équipement d'au moins un opérateur qui la porte dans les deux bases ;
  - 3 alias, chacun justifié dans la table et lui aussi recoupé : 9x19VSN (écrit « 9X19SVN » dans le dépôt), CCE SHIELD MK2 (« CCE Shield »), LE ROC SHIELD (« Extendable Shield ») ;
  - 1 arme par son identifiant seul : TACIT .45, qu'aucun opérateur ne porte dans le dépôt ;
  - **manquantes** : MBZ-19 et XK23, absentes du dépôt.
- **Lecture de la source** : à chaque recherche, `data/weapons.json` est relu au commit figé (et mis en cache). C'est lui qui donne le chemin de chaque image. Les chemins hors de `assets/weapons/` sont refusés.
- **Motif de chaque absence** : l'onglet « Introuvables » indique la raison pour chaque élément, par exemple « MBZ-19 (arme) : absente de r6-loadout-db ». Une source inutilisable (index illisible) est signalée dans « Erreurs », sans bloquer les autres sources.
- **Rendu** : les visuels du dépôt sont des silhouettes noires (armes) ou blanches (boucliers) sur fond transparent. Ils sont posés sur un fond clair ou sombre selon l'image, sans la retoucher, dans les cartes, la liste et l'aperçu de la recherche. Avant cette correction, ils étaient presque invisibles sur le thème sombre.
- **Licences** : le code du dépôt est sous MIT (pas de fichier LICENSE). Les images sont des visuels du jeu, propriété d'Ubisoft, sans licence de réutilisation. Elles ne sont jamais livrées : seulement téléchargées à la demande, pour un usage personnel.
- Une source dont les éléments ne sont pas cherchés n'est pas contactée, pas même son index.

**Vérifications**
- **Essai sur 9 armes** (dossier de test), rendu contrôlé à l'écran : 8 trouvées, MBZ-19 manquante.
- **Essai complet** : 115 armes sur 117, 116 fichiers, sans erreur ; aucune image partagée entre deux armes.
- **Import dans les données de l'utilisateur**, après une sauvegarde de sa base : 115 images d'armes ajoutées, les 78 images d'opérateurs intactes.
- **Tests** : 377 passent, dont 10 nouveaux.

**Non fait**
- **Accessoires et gadgets** : aucune liste par arme, aucune image. Source trouvée pour la suite : [R6Data](https://github.com/danielwerg/r6data) (MIT). Elle publie, par opérateur et par arme, les viseurs, bouches, poignées et accessoires sous le canon autorisés, ainsi que leurs icônes.
- **Bouton de mise à jour** : pas encore fait.

## V0.6.0 — Remplissage automatique des images manquantes (2026-12-15)

**Bouton « Compléter les images manquantes… »** dans la page Catalogue. Il réutilise l'import d'images existant (`ImageService.set_image`) : mêmes contrôles, même stockage dédoublonné par empreinte, même association en base.
- **Sources, vérifiées le 2026-12-15** :
  - icônes d'opérateurs du projet communautaire **r6operators**, licence MIT : `@zerobertoo/r6operators` 2.0.0 (suite maintenue, avec Noor et Solid Snake) puis `r6operators` 2.12.0, versions figées, servies par cdn.jsdelivr.net ;
  - pour les armes, un **dossier local** dont les images sont associées automatiquement par leur nom de fichier.
- **Sources écartées** : aucun projet nommé « R6Data » ou « R6 Loadout DB » n'a été trouvé (le domaine r6data.eu a expiré). Aucune source d'images d'armes sous licence ouverte n'existe : les images de Liquipedia et Fandom sont marquées « © Ubisoft », et dragon6-assets ne fait que reprendre les icônes de r6operators.
- **Fenêtre** :
  - nombre d'images manquantes, trouvées et importées ;
  - aperçu de chaque image, avec un choix quand plusieurs correspondent (4 opérateurs ont deux versions d'icône) ;
  - onglets « Introuvables » et « Erreurs » ;
  - recherche dans un fil de travail, qui ne bloque pas l'interface et peut être arrêtée ;
  - rien n'est importé avant « Importer la sélection ».
- **Jamais d'écrasement** : un élément qui a déjà une image est ignoré, y compris si une image a été ajoutée pendant la recherche. Le remplacement manuel reste possible.
- **Contrôles** de chaque fichier reçu :
  - page HTML refusée ;
  - vrai format, taille, dimensions et intégrité, comme à l'import manuel ;
  - minimum 32 px ; image entièrement transparente refusée.
- **Icônes SVG** : 512 Ko maximum ; aucun DOCTYPE, ENTITY, script, `<foreignObject>` ni `<image>` ; aucune référence externe. Elles sont ensuite converties en PNG de 512 px.
- **Cache** (`cache\images` du dossier de données) : 30 jours pour les images trouvées, 7 jours pour les absences et les refus. La recherche suivante ne recontacte pas le réseau.
- **Réseau, uniquement à la demande** :
  - un seul module, `app/infra/web_fetch.py`, a le droit d'accéder au réseau ;
  - HTTPS obligatoire, vers le seul hôte cdn.jsdelivr.net ; une redirection vers un autre hôte est refusée ;
  - taille plafonnée pendant la lecture, sans cookie ni donnée de l'utilisateur ;
  - le module n'est chargé ni au démarrage, ni à l'ouverture de la fenêtre.
- **Exécutable** : Qt SVG et TLS sont de nouveau inclus, et leur présence est vérifiée à la construction. L'auto-vérification a 2 contrôles de plus (conversion SVG, HTTPS disponible), et l'option `--online` fait un vrai téléchargement d'icône.

**Vérifications**
- **Essai réel** dans un dossier de test : 78 icônes d'opérateurs sur 78 trouvées et importées, sans erreur ni doublon, 154 fichiers en 15 s. La recherche suivante ne télécharge rien.
- **Exécutable construit** : `--self-test --online` réussi.
- **Tests** : 366 tests passent, dont 58 nouveaux, dans l'environnement de développement et dans un environnement neuf installé depuis `requirements.lock`. 28 bugs ont été introduits volontairement, un à la fois : les tests en détectent 27. Le dernier ne change rien au résultat : il fait rendre le SVG d'origine au lieu de la version nettoyée, et les deux donnent la même image.
- **Bugs trouvés et corrigés pendant le développement** :
  - les icônes de `r6operators` 2.12.0 étaient toutes refusées, à cause d'une balise vide laissée par Adobe Illustrator. Seule cette balise vide est désormais tolérée ;
  - un refus n'était pas mis en cache, donc le fichier était retéléchargé à chaque recherche ;
  - décocher une ligne ne désactivait pas le bouton d'import ;
  - les lignes de résultats étaient écrasées pendant un instant.

**Non fait, ou non vérifié**
- **Installateur** : compilé, mais le test automatique d'installation ne s'est pas exécuté, car la V0.5 est installée sur ce compte et le test refuse d'y toucher. La mise à jour par-dessus la V0.5 n'a donc pas été vérifiée ici.
- **Images d'armes et d'accessoires** : aucune n'est téléchargée, faute de source autorisée. Les accessoires n'ont pas d'image dans l'application.

## V0.5.0 — Exécutable et installateur Windows (2026-12-15)

308 tests passent, dont 48 nouveaux, dans l'environnement de développement comme dans un environnement neuf installé depuis `requirements.lock`. 23 bugs ont été introduits volontairement, un à la fois, et les tests les détectent tous. Au premier passage, 3 passaient inaperçus ; les tests ont été renforcés :
- la mention « non officiel » retirée du copyright, car elle restait dans la description ;
- un catalogue livré non scellé, car aucun test ne fournissait de catalogue valide sans sceau ;
- UPX activé sur une seule des deux étapes, car le test ne vérifiait qu'une occurrence.

Le premier exécutable construit ne démarrait pas : le chemin de `python312.dll` dépassait 260 caractères. La construction prend désormais un dossier de sortie (`--out`), choisi court, et refuse tout chemin interne trop long.

### Lot J — Exécutable autonome (PyInstaller, mode dossier)
- `R6ProfileManager.exe`, fenêtré, avec Python et Qt embarqués : 52 fichiers, 60,7 Mo.
  - Le mode dossier garde les bibliothèques Qt remplaçables, comme l'exige la LGPL v3.
  - Retirés car inutiles : modules Qt réseau, QML, PDF et SVG, OpenGL logiciel (19,7 Mo), TLS, extensions tactiles, styles et décodeurs d'images autres que JPEG, WebP et ICO.
  - Pas de compression UPX, souvent prise à tort pour un logiciel malveillant.
- **Auto-vérification** `R6ProfileManager.exe --self-test <dossier>`, sans fenêtre. Elle vérifie 6 points dans ce dossier, jamais dans les vraies données :
  - le catalogue livré, intact et scellé ;
  - la base créée et migrée ;
  - la création d'un preset avec une image et sa vignette ;
  - la fenêtre principale, construite sans être affichée ;
  - les décodeurs d'images ;
  - l'absence de module réseau.

  Le résultat est écrit dans `self-test.json`, et le code de sortie vaut 0 si tout est bon.
- **Ressource de version Windows** : 0.5.0, « outil non officiel, sans lien avec l'éditeur du jeu ».
- **Icône originale**, un monogramme « PM » généré par `tools/make_icon.py`, sans image du jeu.
- `tools/build_exe.py` :
  - contrôle les licences ;
  - construit l'exécutable depuis un environnement verrouillé (`requirements-build.lock`, PyInstaller 6.22.3, empreintes exigées) ;
  - ajoute les licences et un `LISEZ-MOI.txt` ;
  - vérifie le contenu, lance l'auto-vérification, puis écrit `SHA256SUMS.txt`.
- Dans l'exécutable, aucune base V0.2 n'est recherchée à côté du programme : le dossier d'installation ne sert jamais de dossier de données.

### Lot K — Installateur par utilisateur (Inno Setup 6)
- `R6ProfileManager-0.5.0-setup.exe` (19,4 Mo), avec son empreinte `.sha256`.
  - Installation pour le compte courant, **sans droits administrateur**, dans `%LOCALAPPDATA%\Programs\R6 Profile Manager`.
  - Interface en français, Windows 10 ou plus récent, 64 bits.
  - Raccourci dans le menu Démarrer ; raccourci sur le bureau en option, non coché par défaut.
- Une **notice** est affichée avant l'installation : outil non officiel, hors ligne, emplacement des données, licences, absence de signature.
- **Mise à jour** par-dessus l'ancienne version : les bibliothèques précédentes sont retirées, les données restent.
- **Désinstallation** : le programme, le raccourci et l'entrée « Applications installées » sont retirés. Les données sont conservées, et le message de fin le dit.
- `tools/build_installer.py --test` enchaîne, en silence et dans un dossier temporaire :
  - une installation, puis une mise à jour ;
  - le contrôle des fichiers, du raccourci et de l'entrée « Applications installées » ;
  - l'auto-vérification de l'application installée ;
  - la désinstallation, puis le contrôle que tout a disparu et que le vrai dossier de données n'a pas changé d'un octet.
- Documentation : `docs/BUILD.md` (construction et débogage) et `docs/RELEASE_CHECKLIST.md` (contrôles manuels).

### Non fait, ou non vérifié
- **Pas de signature de code**, faute de certificat : SmartScreen avertit au premier lancement. Les empreintes SHA-256 sont publiées.
- **Non testés** : Windows 10, une machine sans Python, l'installateur lancé à la main (seul le mode silencieux est automatisé) et les écrans à haute densité. Ces points sont dans `docs/RELEASE_CHECKLIST.md`.
- **Pas de mise à jour automatique**, l'application restant entièrement hors ligne.

## V0.4.0 — Diagnostic, catalogue scellé, vue en cartes (2026-12-15)

260 tests passent, dont 49 nouveaux. 34 bugs ont été introduits volontairement, un à la fois, et les tests les détectent tous. Au premier passage, 3 passaient inaperçus ; les tests ont été renforcés :
- le mode diagnostic activé par défaut dans l'objet de mesure ;
- le réglage du mode ignoré au démarrage, car le test ne simulait pas un vrai redémarrage ;
- l'algorithme d'empreinte non contrôlé, car le cas testé était aussi refusé pour une autre raison.

Les tests ont aussi trouvé un vrai bug dans la vue en cartes, corrigé : changer d'opérateur pouvait planter quand la liste des armes se vidait.

Un test de la V0.3 dépendait de la date du jour : son horloge fixe était réglée au 14 décembre, et il a échoué le 15. Il part maintenant de l'heure réelle.

### Lot G — Profil de diagnostic (Q7, mesures de Q1)
- **Mode diagnostic**, désactivé par défaut, dans le nouvel onglet **Diagnostic**.
  - Activé, il mesure la durée de chaque étape du démarrage et de 11 opérations : recherches, affichage de la bibliothèque et du catalogue, imports et exports, catalogue, images, sauvegardes, restauration.
  - Chaque durée est notée dans le journal (`[diag] …`). Désactivé, il ne lit même pas l'horloge.
  - Le choix est gardé d'un lancement à l'autre ; une valeur inattendue en base vaut « désactivé ».
- **Page Diagnostic** : mémoire, temps processeur, durée du démarrage, nombre d'objets dans la base, place occupée par dossier, tableau des mesures.
- **Rapport texte**, affiché avant d'être copié ou enregistré. Rien n'est envoyé.
  - Il ne contient ni nom de preset, ni note, ni étiquette.
  - Les chemins sont abrégés (`<DONNÉES>`, `%LOCALAPPDATA%`, `%USERPROFILE%`). Le nom du compte Windows et celui de l'ordinateur sont masqués, y compris dans les 80 dernières lignes du journal jointes au rapport.
  - Par précaution, les noms de presets et d'étiquettes de 4 caractères ou plus sont aussi masqués dans ces lignes de journal.
- **Banc d'essai** `tools/benchmark.py` : 1 000 presets dans un dossier temporaire. Résultats sur la machine de test, en 4 passages :
  - mémoire : 85 Mo, pic 88 Mo, pour une limite Q1 de 200 Mo ;
  - ouverture de la fenêtre principale : 0,6 à 0,9 s ;
  - recherche dans l'interface : 44 à 80 ms selon la charge, pour une limite Q1 de 100 ms.

### Lot H — Catalogue scellé (Q9)
- Un fichier catalogue peut porter une **empreinte SHA-256 de son contenu** (bloc `integrity`). Elle est calculée sur une forme canonique : l'indentation et l'ordre des clés n'y changent rien.
- À l'import :
  - un fichier scellé puis modifié est refusé, et rien n'est importé ;
  - un fichier non scellé est signalé dans l'aperçu ;
  - l'aperçu affiche aussi l'empreinte du fichier lui-même, à comparer avec celle publiée par la source.
- Le catalogue livré est scellé. `tools/build_catalog.py` le scelle à chaque génération ; son contenu est identique à celui de la V0.3.
- `tools/seal_catalog.py` scelle n'importe quel catalogue après l'avoir validé comme à l'import.
- **Limite.** Une empreinte prouve que le contenu n'a pas changé depuis le scellement. Elle ne prouve pas qui l'a produit : ce n'est pas une signature à clé.

### Lot I — Vue en cartes du Catalogue
- **Vue « Cartes »**, affichée par défaut, et vue « Liste » (l'arbre existant). Le choix est mémorisé.
  - Les cartes d'opérateurs portent ton image ou un monogramme, le nom et le nombre d'armes.
  - Recherche par opérateur ou par arme, filtre par côté (nouveau, appliqué aussi à la liste) et par état des données.
- **Panneau de détail** : grande image, côté, état des données, sources, et armes en cartes avec leurs images.
  - Choix et retrait de l'image de l'opérateur et de l'arme sélectionnée.
  - Bouton **« Créer un preset »** : ouvre l'éditeur de la Bibliothèque avec l'opérateur choisi. Il demande d'abord confirmation si l'éditeur a des modifications non enregistrées. Il est désactivé pour un opérateur retiré.
- Aucune illustration du jeu n'est ajoutée.

## V0.3.0 — Lot F : Paramètres, restauration guidée, qualité (2026-12-14)

La V0.3 est complète : lots A à F.

211 tests passent, dont 27 nouveaux. Onze bugs ont été introduits volontairement, un à la fois, et les tests les ont tous détectés :
- tri invalide propagé ;
- nombre de sauvegardes non borné ;
- réglage ignoré au démarrage ;
- restauration acceptée hors du dossier des sauvegardes ;
- intégrité non contrôlée ;
- pas de retour arrière en cas d'échec ;
- cache du catalogue gardé après restauration ;
- tri non mémorisé ;
- chemin d'export écrit dans le journal ;
- module réseau importé ;
- restauration sans confirmation quand l'éditeur a des modifications non enregistrées.

Lors de ces vérifications, le test de sauvegarde endommagée s'est révélé trop facile : l'endommagement était déjà repéré par la simple lecture. Il a été refait pour que seul le contrôle d'intégrité puisse le voir.

### Fonctionnalités
- **Page Paramètres** (troisième onglet).
  - **Données** : emplacement et taille de la base, nombre de presets et de presets en corbeille, bouton pour ouvrir le dossier.
  - **Journal** : emplacement et contenu, bouton pour ouvrir le dossier.
  - **À propos** : versions de l'application, du catalogue, de Python, de PySide6, de Qt, de SQLite et de Windows.
- **Sauvegardes**, dans la même page.
  - Liste de toutes les sauvegardes : quotidiennes, avant mise à jour, manuelles et avant restauration. Chacune indique sa date, sa taille, son nombre de presets et la version de la base. Celles qui ne sont pas restaurables sont signalées, avec la raison.
  - Bouton « Sauvegarder maintenant ».
  - Nombre de sauvegardes quotidiennes gardées, réglable de 1 à 60. Il s'applique au démarrage suivant.
- **Restauration guidée.**
  - Elle demande une confirmation, et une autre si l'éditeur a des modifications non enregistrées.
  - L'état actuel est d'abord copié (type « Avant restauration »), donc une restauration peut toujours être annulée.
  - La sauvegarde est contrôlée avant tout : elle doit être dans le dossier de l'application, porter un nom reconnu, être une base SQLite intacte (contrôle d'intégrité complet) et ne pas venir d'une version plus récente de l'application.
  - Après la copie, la base est mise à jour vers la version actuelle. En cas d'échec, l'état précédent est remis.
  - Le catalogue livré est réinstallé si la sauvegarde en contient un plus ancien, et le cache est vidé. Toutes les pages relisent ensuite la base.
- **Tri de la bibliothèque mémorisé** d'un lancement à l'autre.

### Qualité
- **Q4, journal.** Les imports et exports de presets et l'application d'un catalogue sont journalisés, avec des nombres seulement. Un test vérifie que le nom, les notes, les étiquettes et le chemin d'export n'apparaissent jamais dans le journal.
- **Q5, dépendances.**
  - L'application ne dépend plus que de `PySide6-Essentials` (QtCore, QtGui, QtWidgets et les décodeurs d'images), au lieu de `PySide6` complet avec WebEngine, PDF, multimédia…
  - Le fichier `requirements.lock` fixe les versions exactes avec leurs empreintes SHA-256.
  - Vérification : installation depuis ce seul fichier dans un environnement neuf, avec empreintes exigées, puis la suite complète passe et l'application se lance réellement.
  - Les licences sont listées dans `docs/THIRD_PARTY_LICENSES.md`.
- **Q8, compatibilité.** `docs/COMPATIBILITY.md` indique les versions testées et ce qui ne l'est pas encore, et confirme qu'il n'y a aucune interaction avec d'autres logiciels.
- **Q10, hors ligne.**
  - Un test analyse le code de `app/` et refuse tout module réseau, Python ou Qt, ainsi que toute ouverture d'adresse qui ne serait pas un dossier local.
  - Un autre test bloque toutes les connexions et fait fonctionner l'ensemble : démarrage, interface, presets, images, export et import, sauvegarde et restauration.

### Technique
- Migration 8 : table `settings`. Chaque valeur est validée à la lecture : une valeur absente ou invalide redevient la valeur par défaut.
- `app/services/settings_service.py`, `app/services/backup_service.py`, `app/ui/settings_page.py`, `infra.backups.copy_database`.

## V0.3.0a5 — Lot E : images locales (2026-12-14)

184 tests passent, dont 29 nouveaux. Ils utilisent de vraies images PNG, JPEG et WebP, ainsi que des fichiers piégés : script, SVG avec script, exécutable, GIF, fichier vide ou tronqué, PNG portant une métadonnée de lieu.

Neuf bugs ont été introduits volontairement, un à la fois, et les tests les ont tous détectés :
- GIF accepté ;
- taille non contrôlée avant lecture ;
- métadonnées conservées ;
- pas de réduction à 2048 px ;
- le nettoyage supprime des images utilisées ;
- vignette recalculée à chaque affichage ;
- image associée à un preset en corbeille ;
- fichier écrit pour un élément inexistant ;
- image d'opérateur ignorée dans la liste.

Une 10ᵉ mutation n'a pas été retenue : réactiver l'autodétection de Qt ne change rien tant que la signature est contrôlée avant, car c'est une seconde barrière.

### Fonctionnalités
- **Image d'un preset.**
  - Dans l'éditeur, « Choisir une image… » et « Retirer l'image ». Comme le favori, le changement s'applique tout de suite, sans enregistrer le formulaire.
  - Ces boutons sont disponibles une fois le preset enregistré.
- **Image d'un opérateur ou d'une arme.**
  - Page Catalogue, clic droit sur la ligne.
  - L'image d'un opérateur sert aussi aux presets qui n'ont pas la leur.
- **Monogramme par défaut** : les initiales, sur un cadre aux couleurs de l'application.
- La liste des presets et le catalogue affichent des vignettes.
- Aucune illustration n'est fournie avec l'application : seules les images de l'utilisateur sont utilisées.

### Sécurité de l'import
- Le format est reconnu par la signature du fichier, jamais par son extension. Seuls PNG, JPEG et WebP sont acceptés. L'autodétection de Qt est coupée, car Qt sait aussi lire SVG, PDF ou TIFF.
- Taille maximale : 5 Mo, contrôlée avant toute lecture du fichier.
- Les dimensions sont lues avant le décodage. Au-delà de 8192 px de côté ou de 40 mégapixels, l'image est refusée. Au-delà de 2048 px, elle est réduite pendant le décodage.
- L'image est reconstruite à partir de ses seuls pixels, puis réencodée en PNG. Les métadonnées (EXIF, lieu, auteur, commentaires) sont supprimées. L'orientation EXIF est appliquée avant.
- Le fichier est nommé par l'empreinte SHA-256 de ce PNG, écrit sous un nom temporaire, puis renommé. Une même image n'est stockée qu'une fois.

### Ressources (Q1, Q2)
- Vignettes en 40, 96 et 160 px, créées à la première demande, gardées sur disque dans `images\thumbs\`, puis gardées en mémoire. Ce cache n'a jamais besoin d'être invalidé : une empreinte désigne toujours le même contenu.
- La liste charge toutes ses images en deux requêtes, et non une par ligne.

### Nettoyage
- Au démarrage, les images et vignettes qui ne sont plus utilisées sont supprimées, ainsi que les fichiers temporaires restés après une interruption. Seuls les fichiers au format exact du stockage sont concernés.
- Un preset en corbeille garde son image. À la suppression définitive, un déclencheur SQL retire l'association.

### Technique
- Migration 7 : table `entity_images` (opérateur, arme ou preset, empreinte contrôlée par une contrainte), et déclencheur de suppression.
- `app/infra/image_store.py`, `app/services/image_service.py`, `app/ui/images.py`.

## V0.3.0a4 — Lot D : historique, corbeille, sauvegarde quotidienne (2026-12-14)

155 tests passent, dont 21 nouveaux. Neuf bugs ont été introduits volontairement, un à la fois, et les tests les ont tous détectés :
- une version est créée même sans changement ;
- l'état d'origine d'un preset ancien n'est pas conservé ;
- la corbeille apparaît dans la liste ;
- la corbeille est purgée immédiatement ;
- la rotation des sauvegardes touche d'autres fichiers ;
- on peut restaurer la version d'un autre preset ;
- un import « Remplacer » ne récupère pas le preset de la corbeille ;
- l'historique s'ouvre sans demander de confirmation quand le formulaire a des modifications non enregistrées ;
- une restauration ne crée pas de nouvelle version.

### Fonctionnalités
- **Historique des versions.**
  - Chaque création, modification, duplication, import ou remplacement par import enregistre une version du preset. Une version contient : nom, opérateur, arme, accessoires, étiquettes et notes.
  - Un enregistrement sans changement ne crée pas de version.
  - Le favori n'est pas versionné.
  - Les 50 dernières versions de chaque preset sont conservées.
  - Pour un preset créé avant cette version, l'état d'origine est enregistré comme « Version initiale » juste avant sa première modification.
- **Fenêtre « Historique… »** (éditeur).
  - Liste datée des versions, avec leur origine.
  - Comparaison champ par champ avec le contenu actuel.
  - Bouton « Restaurer cette version ». Restaurer crée elle-même une nouvelle version, donc l'historique n'est jamais réécrit.
  - La version restaurée est revalidée avec le catalogue actuel. Si un accessoire n'est plus compatible, la restauration est refusée avec un message.
  - Si le formulaire a des modifications non enregistrées, l'application demande une confirmation avant d'ouvrir l'historique.
- **Corbeille.**
  - « Supprimer » met le preset à la corbeille. Il est caché de la liste, des filtres, des étiquettes et de l'export.
  - Le bouton « Corbeille (n) » ouvre la corbeille. On peut y restaurer un preset (avec son favori, ses étiquettes et son historique), le supprimer définitivement ou vider la corbeille. Les deux dernières actions demandent une confirmation.
  - Chaque élément affiche le nombre de jours restants.
  - Après 30 jours, les presets sont supprimés définitivement au démarrage suivant.
  - À l'import, un preset de la corbeille qui a le même identifiant est signalé. « Remplacer » le récupère ; « Ignorer » le laisse dans la corbeille.
- **Sauvegarde quotidienne (Q3).**
  - Au premier démarrage du jour, une copie de la base est écrite dans `backups\daily\r6_profiles-AAAA-MM-JJ.db`.
  - La copie est faite avant toute écriture du démarrage, avec l'API de sauvegarde SQLite. Elle est écrite sous un nom temporaire, contrôlée (`quick_check`), puis renommée.
  - Les 10 dernières sont gardées. Aucun autre fichier du dossier n'est touché.
  - Un échec n'empêche pas le démarrage. Il est journalisé et signalé dans la barre d'état.

### Technique
- Migration 6 : `presets.deleted_at` (avec index) et table `preset_revisions` (le contenu de chaque version est stocké en JSON ; une contrainte limite les origines autorisées ; les versions sont supprimées avec leur preset).
- `RevisionRepository` et `app/domain/history.py` (contenu d'une version, comparaison).
- `PresetRepository.delete` est remplacé par les méthodes de corbeille. Les autres méthodes de lecture ignorent la corbeille, sauf `get()` et `get_by_uuid()`.
- `app/infra/backups.py`, `app/ui/dialogs.py`.

## V0.3.0a3 — Lot C : favoris, étiquettes, tri, performances (2026-12-14)

134 tests passent, dont 26 nouveaux. Sept bugs ont été introduits volontairement, un à la fois, et les tests les ont tous détectés :
- le favori modifie la date de modification ;
- la recherche n'est plus différée ;
- le cache n'est jamais invalidé ;
- les étiquettes inutilisées ne sont pas supprimées ;
- un fichier v2 écrase le favori ;
- le tri par nom tient compte de la casse ;
- le cache renvoie sa propre liste.

### Fonctionnalités
- **Favoris.**
  - Le bouton « ☆ Ajouter aux favoris » de l'éditeur s'applique tout de suite, sans enregistrer le reste du formulaire.
  - Les presets favoris sont marqués d'une ★ dans la liste, et le bouton « ★ Favoris » n'affiche qu'eux.
  - Le favori ne change pas la date de modification.
  - Une copie de preset n'hérite pas du favori.
- **Étiquettes.**
  - Champ « Étiquettes » dans l'éditeur, valeurs séparées par des virgules : 10 au maximum, 30 caractères chacune.
  - Les doublons sont retirés sans tenir compte de la casse ni des accents.
  - Les étiquettes s'affichent sous la forme `#tag` dans la liste.
  - Un filtre par étiquette indique le nombre de presets pour chacune.
  - La recherche texte couvre aussi les étiquettes.
  - Une étiquette qui n'est plus utilisée disparaît.
- **Tri.**
  - Trois ordres : plus récents, nom et opérateur (puis arme, puis nom).
  - Les tris par nom et par opérateur ignorent les accents et la casse.
  - « Réinitialiser » remet les filtres à zéro sans changer le tri.
- **Recherche différée (Q1).** Une seule requête 200 ms après la dernière frappe, au lieu d'une requête par caractère.
- **Cache du catalogue (Q2).**
  - Les opérateurs, armes, entrées et informations du catalogue sont lus en base une seule fois entre deux imports.
  - Le cache est invalidé à chaque import, même si l'import échoue. L'aperçu ne l'invalide pas.
  - Chaque appel renvoie une copie de la liste, et des compteurs (succès, échecs, invalidations) servent au futur profil de diagnostic.

### Export / import
- **Schéma 3** : ajoute `favorite` et `tags`.
- Les fichiers v1 et v2 restent lisibles. Un fichier v2 n'apporte ni favori ni étiquette, et le remplacement par un fichier v2 conserve le favori existant.
- Les champs `favorite` et `tags` sont validés, et une entrée invalide est signalée sans bloquer les autres.

### Technique
- **Migration 5** : colonne `presets.is_favorite`, tables `tags` (clé de comparaison unique, sans casse ni accents) et `preset_tags`, toutes deux en suppression en cascade.
- `fold()` est désormais dans `app/domain/text.py`, pour que la validation ne dépende pas de l'infrastructure. `app.infra.db` la réexporte.

## V0.3.0a2 — Lot B : accessoires et compatibilités (2026-12-14)

108 tests passent, dont 24 nouveaux. Quatre bugs injectés volontairement dans le code des accessoires ont tous été détectés par les tests (pas de contrôle de compatibilité, pas de priorité au catalogue, mélange des origines, suppression d'une donnée sourcée).

### Données disponibles
Aucune liste d'accessoires n'est livrée : les sources publiques consultées le 2026-12-14 ne les publient pas.
- Ubisoft et SiegeGG ne listent que les armes de chaque opérateur.
- r6data.com redirige vers arenyze, dont l'API documentée n'expose aucune compatibilité.

Rien n'a été déduit ni supposé. L'application sait recevoir ces listes dès qu'une source fiable existe.

### Fonctionnalités
- **Quatrième catégorie « Sous le canon »**, en plus d'Optique, Canon et Poignée. Elle est prise en charge par l'éditeur, la recherche, la duplication et l'export/import. Les exports 0.2.1 restent lisibles.
- **Compatibilités par opérateur et arme.** Ubisoft indique que les optiques varient selon cette combinaison. Chaque compatibilité garde son origine :
  - **Catalogue sourcé** (schéma 2 du fichier catalogue) : la liste fait foi pour sa catégorie. Une valeur hors liste est refusée à l'enregistrement et à l'import de presets.
  - **Validé par toi** : la case « Mémoriser ces accessoires » de l'éditeur. Ce sont des suggestions, jamais des contraintes. Elles s'oublient par clic droit dans la page Catalogue.
  - Une catégorie sans liste reste en saisie libre, et l'éditeur l'indique.
- **Éditeur** : les champs d'accessoires proposent les valeurs connues, avec leur origine au survol. Une ligne indique d'où viennent les suggestions.
- **Bibliothèque** : filtre par accessoire, toutes catégories confondues, insensible à la casse et aux accents. Les accessoires d'un preset s'affichent au survol.
- **Mises à jour du catalogue** :
  - l'aperçu liste les combinaisons dont les accessoires changent ;
  - un accessoire validé par toi et confirmé par un catalogue devient une donnée sourcée ;
  - un preset devenu incompatible reste lisible, et un avertissement s'affiche à son ouverture.
- **Page Catalogue** : accessoires affichés sous chaque arme, triés dans l'ordre de l'éditeur, avec leur origine en couleur.

### Technique
- **Migration 4** : colonne `presets.underbarrel`, tables `attachments` et `link_attachments`. Une compatibilité est liée par clé étrangère au couple opérateur + arme, avec son origine, son statut et sa date.
- Le format catalogue passe au schéma 2, et le schéma 1 reste accepté. Les listes d'accessoires sont validées : catégories connues, 40 noms maximum, sans doublon, 60 caractères maximum.

## V0.3.0a1 — Lot A : catalogue sourcé (2026-12-14)

Tous les tests passent : 84 (28 nouveaux). Le test de l'aperçu a été validé par mutation : il échoue si l'aperçu écrit en base.

### Données
- **Catalogue complet** : 78 opérateurs (39 en Attaque, 39 en Défense), 117 armes, 317 associations opérateur-arme. Il remplace le jeu de démonstration.
- **Provenance** :
  - Ubisoft (site officiel, source de référence) et SiegeGG (recoupement), relevés le 2026-12-14.
  - Chaque opérateur conserve les URL de ses deux pages sources.
  - Une association donnée par les deux sources est « Vérifiée ». Une association donnée par Ubisoft seul est « À vérifier ». Une arme donnée par SiegeGG seul est exclue.
  - Bilan : 42 opérateurs entièrement vérifiés, 36 à vérifier, 279 associations sur 317 recoupées.
- Les relevés bruts sont dans `docs/sources/`. Le catalogue est régénéré par `tools/build_catalog.py`, et un test vérifie qu'il correspond exactement à ces relevés. Les divergences sont détaillées dans `docs/sources/DIVERGENCES.md`.
- Les accents des noms sont conservés (Jäger, Nøkk, Capitão, Tubarão, Skopós). La recherche les ignore.
- Gadgets et accessoires ne sont pas inclus (accessoires : lot B).

### Base de données
- **Migration 3** :
  - associations opérateur-arme avec statut et état actif ou retiré ;
  - armes actives ou retirées ;
  - sources par opérateur ;
  - table `catalog_info` (version, date de relevé, date d'installation) et `catalog_sources`.
- Une base V0.2.1 qui contient le jeu de démonstration passe au catalogue sourcé sans perte de presets (test dédié).

### Mises à jour du catalogue (Q9)
- Le catalogue livré avec l'application s'installe automatiquement s'il est plus récent que celui de la base.
- **Import d'un fichier catalogue** depuis la page Catalogue, avec validation stricte (données uniquement, sources en `https://`, 2 Mo maximum).
- **Aperçu des changements avant d'appliquer** : opérateurs ajoutés, modifiés, réactivés ou retirés, armes ajoutées, armes retirées d'un opérateur, presets concernés. L'aperçu exécute exactement les mêmes opérations dans une transaction annulée.
- **Rien n'est jamais supprimé.** Un opérateur ou une arme absents d'un nouveau catalogue sont retirés (désactivés). Les presets qui les utilisent restent valides, consultables et modifiables. Un élément qui réapparaît est réactivé.
- Un catalogue plus ancien que celui installé est signalé.

### Interface
- Page Catalogue :
  - version, nombre d'opérateurs vérifiés et à vérifier, sources, dates ;
  - statut en couleur ;
  - filtre par état des données (vérifié, à vérifier, retiré) ;
  - sources de chaque opérateur au survol ;
  - armes partagées signalées.
- Bibliothèque : les opérateurs et armes retirés restent proposés en fin de liste, avec la mention « retiré » ou « retirée ».
- Le formulaire de l'éditeur défile dans les petites fenêtres. Auparavant, les boutons recouvraient le champ Notes.

## V0.2.1 — Corrections de l'audit V0.2 (2026-12-14)

Tous les tests passent : 56. Les bugs D1 et U1 ont d'abord été reproduits sur le code V0.2 d'origine, puis couverts par des tests de non-régression. Ces tests ont été validés par mutation : ils échouent si on retire la correction.

### Installation
- **I1** `requirements.txt` contenait les caractères littéraux `\n` : pip refusait le fichier. Corrigé.
- Ajout de `requirements-dev.txt` (pytest, pytest-qt) et de `pytest.ini`.

### Données et persistance
- **I2** La base est désormais dans `%LOCALAPPDATA%\R6ProfileManager\` (réglable par `R6PM_DATA_DIR`). Une base V0.2 trouvée dans `<projet>/data/` est **copiée** au premier lancement. Elle n'est jamais déplacée ni écrasée.
- **D4** Migrations numérotées (`PRAGMA user_version`) : sauvegarde automatique avant migration dans `backups/`, une transaction par migration, contrôle des clés étrangères, retour arrière en cas d'échec. Une base plus récente que l'application est refusée.
- **D5** Migration 2 : relation plusieurs-à-plusieurs `operator_weapons`. Les armes de même nom et de même emplacement sont fusionnées et les presets remappés sans perte.
- **D3** Le catalogue de démonstration est un fichier de données (`app/resources/demo_catalog.json`), inséré par nom et marqué « démonstration ».
- **D6** Chaque opération ouvre et **ferme** sa connexion (la V0.2 laissait des connexions ouvertes).
- **D10** Un opérateur ou une arme utilisés par un preset ne peuvent plus être supprimés (`ON DELETE RESTRICT`).
- Colonnes de traçabilité : `data_status` (démo / à vérifier / vérifié), `source_name`, `source_url`, `verified_at`, `is_active`, `icon_path`.
- **D8** Dates en ISO 8601 UTC, converties pendant la migration et affichées en heure locale.

### Presets
- **D1** Ouvrir puis enregistrer un preset dont l'opérateur ou l'arme sont introuvables le rattachait **en silence** à un autre opérateur ou une autre arme. Ce n'est plus possible : un avertissement s'affiche et l'enregistrement est refusé tant que la référence n'est pas corrigée.
- **D2** Règle métier : l'arme doit être associée à l'opérateur.
- **D7** Modifier un preset supprimé lève une erreur au lieu d'un faux succès.
- **D9** La recherche traite `%` et `_` littéralement. Elle ignore les accents et la casse.
- Validation : nom de 1 à 80 caractères, accessoires de 60 caractères maximum, notes de 2000 caractères maximum, caractères de contrôle supprimés.
- Duplication : noms uniques « (copie) », « (copie 2) »…

### Import / export
- **X1** Format v2 portable : opérateur et arme référencés **par nom** (plus d'identifiants SQLite), uuid stable par preset, version de l'application et date d'export.
- **X2–X4** Validation stricte de chaque entrée (types, références, uuid, dates). Les entrées invalides sont listées avec leur motif et ne sont jamais écrites. Les messages d'erreur sont lisibles.
- **X5** Analyse avant écriture, résumé, détection des doublons (par uuid ou contenu identique) et stratégie explicite : ignorer, remplacer ou ajouter.
- **X6** Taille limitée : 2 Mo et 5000 presets.
- **X8** Export des seuls presets affichés quand des filtres sont actifs.
- Écriture d'export atomique. Import en une seule transaction. Le format v1 reste lisible mais il est signalé.

### Interface
- **U1** Recliquer sur un preset après « Nouveau » le recharge.
- **U2** Confirmation avant de perdre des modifications non enregistrées (changement de preset, Nouveau, Dupliquer, fermeture).
- **U4** Le catalogue se rafraîchit après un import.
- **U5** Filtres liés (côté → opérateur → arme), filtre par arme, bouton Réinitialiser, état vide explicite, compteur.
- **U6** Message de statut temporaire, libellés en français, version et chemin de la base dans le pied de page.
- **U7** Longueurs maximales appliquées aux champs.
- **U8** Plus aucune requête SQL dans les widgets (architecture domaine / repositories / services / ui).
- **U9** Journal tournant `logs/app.log` et gestionnaire d'erreurs global.
- Page Catalogue : arborescence côté → opérateur → armes, armes partagées signalées, état des données, recherche.
- Thème : fond des libellés rendu transparent dans les panneaux (défaut hérité de la V0.2). États désactivés.

### Retiré
- **U3** Onglet « Détection » : son bouton Confirmer était décoratif. La reconnaissance visuelle n'est pas développée (voir `docs/TECHNICAL_SPEC.md` §9). `app/detection.py` n'est plus utilisé par l'application.
- `app/database.py` et l'ancien `app/main_window.py` sont remplacés par les nouveaux modules.

## V0.2
- Thème Midnight avec accent bleu électrique.
- Navigation supérieure par onglets.
- Recherche et filtres de presets.
- Création, modification, duplication et suppression.
- Import/export JSON versionné.
- Onglet Détection en mode manuel.
- Onglet Catalogue de démonstration.

## Dossier de passation 1.0
- Ajout de `docs/CLAUDE_CODE_HANDOFF.md`.
- Description de l'état réel, de l'architecture cible, des exigences, des tests et de la feuille de route.
