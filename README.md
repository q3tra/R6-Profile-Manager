# R6 Profile Manager — V0.9.0

Application Windows locale de gestion de loadouts et de presets : opérateurs, armes, accessoires, notes, étiquettes et images. Outil non officiel, sans lien avec l'éditeur du jeu.

## Installation avec l'installateur (Windows 10 ou 11, 64 bits)
1. Vérifie l'empreinte de `R6ProfileManager-0.9.0-setup.exe` avec celle du fichier `.sha256` publié à côté :
   ```powershell
   Get-FileHash .\R6ProfileManager-0.9.0-setup.exe -Algorithm SHA256
   ```
2. Lance l'installateur. Il n'est pas signé : Windows SmartScreen peut afficher « Windows a protégé votre ordinateur ». Clique sur « Informations complémentaires », puis sur « Exécuter quand même », seulement si l'empreinte correspond.
3. L'installation se fait pour ton compte seulement, sans droits administrateur, dans `%LOCALAPPDATA%\Programs\R6 Profile Manager`. Le raccourci sur le bureau est en option.

- **Mise à jour** : dans **Paramètres**, clique sur « Rechercher une mise à jour » (à partir de la 0.9). L'application lit la dernière version publiée sur [GitHub](https://github.com/q3tra/R6-Profile-Manager/releases) et ne propose qu'une version plus récente. Après ton accord, elle télécharge l'installateur, vérifie sa taille et son empreinte SHA-256, se ferme et l'ouvre. Tu peux aussi installer une version par-dessus l'ancienne à la main. Dans les deux cas, tes données sont conservées.
- **Désinstallation** : passe par « Applications installées » de Windows. Le programme est retiré ; tes données (`%LOCALAPPDATA%\R6ProfileManager`) restent, et tu peux supprimer ce dossier toi-même.
- **Vérifier une installation** sans ouvrir de fenêtre : `R6ProfileManager.exe --self-test <dossier vide>`, avec `--online` pour tester aussi le téléchargement d'une icône. Le résultat est écrit dans `self-test.json`, et le code de sortie vaut 0 si tout est bon.

Pour construire l'exécutable et l'installateur, voir `docs/BUILD.md`. Avant chaque publication, suis `docs/RELEASE_CHECKLIST.md`.

## Lancer depuis le code source (Windows, PowerShell)
1. Installe Python 3.12. C'est la version testée, voir `docs/COMPATIBILITY.md`.
2. Depuis ce dossier :
   ```powershell
   py -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install --require-hashes -r requirements.lock
   python main.py
   ```
   `requirements.lock` fixe les versions exactes et vérifie l'empreinte SHA-256 de chaque paquet téléchargé. `requirements.txt` ne donne que les bornes de compatibilité.

> Si l'import de PySide6 échoue avec « Nom de fichier ou extension trop long », le chemin du projet est trop long pour Windows. Place l'environnement virtuel dans un chemin court (par exemple `C:\dev\r6pm-venv`).

## Tests
```powershell
pip install -r requirements-dev.txt
pytest
```

