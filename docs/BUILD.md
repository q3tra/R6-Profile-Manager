# Construire l'exécutable et l'installateur

## Prérequis
- Windows 10 ou 11, 64 bits.
- Python 3.12, 64 bits.
- Inno Setup 6, pour l'installateur seulement : `winget install JRSoftware.InnoSetup`. Le script cherche `ISCC.exe` dans `%LOCALAPPDATA%\Programs\Inno Setup 6` puis dans Program Files. La variable `ISCC` peut aussi indiquer son chemin.
- Les textes de licence dans `packaging/licenses/` : `lgpl-3.0.txt` et `gpl-3.0.txt` (gnu.org), `python-LICENSE.txt` (le fichier `LICENSE.txt` de l'installation Python). Sans eux, la construction est refusée.

## Environnement de construction
Il est installé uniquement depuis les fichiers verrouillés, avec les empreintes exigées :

```powershell
py -3.12 -m venv C:\build\venv
C:\build\venv\Scripts\python.exe -m pip install --require-hashes -r requirements.lock -r requirements-build.lock
```

`requirements-build.lock` fixe PyInstaller 6.22.3 et ses dépendances. Pour le régénérer :
`pip-compile --generate-hashes --strip-extras --no-emit-index-url --allow-unsafe --output-file=requirements-build.lock requirements-build.txt`.

## Construire
**Utilise un dossier de sortie au chemin court.** Windows refuse de charger une DLL dont le chemin dépasse 260 caractères ; l'exécutable s'arrête alors avant même d'écrire son journal (« Nom de fichier ou extension trop long »).

```powershell
C:\build\venv\Scripts\python.exe tools\build_exe.py --out C:\build\r6pm
C:\build\venv\Scripts\python.exe tools\build_installer.py --out C:\build\r6pm --test
```

`build_exe.py` :
1. vérifie les textes de licence ;
2. écrit la ressource de version Windows (« outil non officiel », sans nom d'éditeur de jeu) ;
3. lance PyInstaller (`packaging/r6pm.spec`) en mode dossier, sans console ni UPX ;
4. ajoute `licenses/`, `THIRD_PARTY_LICENSES.md` et `LISEZ-MOI.txt` ;
5. vérifie le contenu :
   - exécutable, catalogue, licences ;
   - aucun module Qt inutile (réseau, QML, PDF, SVG…), aucune bibliothèque TLS ;
   - seuls les décodeurs JPEG, WebP et ICO (PNG est intégré) ;
   - aucune base ni aucun journal ;
   - chemins internes de 140 caractères au plus ;
6. lance `R6ProfileManager.exe --self-test` dans un dossier temporaire ;
7. écrit `SHA256SUMS.txt`.

Il s'arrête au premier problème.

`build_installer.py` compile `packaging/installer.iss` et écrit `R6ProfileManager-<version>-setup.exe` avec son `.sha256` dans `<sortie>\installer`.

Avec `--test`, il fait pour le compte courant, en silence et dans un dossier temporaire :
- une installation puis une seconde par-dessus, qui simule une mise à jour ;
- la vérification de l'exécutable, du désinstalleur, des licences, du raccourci du menu Démarrer et de l'entrée « Applications installées » ;
- l'auto-vérification de l'application installée ;
- la désinstallation, puis le contrôle que tout a disparu et que le dossier de données réel (`%LOCALAPPDATA%\R6ProfileManager`) n'a pas changé d'un octet.

Si l'application est déjà installée pour ce compte, le test refuse de s'exécuter.

## Déboguer un exécutable qui ne démarre pas
L'exécutable est fenêtré : ses erreurs de démarrage n'apparaissent nulle part. Construis une variante avec console :

```powershell
$env:R6PM_BUILD_CONSOLE = "1"
C:\build\venv\Scripts\python.exe -m PyInstaller --noconfirm --distpath C:\build\dbg --workpath C:\build\dbgwork packaging\r6pm.spec
Remove-Item Env:R6PM_BUILD_CONSOLE
C:\build\dbg\R6ProfileManager\R6ProfileManager.exe --self-test C:\build\dbgdata
```

## Icône
L'icône de l'application est celle créée par l'utilisateur (V0.8). `python tools/make_icon.py --from <icône.ico>` la remplace : la structure du fichier est vérifiée (entrées PNG lisibles, tailles 16, 32, 48 et 256 obligatoires), puis `packaging/app.ico` et `app/resources/app_icon.png` (256 px) sont écrits. Rien n'est modifié si une vérification échoue. `--monogram` régénère l'ancien monogramme « PM ».

Accessoires : `python tools/extract_r6data.py <dossier>` lit les sources de R6Data téléchargées au commit figé, sans exécuter de code du dépôt. Il produit `docs/sources/r6data_<date>.json` et `app/resources/image_sources/r6data_attachments.json`. `python tools/build_catalog.py` regénère ensuite le catalogue livré.
