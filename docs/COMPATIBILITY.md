# Compatibilité — R6 Profile Manager (exigence Q8)

*Relevé le 2026-12-14 pour la version 0.3.0, mis à jour le 2026-12-15 pour les versions 0.5.0 et 0.6.0.*

## Ce qui a été testé

| Élément | Version | Comment |
|---|---|---|
| Windows | 11 Professionnel pour les Stations de travail, 10.0 build 26300 | Suite de tests complète et lancement réel de l'application |
| Python | 3.12.10 (64 bits) | |
| PySide6-Essentials / shiboken6 | 6.12.1 | Installés uniquement depuis `requirements.lock`, empreintes exigées (`--require-hashes`), dans un environnement neuf : la suite complète passe et l'application se lance |
| Qt | 6.12.1 | Fourni par PySide6-Essentials |
| SQLite | 3.49.1 | Livré avec Python |
| pytest / pytest-qt (tests uniquement) | 9.2.0 / 4.5.0 | |
| PyInstaller (construction uniquement) | 6.22.3 | Exécutable en mode dossier : auto-vérification réussie et lancement réel (fenêtre ouverte, 86 Mo de mémoire) |
| Recherche d'images | 0.6.0 | Essai réel le 2026-12-15 : 78 icônes d'opérateurs sur 78 trouvées et importées, 154 fichiers en 15 s, puis 0 téléchargement à la recherche suivante (cache). L'exécutable construit télécharge en HTTPS (`--self-test --online`) |
| Inno Setup (construction uniquement) | 6.7.3 | Installateur testé en silence pour le compte courant : installation, mise à jour, auto-vérification, désinstallation |

Les tests d'interface s'exécutent sans affichage (`QT_QPA_PLATFORM=offscreen`). L'application a aussi été lancée réellement : migrations, sauvegarde du jour et installation du catalogue se font sans erreur.

## Non testé à ce jour
- **Windows 10** et une **installation Windows 11 neuve**, sans Python préinstallé. L'exécutable embarque Python, donc il ne devrait pas en dépendre, mais ce n'est pas vérifié : la machine de test a Python. À faire à la main avec `docs/RELEASE_CHECKLIST.md`.
- **L'installateur lancé à la main**, avec ses écrans et l'avertissement SmartScreen : seul le mode silencieux a été testé automatiquement.
- **Écrans à haute densité** (mise à l'échelle 150 % et plus) : Qt gère la mise à l'échelle, mais aucune capture n'a été vérifiée.
- **Python 3.13 et plus** : les bornes de `requirements.txt` l'autorisent, mais rien n'a été vérifié.

## Interactions avec d'autres logiciels
**Aucune.** En détail :
- **Rainbow Six Siege** : aucune lecture ni écriture de sa mémoire, aucune injection de code, aucun contournement de l'anti-triche, aucune lecture de ses fichiers.
- **Clavier et souris** : l'application n'envoie aucune entrée et n'en intercepte aucune. Elle ne pose aucun raccourci global.
- **Logiciels de périphériques et de macros** (Logitech G HUB, Razer Synapse, SteelSeries GG, Corsair iCUE, etc.) : aucune intégration, aucun fichier lu ou écrit.
- **Réseau** : aucune télémétrie, rien au démarrage. Deux fonctions se connectent, et seulement quand l'utilisateur les lance. « Rechercher une mise à jour » lit `api.github.com/repos/q3tra/R6-Profile-Manager/releases/latest`, puis télécharge l'installateur et son fichier `.sha256` depuis `github.com` (redirection vers `release-assets.githubusercontent.com` ou `objects.githubusercontent.com`), après accord. Elle vérifie la taille, l'empreinte et l'en-tête d'exécutable avant tout lancement. Autre fonction : « Compléter les images manquantes » télécharge des icônes SVG depuis `cdn.jsdelivr.net` en HTTPS (paquets npm `@zerobertoo/r6operators` 2.0.0 et `r6operators` 2.12.0, versions figées). La requête ne contient que l'adresse de l'icône et l'en-tête `User-Agent: R6ProfileManager/<version>`. Un test refuse tout import de module réseau dans `app/` en dehors de `app/infra/web_fetch.py`. Un autre fait fonctionner l'application avec toute connexion bloquée. Un pare-feu qui bloque l'application n'empêche que cette recherche.
- **Système** : pas de service, de tâche planifiée ni de démarrage automatique. L'application n'écrit rien dans le registre. Les droits administrateur ne sont pas nécessaires, ni pour l'application, ni pour l'installateur. L'installateur écrit seulement l'entrée de désinstallation standard pour le compte courant (`HKCU\...\Uninstall`), ainsi que le raccourci du menu Démarrer et, en option, celui du bureau ; la désinstallation les retire.

Seules écritures sur le disque :
- le dossier de données (`%LOCALAPPDATA%\R6ProfileManager`, ou `R6PM_DATA_DIR`) : base, sauvegardes, images, journal ;
- les fichiers que l'utilisateur choisit lui-même à l'export.

Le bouton « Ouvrir le dossier » demande à Windows d'afficher un dossier local dans l'Explorateur. L'application n'ouvre jamais d'adresse web.

## Logiciels de sécurité
L'application ne fait rien qui ressemble à un logiciel malveillant : pas d'injection, pas de hook, pas d'accès à la mémoire d'autres processus. Empaquetée avec PyInstaller, elle peut toutefois être signalée par erreur par un antivirus, ce qui est fréquent avec les exécutables non signés. Pour limiter ce risque, l'exécutable n'est pas compressé avec UPX, et il porte une ressource de version complète. Il n'est pas signé, faute de certificat : SmartScreen avertit au premier lancement de l'installateur. Les empreintes SHA-256 de l'installateur et de chaque fichier installé (`SHA256SUMS.txt`) permettent de vérifier qu'ils n'ont pas été modifiés.

## Dépendances
- **Exécution** : `PySide6-Essentials` uniquement, qui apporte QtCore, QtGui et QtWidgets, ainsi que les décodeurs PNG, JPEG et WebP. Le paquet `PySide6` complet (WebEngine, PDF, multimédia…) n'est pas nécessaire.
- **Versions** : les versions exactes et leurs empreintes SHA-256 sont dans `requirements.lock`. Pour régénérer ce fichier : `pip-compile --generate-hashes --strip-extras --output-file=requirements.lock requirements.txt` (pip-tools).
- **Licences** : voir `docs/THIRD_PARTY_LICENSES.md`.