## Données
Tout est dans `%LOCALAPPDATA%\R6ProfileManager\`. Pour utiliser un autre dossier, définis la variable `R6PM_DATA_DIR` avant de lancer l'application. La page **Paramètres** affiche ces emplacements et ouvre les dossiers.
- **Base** : `r6_profiles.db`, qui contient les presets, l'historique, la corbeille, le catalogue et les réglages.
- **Sauvegardes** (`backups\`) :
  - avant chaque mise à jour de la base ;
  - une fois par jour au démarrage, dans `daily\`, avec un nombre de copies gardées réglable dans Paramètres (10 par défaut) ;
  - à la demande, dans `manual\`.
  
  Pour restaurer, ouvre Paramètres, choisis la sauvegarde et clique sur « Restaurer cette sauvegarde… ». L'état actuel est d'abord copié (type « Avant restauration »), donc une restauration peut toujours être annulée.
- **Historique** : chaque preset garde ses 50 dernières versions (bouton « Historique… » de l'éditeur).
- **Corbeille** : un preset supprimé reste récupérable 30 jours (bouton « Corbeille »).
- **Images** (`images\`) : converties en PNG et nommées par leur empreinte SHA-256. Les vignettes sont dans `images\thumbs\`.
  - Pour un preset, ajoute l'image depuis l'éditeur. Pour un opérateur ou une arme, utilise les boutons « Image… » du détail en vue Cartes, ou un clic droit en vue Liste, dans la page Catalogue.
  - Formats acceptés : PNG, JPEG et WebP, 5 Mo maximum. Aucune illustration n'est fournie : utilise tes propres images.
- **Journal** (`logs\app.log`) : 4 fichiers de 1 Mo au plus. Il contient des nombres et des noms de fichiers techniques, jamais le nom ni le contenu de tes presets.
- Une base V0.2 située dans `data/` à côté du code est copiée au premier lancement (lancement depuis le code source uniquement).

## Diagnostic
- L'onglet **Diagnostic** montre la mémoire, le temps processeur, la durée du démarrage, le nombre d'objets et la place occupée.
- Le **mode diagnostic**, désactivé par défaut, mesure en plus la durée des opérations (recherches, imports et exports, images, sauvegardes) et la note dans le journal. Désactive-le quand tu n'en as plus besoin.
- Le **rapport** est un texte à joindre à une demande d'aide. Il ne contient ni nom de preset, ni note, ni étiquette, et ton nom de compte Windows est masqué. Il est affiché avant d'être copié ou enregistré : rien n'est envoyé.
- `python tools/benchmark.py` mesure les performances avec 1 000 presets dans un dossier temporaire, sans toucher à ta base.

## Catalogue
- **Compléter les images manquantes** (bouton en haut de la page Catalogue) :
  - **Opérateurs** : icônes du projet communautaire r6operators (licence MIT), téléchargées depuis cdn.jsdelivr.net. Avec « Rechercher une mise à jour », ce sont les deux seules fonctions qui utilisent Internet, et seulement quand tu cliques. Aucune donnée personnelle n'est envoyée.
  - **Armes** : visuels du dépôt communautaire [r6-loadout-db](https://github.com/Bmat9000/r6-loadout-db), au commit figé `a762b97`, téléchargés depuis cdn.jsdelivr.net. 115 armes sur 117 ; MBZ-19 et XK23 n'y sont pas. L'association utilise les identifiants de `data/weapons.json`, recoupés avec les équipements des opérateurs (`tools/map_r6_loadout_db.py`), et non une ressemblance de noms. Le code du dépôt est sous MIT, mais les images sont des visuels du jeu, propriété d'Ubisoft : elles restent sur ton PC, pour ton usage personnel, et ne sont jamais livrées avec l'application.
  - **Accessoires** : les 25 icônes de R6Data (viseurs, bouches, poignées, laser), associées par catégorie et nom exacts, puisque les listes viennent du même relevé. Elles s'affichent dans les listes de l'éditeur et dans la vue Liste du catalogue.
  - **Dossier local** (optionnel) : tes propres images, associées automatiquement par leur nom de fichier (« L85A2.png », « Jäger.jpg », sous-dossiers compris).
  - Avant tout import, la fenêtre affiche le nombre d'images manquantes, trouvées et importées, les éléments introuvables, les erreurs, et un aperçu de chaque image. Quand plusieurs images correspondent, tu choisis.
  - Une image déjà présente n'est jamais remplacée. Tu peux toujours en changer avec le bouton « Image… ».
  - Chaque fichier est contrôlé comme à l'import manuel : vrai format, taille, dimensions, fichier abîmé, page web reçue à la place d'une image. Les icônes SVG sont filtrées : aucun script, aucun fichier ni aucune adresse externe.
  - Les résultats sont gardés en cache (`cache\images`) : 30 jours pour les images trouvées, 7 jours pour les absences et les refus. Ce dossier peut être supprimé sans perte.
- La page Catalogue a deux vues : **Cartes** (grille d'opérateurs et détail avec leurs armes) et **Liste** (arbre). Depuis le détail, « Créer un preset » ouvre l'éditeur avec l'opérateur choisi.
- `app/resources/r6_catalog.json` contient 78 opérateurs et leurs armes. Ils ont été relevés le 2026-12-14 sur le site officiel d'Ubisoft et recoupés avec SiegeGG. Chaque entrée indique ses sources et son statut (vérifié ou à vérifier).
- Pour mettre à jour le catalogue :
  1. ajoute de nouveaux relevés datés dans `docs/sources/` ;
  2. adapte les constantes de `tools/build_catalog.py` ;
  3. lance `python tools/build_catalog.py`, puis relis `docs/sources/DIVERGENCES.md` ;
  4. lance `pytest`.
- Un fichier catalogue peut aussi être importé depuis la page Catalogue. L'application montre d'abord un aperçu des changements. Rien n'est supprimé : les éléments absents sont seulement retirés, et les presets restent valides.
- **Catalogue scellé.** Un fichier peut porter l'empreinte SHA-256 de son contenu : `python tools/seal_catalog.py catalogue.json` l'ajoute, après avoir validé le fichier. Un fichier scellé puis modifié est refusé à l'import, et un fichier non scellé est signalé dans l'aperçu. L'aperçu affiche aussi l'empreinte du fichier, à comparer avec celle publiée par sa source. Une empreinte prouve que le contenu n'a pas changé, pas qui l'a produit. Le catalogue livré est scellé.
- **Accessoires (schéma 2).** Chaque arme d'un opérateur peut porter des listes sourcées, par exemple `"attachments": {"optic": [...], "barrel": [...], "grip": [...], "underbarrel": [...]}`. Quand une catégorie a une liste, l'éditeur n'accepte que ses valeurs pour cette combinaison. Une catégorie sans liste reste en saisie libre.
- **Accessoires mémorisés.** La case « Mémoriser ces accessoires » de l'éditeur enregistre les accessoires saisis comme validés par toi pour l'opérateur et l'arme choisis. Ils sont ensuite proposés comme suggestions. Pour en oublier un, fais un clic droit dans la page Catalogue.

## Architecture
```
app/
  domain/        objets métier, erreurs, validation, historique (sans Qt ni SQL)
  infra/         chemins, SQLite, migrations, sauvegardes, stockage des images, journal
  repositories/  requêtes SQL (catalogue, presets, versions, accessoires)
  services/      règles métier : catalogue, presets, import/export, images, réglages, sauvegardes, diagnostic
  ui/            fenêtre, pages Bibliothèque, Catalogue (liste et cartes), Paramètres et Diagnostic, thème
  resources/     catalogue livré (JSON), icône
  selftest.py    auto-vérification (--self-test)
