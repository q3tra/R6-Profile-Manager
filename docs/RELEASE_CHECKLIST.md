# Liste de contrôle avant publication

À cocher pour chaque version. Une case cochée = vérifiée sur une vraie machine, pas supposée.

## Construction (automatique)
- [ ] `pytest` passe dans un environnement neuf installé depuis `requirements.lock` (`--require-hashes`).
- [ ] `tools/build_exe.py --out <chemin court>` se termine par « construit et vérifié » (auto-vérification incluse).
- [ ] `tools/build_installer.py --out <même chemin> --test` se termine par « Test de l'installateur réussi ».
- [ ] `__version__`, `CHANGELOG.md` et le nom de l'installateur portent le même numéro.
- [ ] Le `.sha256` de l'installateur est publié à côté de lui.

## Machine propre (manuel)
Sur un Windows sans Python, par exemple une machine virtuelle neuve ou le Bac à sable Windows.

| Contrôle | Windows 11 | Windows 10 (22H2) |
|---|---|---|
| L'empreinte SHA-256 de l'installateur correspond | | |
| L'avertissement SmartScreen est le seul : « Informations complémentaires » → « Exécuter quand même » | | |
| L'installation se fait sans demande de droits administrateur | | |
| La notice (non officiel, hors ligne, données, licences) est affichée | | |
| Le raccourci du menu Démarrer lance l'application ; le raccourci bureau n'existe que si la case est cochée | | |
| Premier lancement : 78 opérateurs, aucune erreur, journal dans `%LOCALAPPDATA%\R6ProfileManager\logs` | | |
| Créer un preset avec une image, fermer, rouvrir : tout est là | | |
| `R6ProfileManager.exe --self-test %TEMP%\r6pm-test` renvoie 0 | | |
| Mise à jour : installer la nouvelle version par-dessus l'ancienne, les presets sont conservés | | |
| Désinstallation depuis « Applications installées » : le programme disparaît, le message indique que les données sont conservées, le dossier de données est intact | | |
| L'antivirus intégré (Microsoft Defender) ne signale rien ; sinon, noter le nom de la détection | | |

## Affichage (manuel)
| Mise à l'échelle Windows | 100 % | 125 % | 150 % | 200 % |
|---|---|---|---|---|
| Textes lisibles, rien de coupé (Bibliothèque, Catalogue en cartes, Paramètres, Diagnostic) | | | | |
| Icône nette dans la barre des tâches et le menu Démarrer | | | | |

## Après publication
- [ ] Noter dans `docs/COMPATIBILITY.md` les systèmes réellement testés et la date.
