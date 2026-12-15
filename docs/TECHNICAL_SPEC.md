# Cahier des charges technique — R6 Profile Manager

## 1. Vision
Créer une application Windows autonome permettant de sélectionner un opérateur et son équipement, d'organiser plusieurs presets par arme et de retrouver rapidement une configuration. Le produit doit proposer une sélection manuelle et pouvoir accueillir un module de reconnaissance visuelle qui suggère une sélection à confirmer.

## 2. Plateforme et décisions
- Cible : Windows 10/11, architecture x64.
- Interface : application desktop Python + PySide6.
- Stockage : SQLite local, sans compte ni serveur requis en V1.
- Design : identité visuelle personnalisée, sombre, modulaire, orientée gaming.
- Détection : hybride (manuel + suggestion visuelle).
- Langue initiale : français.
- Fuseau/locale : paramètres Windows.

## 3. Périmètre fonctionnel V1
### 3.1 Catalogue
- Séparer Attaque et Défense.
- Référencer les opérateurs.
- Associer une ou plusieurs armes à chaque opérateur.
- Distinguer arme principale et secondaire.
- Référencer les accessoires compatibles.
- Prévoir l'édition du catalogue, car les données de jeu évoluent.

Le catalogue fourni dans le prototype est un jeu de données de démonstration, pas une liste exhaustive ni garantie à jour.

### 3.2 Presets
Chaque preset comprend :
- nom et description ;
- opérateur ;
- arme et emplacement ;
- optique ;
- canon ;
- poignée ;
- notes libres ;
- dates de création et de modification.

Fonctions attendues :
- créer, lire, modifier, dupliquer et supprimer ;
- plusieurs presets par arme ;
- recherche et filtres ;
- export/import JSON ;
- historique ou sauvegarde de versions dans une itération ultérieure.

Les champs de configuration sont des métadonnées utilisateur. La V1 ne pilote pas le jeu et n'envoie aucune entrée clavier/souris.

### 3.3 Sélection et détection — *retirée du périmètre le 2026-12-14 (voir §9)*
> Section conservée pour l'historique. Elle n'est plus développée. Seule subsiste la sélection manuelle dans l'éditeur de presets.

- Le mode manuel doit toujours être disponible.
- Le module visuel doit être isolé derrière une interface `DetectionProvider`.
- Une détection retourne côté, opérateur, arme, score de confiance et source.
- Toute proposition détectée doit être affichée à l'utilisateur et confirmée manuellement avant d'être appliquée à l'interface.
- Sources possibles en V1 : image/capture d'écran fournie par l'utilisateur ou capture de zone d'écran explicitement configurée.
- Ne pas lire/altérer la mémoire du jeu, injecter du code dans le processus, ni contourner les protections.
- Si la confiance est faible ou si plusieurs candidats sont proches, demander une sélection manuelle.