packaging/       fichier PyInstaller, script Inno Setup, icône, notice, textes de licence
tools/           construction (catalogue, scellement, icône, exécutable, installateur), banc d'essai
tests/           pytest + pytest-qt
docs/            spécification, plans, construction, publication, compatibilité, licences, sources du catalogue
```

## Limites connues
- **Catalogue** : 36 opérateurs sur 78 ont au moins une arme non recoupée (statut « À vérifier »). Le jeu évolue à chaque saison : vérifie la date du relevé.
- **Accessoires** : aucune liste n'est livrée, car aucune source publique consultée ne les publie par opérateur et arme. Les suggestions viennent d'un catalogue importé (schéma 2) ou de ce que tu as mémorisé.
- **Images** : elles ne sont incluses ni dans l'export JSON ni dans les sauvegardes. Pour les conserver, copie le dossier `images\` avec la base.
- **Installateur non signé** : il n'y a pas de certificat de signature de code, d'où l'avertissement SmartScreen. Les empreintes SHA-256 sont publiées à la place.
- **Mises à jour à la demande** : rien n'est vérifié au démarrage. L'empreinte SHA-256 est publiée à côté de l'installateur, sur le même compte GitHub : elle détecte un fichier abîmé ou remplacé en route, pas un compte piraté. L'installateur n'est pas signé.
- **Testé sur Windows 11 seulement** : Windows 10, une machine neuve et les écrans à haute densité sont dans `docs/RELEASE_CHECKLIST.md`, à vérifier à la main.
- **Catalogue scellé** : l'empreinte garantit l'intégrité, pas l'auteur. Ce n'est pas une signature à clé.
- **Accessoires** : listes par opérateur et par arme relevées dans [R6Data](https://github.com/danielwerg/r6data) (MIT), au commit `b9f0285` du 30/10/2026, relevé le 15/12/2026. Elles couvrent 265 des 317 couples opérateur + arme, et chaque opérateur concerné cite la source de son fichier. Restent sans liste : 7 opérateurs récents absents de R6Data (Striker, Sentry, Skopós, Denari, Rauora, Noor, Solid Snake), soit 28 liens, et 24 liens d'armes ajoutées depuis aux équipements (détail dans `docs/sources/DIVERGENCES.md`). Une seule source, donc statut « à vérifier » : les listes sont proposées dans l'éditeur, mais une autre saisie reste possible.
- **Gadgets** : pas encore dans l'application.
- **Interactions** : l'application n'interagit avec aucun autre logiciel ni avec le jeu, et n'envoie aucune entrée clavier ou souris. Elle ne se connecte à Internet que pour « Compléter les images manquantes » et « Rechercher une mise à jour », à ta demande. Voir `docs/COMPATIBILITY.md`.
