# Plan V0.5 (2026-12-15) — exécutable et installateur Windows

Ce plan suit la V0.4.0 (lots G à I). Les lots de cette version continuent la numérotation : J et K.

## Lot J — Exécutable autonome (PyInstaller, mode dossier)
1. **Outils de construction épinglés.** `requirements-build.txt` donne les bornes ; `requirements-build.lock` fixe les versions avec leurs empreintes, en plus de `requirements.lock`.
2. **Fichier de construction** `packaging/r6pm.spec`, en mode dossier (`--onedir`) et non en fichier unique :
   - démarrage plus rapide, aucune extraction dans un dossier temporaire à chaque lancement ;
   - et surtout, les bibliothèques Qt restent des fichiers séparés et remplaçables, comme l'exige la LGPL.
   - Fenêtre sans console. Seuls les modules Qt utilisés et les décodeurs d'images nécessaires (PNG, JPEG, WebP, ICO) sont inclus.
   - Le catalogue livré est inclus.
   - Informations de version Windows. Elles indiquent « outil non officiel » : aucun nom ni logo d'éditeur de jeu.
   - Icône originale (monogramme « PM »), générée par script.
3. **Mode d'auto-vérification** `--self-test <dossier>`, sans fenêtre visible. Il :
   - crée une base dans le dossier donné ;
   - installe le catalogue et construit la fenêtre ;
   - vérifie les décodeurs d'images et l'absence de module réseau ;
   - écrit un rapport JSON, puis quitte avec un code d'erreur s'il trouve un problème.
   Il sert à tester l'exécutable construit, puis l'application installée.
4. **Script** `tools/build_exe.py`, qui :
   - construit l'exécutable ;
   - copie les licences (`licenses/`) ;
   - lance l'auto-vérification de l'exécutable produit ;
   - écrit `SHA256SUMS.txt`.
- *Tests :* auto-vérification en mode source (pytest), contenu du dossier construit (licences, catalogue, absence de modules inutiles), démarrage réel de l'exécutable.

## Lot K — Installateur par utilisateur (Inno Setup 6)
1. Script `packaging/installer.iss` :
   - installation **sans droits administrateur**, dans `%LOCALAPPDATA%\Programs\R6 Profile Manager` ;
   - raccourci dans le menu Démarrer, raccourci sur le bureau en option ;
   - interface en français ;
   - Windows 10 ou plus récent, 64 bits ;
   - les avis de licence sont affichés avant l'installation.
2. **Désinstallation** : elle retire le programme et **garde tes données** (`%LOCALAPPDATA%\R6ProfileManager`), et elle le dit.
3. **Vérification** : installation silencieuse dans un dossier de test, auto-vérification de l'application installée, désinstallation silencieuse, puis contrôle que le programme a disparu et que les données sont restées.
4. **Liste de vérification de publication** (`docs/RELEASE_CHECKLIST.md`) pour ce qui ne peut pas être testé ici : Windows 10, machine neuve, écrans à haute densité.

## Limites connues dès maintenant
- **Pas de signature de code** : il n'y a pas de certificat. Windows SmartScreen affichera un avertissement au premier lancement. Les empreintes SHA-256 sont publiées à côté de l'installateur.
- **Pas de mise à jour automatique** : on installe la nouvelle version par-dessus l'ancienne, et les données sont gardées.

## Version
0.5.0 à la fin des deux lots.

## État (2026-12-15) : lots J et K terminés, version 0.5.0
Écarts par rapport au plan, et ce qu'ils ont appris :
- **Dossier de construction au chemin court** (`--out`). Le premier exécutable, construit dans le dossier du projet, ne démarrait pas : le chemin de `python312.dll` dépassait 260 caractères. `verify_dist` refuse désormais tout chemin interne de plus de 140 caractères. Cela laisse de la marge sous `%LOCALAPPDATA%\Programs`, et la cause est documentée dans `docs/BUILD.md`.
- **Contenu allégé** de 83,6 Mo à environ 61 Mo, sans perte de fonction :
  - retrait d'`opengl32sw.dll` (19,7 Mo, OpenGL logiciel non utilisé) ;
  - retrait de TLS (`libssl`, `_ssl`), de Qt6Svg et des extensions Qt tactiles, de styles et d'icônes SVG ;
  - seule la plateforme `qwindows` est gardée.
- **Mise à jour testée** : le test de l'installateur installe deux fois au même endroit avant de désinstaller. Pendant une mise à jour, l'installateur efface d'abord `{app}\_internal`, pour qu'aucune bibliothèque de l'ancienne version ne reste ; il ne touche jamais au dossier de données.
- **Variante console** (`R6PM_BUILD_CONSOLE=1`) pour déboguer un exécutable qui ne démarre pas.
- Le test de l'installateur refuse de s'exécuter si l'application est déjà installée pour le compte, pour ne pas toucher à une vraie installation.