### 3.4 Paramètres et données
- Base SQLite dans le dossier utilisateur (à déplacer hors du dossier d'installation pour une version packagée).
- Sauvegarde locale.
- Export/import avec validation de schéma.
- Aucun secret ou identifiant de compte requis.

## 4. Architecture logicielle (V0.2.1)
- `main.py` : démarrage, journal, gestionnaire d'erreurs global.
- `app/bootstrap.py` : assemblage (base, migrations, services).
- `app/domain/` : modèles, erreurs, validation.
- `app/infra/` : chemins utilisateur, connexion SQLite, migrations, journal.
- `app/repositories/` : requêtes SQL.
- `app/services/` : catalogue, presets, import/export.
- `app/ui/` : fenêtre, pages, thème.
- `app/detection.py` : ancien contrat, non utilisé, hors périmètre.
- `tests/` : pytest et pytest-qt.
- Données : `%LOCALAPPDATA%\R6ProfileManager\`.

Architecture cible en couches :
1. UI (PySide6) : widgets et interactions.
2. Services : catalogue, presets, import/export, détection.
3. Repository : accès SQLite.
4. Domain : entités Operator, Weapon, Attachment, Preset, DetectionResult.

## 5. Modèle de données cible
- Operator(id, name, side, icon_path, enabled)
- Weapon(id, operator_id, name, slot, icon_path)
- Attachment(id, weapon_id, category, name)
- Preset(id, name, operator_id, weapon_id, attachment selections, notes, timestamps)
- DetectionCandidate(id, side, operator, weapon, confidence, captured_at, accepted)

Les relations opérateur/arme doivent permettre qu'une arme soit partagée par plusieurs opérateurs à terme. Prévoir une table de jointure `operator_weapons` plutôt qu'un lien rigide dans la prochaine migration.

## 6. Exigences non fonctionnelles
- Démarrage local sans connexion Internet.
- Interface fluide sur PC Windows standard.
- Erreurs compréhensibles et journalisées.
- Données persistantes après fermeture.
- Code typé et organisé, tests unitaires pour services et repository.
- Respect de la confidentialité : aucune capture d'écran transmise à un serveur par défaut.

## 6 bis. Exigences de qualité logicielle (ajoutées le 2026-12-14)

| # | Exigence | Objectif | Critère vérifiable | État (V0.6.0) |
|---|---|---|---|---|
| Q1 | Mode économie des ressources | Limiter CPU, RAM et traitements inutiles | Aucun traitement de fond au repos (0 % CPU fenêtre inactive) ; recherche différée (≈200 ms) au lieu d'une requête par frappe ; images chargées à la demande et réduites en vignettes ; RAM < 200 Mo pour 1 000 presets | Partiel : aucun thread de fond ; recherche différée de 200 ms (0.3.0a3, testée) ; images réduites pendant le décodage et vignettes chargées à la demande (0.3.0a5, testé). Mesuré en 0.4.0 avec `tools/benchmark.py` (1 000 presets, cette machine) : mémoire 85 Mo (pic 88 Mo), fenêtre principale 0,6 à 0,9 s, recherche dans l'interface 44 à 80 ms selon la charge de la machine. 0 % CPU au repos non mesuré par un outil système ; seule l'absence de minuteur actif sur la page Diagnostic est testée |
| Q2 | Gestionnaire de cache | Éviter de recalculer les mêmes éléments | Catalogue mis en cache en mémoire, invalidé à chaque modification du catalogue ; vignettes d'images mises en cache sur disque (clé = empreinte du fichier) | Fait : cache mémoire du catalogue, invalidé à chaque import (même en échec), avec compteurs (0.3.0a3, testé) ; vignettes en cache disque nommées par empreinte, puis en mémoire (0.3.0a5, testé) |
| Q3 | Sauvegarde automatique | Protéger les configurations | Sauvegarde avant chaque migration (fait) ; sauvegarde quotidienne au démarrage avec rotation (N dernières, réglable) ; restauration guidée depuis Paramètres ; historique des versions de chaque preset | Fait : sauvegarde avant migration ; sauvegarde quotidienne, nombre réglable de 1 à 60 ; historique des versions et corbeille 30 jours ; sauvegarde manuelle et restauration guidée et annulable depuis Paramètres (0.3.0, testé). Les images ne sont pas dans les sauvegardes |
| Q4 | Journal d'activité | Comprendre les erreurs et événements | Journal tournant local (1 Mo × 4) ; erreurs non gérées journalisées avec trace ; événements clés (démarrage, migration, import/export : nombres seulement) ; aucun contenu de preset ni donnée personnelle | Fait : imports et exports de presets, application du catalogue, sauvegardes et restaurations journalisés en nombres ; un test vérifie l'absence de nom, notes, étiquettes et chemin d'export (0.3.0). Le journal contient des chemins de fichiers techniques, qui peuvent inclure le nom du compte Windows ; ils seront masqués dans le rapport de diagnostic exportable (V0.4) |
| Q5 | Gestionnaire de dépendances | Contrôler les versions des bibliothèques | `requirements.txt` à bornes (fait) ; fichier verrouillé avec empreintes (`requirements.lock`, pip-tools `--generate-hashes`) utilisé pour les builds ; liste des licences tierces livrée avec l'installateur | Fait pour le code source : dépendance réduite à `PySide6-Essentials` ; `requirements.lock` avec empreintes, testé par installation `--require-hashes` dans un environnement neuf ; `docs/THIRD_PARTY_LICENSES.md` (0.3.0). Outils de construction verrouillés aussi (`requirements-build.lock`, PyInstaller 6.22.3) ; licences tierces (LGPL v3, GPL v3, PSF) et `THIRD_PARTY_LICENSES.md` livrées avec l'exécutable et installées ; construction refusée si un texte manque (0.5.0, testé) |
| Q6 | Permissions minimales | Ne pas demander les droits administrateur sans nécessité | Données dans `%LOCALAPPDATA%` (fait) ; installateur par utilisateur sans élévation (`PrivilegesRequired=lowest`) ; aucune écriture hors du dossier de données et des fichiers choisis par l'utilisateur | Fait (0.5.0, testé) : installateur Inno Setup `PrivilegesRequired=lowest`, dans `%LOCALAPPDATA%\Programs`. Testé en silence pour le compte courant : installation, mise à jour par-dessus, auto-vérification, désinstallation ; le dossier de données réel n'a pas changé d'un octet |
| Q7 | Profil de diagnostic | Mesurer les performances du logiciel | Mode diagnostic désactivé par défaut : durées de démarrage, de requêtes et d'import/export dans le journal ; page Diagnostic (version, base, nombre d'objets, tailles, durées) ; rapport exportable sans donnée personnelle | Fait (0.4.0, testé) : mode désactivé par défaut et sans lecture d'horloge quand il l'est ; durées du démarrage par phase et de 11 opérations ; page Diagnostic ; rapport texte affiché avant copie ou enregistrement, sans nom de preset, note ni étiquette, chemins abrégés, compte Windows et nom de l'ordinateur masqués, journal compris |
| Q8 | Vérification de compatibilité | Documenter les interactions avec les logiciels tiers | Document `docs/COMPATIBILITY.md` : versions Windows testées, dépendances et versions, interactions avec d'autres logiciels. L'application n'interagit avec **aucun** logiciel tiers ni avec le jeu, et ne s'intègre pas à des logiciels de périphériques ou de macros | Partiel : `docs/COMPATIBILITY.md` (0.5.0), exécutable et installateur testés sur Windows 11. Windows 10, une machine sans Python et les écrans à haute densité ne sont **pas** vérifiés : liste à cocher dans `docs/RELEASE_CHECKLIST.md` |
| Q9 | Gestion des mises à jour | Maintenir le catalogue et l'application | Catalogue versionné (numéro + date) mis à jour par import d'un fichier catalogue signé par empreinte, avec aperçu des changements ; migrations de base automatiques (fait) ; mise à jour de l'application par nouvel installateur, vérification en ligne **optionnelle et désactivée par défaut** | Partiel : migrations faites ; catalogue par fichier avec aperçu, et empreinte SHA-256 du contenu vérifiée à l'import (0.4.0, testé). Une empreinte prouve l'intégrité, pas l'auteur : ce n'est pas une signature à clé. Mise à jour de l'application par installateur posé par-dessus l'ancien, données conservées (0.5.0, testé). Pas de vérification en ligne : non développée, l'application reste entièrement hors ligne |
| Q10 | Mode hors ligne | Fonctionner sans connexion Internet | Aucune fonction ne requiert le réseau ; aucun import de bibliothèque réseau dans `app/` (contrôlé par un test) | Fait : analyse des imports de `app/` (modules réseau Python et Qt, ouvertures d'adresses) et test de fonctionnement complet avec le réseau bloqué (0.3.0). **Exception demandée en 0.6.0** : « Compléter les images manquantes ». Un seul module (`app/infra/web_fetch.py`) peut accéder au réseau, en HTTPS, vers le seul hôte cdn.jsdelivr.net, et uniquement après un clic sur « Rechercher ». Tests : le module n'est pas chargé au démarrage ni à l'ouverture de la fenêtre (vérifié dans un processus séparé et par l'auto-vérification), refus du HTTP, des autres hôtes et des redirections vers un autre hôte, plafond de taille. Toutes les autres fonctions marchent sans réseau |

## 7. Critères d'acceptation V1
1. L'application démarre sous Windows après installation des dépendances.
2. L'utilisateur peut filtrer les opérateurs par côté.
3. Le choix d'un opérateur met à jour la liste des armes.
4. L'utilisateur peut créer et supprimer un preset.
5. Les presets persistent après redémarrage.
6. La sélection manuelle reste utilisable sans module visuel.
7. Le module de détection peut retourner un candidat sans modifier l'état avant confirmation.

## 8. Feuille de route
*(Mise à jour le 2026-12-14. Elle remplace l'ancienne feuille de route, qui contredisait le dossier de passation.)*
- V0.1 : squelette desktop, catalogue de démonstration, CRUD minimal des presets.
- V0.2 : édition/duplication, recherche, export/import JSON.
- V0.2.1 : corrections de l'audit, architecture en couches, migrations, import/export portable, 56 tests.
- V0.3 : catalogue sourcé, accessoires et compatibilités, favoris, historique et restauration, images locales, Paramètres, sauvegarde automatique, cache (voir `docs/PLAN_V0.3.md`).
- V0.4 : interface premium (grilles de cartes), diagnostic, mise à jour du catalogue par fichier, compatibilité.
- V0.6 : remplissage automatique des images manquantes (icônes d'opérateurs r6operators, dossier local pour les armes).
- V0.5 : packaging `.exe`, installateur par utilisateur, vérification sur Windows propre, documentation utilisateur (voir `docs/PLAN_V0.5.md`). Fait en 0.5.0, sauf la vérification sur un Windows propre et sur Windows 10, à faire à la main (`docs/RELEASE_CHECKLIST.md`).

## 9. Hors périmètre
- Contrôle automatisé de la souris ou du clavier en jeu.
- Compensation automatique du recul ou activation de macros en partie, y compris tout champ, profil ou point d'extension prévu pour des valeurs de recul.
- Reconnaissance visuelle d'opérateurs ou d'armes à partir de captures du jeu : retirée du périmètre le 2026-12-14. Associée à des profils par arme, elle sert de déclencheur à un anti-recul.
- Intégration avec des logiciels de périphériques ou de macros.
- Lecture/écriture de mémoire du processus du jeu ou contournement de systèmes anti-triche.
- Diffusion d'illustrations officielles du jeu : l'application gère les images que l'utilisateur fournit lui-même, elle n'en embarque aucune.

## 10. Risques et points à valider
- Le catalogue d'opérateurs/armes/accessoires doit être vérifié et maintenu à jour.
- L'interface de sélection et les éléments visuels peuvent changer selon les mises à jour.
- La reconnaissance d'icônes nécessite des captures de référence et une gestion des cas ambigus.
- Les conditions d'utilisation du jeu et des logiciels tiers doivent être vérifiées avant toute intégration.


## 11. Spécification V0.2
- Navigation supérieure par onglets : Bibliothèque, Détection, Catalogue.
- Recherche sur nom du preset, opérateur, arme et notes.
- Filtres combinables côté/opérateur.
- Modification d'un preset existant en sélectionnant une ligne.
- Duplication d'un preset avec suffixe « (copie) ».
- Suppression avec confirmation.
- Export JSON avec `schema_version: 1`.
- Import JSON validant le schéma et ignorant les entrées incomplètes.
- La sélection manuelle est utilisable même sans fournisseur de détection visuelle.
