# Audit technique — R6 Profile Manager V0.2

**Date :** 2026-12-14
**Périmètre :** `main.py`, `app/database.py`, `app/main_window.py`, `app/detection.py`, `requirements.txt`, docs.
**Méthode :** lecture complète du code. **Aucune exécution** : Python n'est pas installé sur le poste d'audit. Les points marqués *(à confirmer par test)* sont déduits du code et seront vérifiés par les tests automatisés de la V0.3.

Taille du code : ~370 lignes Python, 0 test, 0 migration.

> **Suivi (2026-12-14) :** I1 et D1 ont été reproduits sur le code d'origine, ainsi que U1. Tous les points de la section 1 sont corrigés en V0.2.1, sauf T1–T3 (détection, retirée du périmètre) et U3 (onglet supprimé). Le détail est dans `CHANGELOG.md`. La suite de la feuille de route est dans `docs/PLAN_V0.3.md`.

---

## 1. Problèmes et risques constatés

Gravité : **B** = bloquant, **C** = corruption/perte de données possible, **M** = majeur, **m** = mineur.

### 1.1 Installation

| # | Grav. | Constat | Emplacement |
|---|---|---|---|
| I1 | **B** | `requirements.txt` contient les caractères littéraux `\n` (octets `5C 6E`) : la ligne lue est `PySide6>=6.7,<7\n`. Le spécificateur `<7\n` est invalide, `pip install -r requirements.txt` devrait échouer *(à confirmer par test)*. | `requirements.txt` |
| I2 | M | La base est créée dans le dossier du code (`<projet>/data/`). Une fois l'application installée dans `Program Files`, l'écriture échouera. Une désinstallation ou mise à jour peut effacer les données. | `database.py:4` |

### 1.2 Persistance et intégrité des données

| # | Grav. | Constat | Emplacement |
|---|---|---|---|
| D1 | **C** | **Réaffectation silencieuse d'un preset.** Quand on ouvre un preset dont l'opérateur ou l'arme n'existe plus (`ON DELETE SET NULL`), ou qui a été importé avec une arme d'un autre opérateur, `findData` renvoie -1 et les listes gardent la valeur précédente. Un clic sur « Enregistrer » écrit alors un **autre** opérateur ou une autre arme que ceux du preset, sans prévenir. | `main_window.py:182-185` |
| D2 | **C** | Aucune vérification en base que `weapon_id` appartient à `operator_id`. Un import (ou un futur appel de service) peut créer « Smoke + R4-C ». | `database.py:70-80, 109` |
| D3 | M | Le jeu de données initial insère les armes avec des `operator_id` codés en dur (1–4) en supposant l'ordre d'auto-incrément. Ça marche sur une base vierge mais casse au moindre changement de la liste. | `database.py:34-38` |
| D4 | M | Pas de versionnage de schéma (`PRAGMA user_version`). `CREATE TABLE IF NOT EXISTS` ne fait jamais évoluer une base existante. La migration `operator_weapons` n'a aucun point d'appui. | `database.py:13-32` |
| D5 | M | Relation 1-N `weapons.operator_id` : impossible de partager une arme. Dans le jeu, beaucoup d'armes sont partagées. Le futur catalogue va dupliquer chaque arme par opérateur, et les presets d'une même arme seront dispersés. | schéma |
| D6 | M | `with sqlite3.connect(...)` valide la transaction mais **ne ferme pas** la connexion. Une connexion est ouverte à chaque appel (à chaque frappe dans la recherche). Sous Windows, ça peut garder le fichier verrouillé et gêner les sauvegardes et les restaurations. | `database.py:6-11` et tous les appels |
| D7 | m | `save_preset` avec un `preset_id` inexistant ne fait rien et renvoie l'id comme si c'était un succès. | `database.py:72-76` |
| D8 | m | `created_at`/`updated_at` : `CURRENT_TIMESTAMP` est en UTC sans indication de fuseau. Aucune date n'est affichée dans l'interface. | schéma |
| D9 | m | Les caractères `%` et `_` saisis dans la recherche ne sont pas échappés pour `LIKE`. | `database.py:61-62` |
| D10 | m | `ON DELETE CASCADE` sur `weapons` + `SET NULL` sur `presets` : supprimer un opérateur rend ses presets orphelins sans prévenir. Aucune interface de suppression n'existe pour l'instant, mais le futur écran Catalogue sera touché. | schéma |

### 1.3 Import / export

| # | Grav. | Constat | Emplacement |
|---|---|---|---|
| X1 | **C** | L'export contient les **identifiants SQLite locaux**. Importé sur une autre base, le fichier crée des presets rattachés au mauvais opérateur ou à la mauvaise arme (si les ids existent), ou échoue. Le format n'est pas portable. | `database.py:91-97` |
| X2 | **C** | `operator_id: null` / `weapon_id: null` sont acceptés : on crée des presets orphelins, ce qui contredit le critère V0.3 « aucun preset orphelin ». | `database.py:107-113` |
| X3 | M | Aucune validation des types : `name` peut être un objet (stocké via `str()`), les ids peuvent être des chaînes. | idem |
| X4 | M | Un id inexistant provoque une `IntegrityError` SQLite brute : l'import entier est annulé (c'est bien) mais le message est incompréhensible. Si la racine est une liste, l'utilisateur voit `'list' object has no attribute 'get'`. | `database.py:99-115`, `main_window.py:228` |
| X5 | M | Aucune protection contre les doublons : importer deux fois le même fichier double tout. Pas de résumé avant écriture, pas de stratégie ajouter/remplacer/ignorer. | idem |
| X6 | M | Aucune limite de taille : le fichier est lu entièrement en mémoire. | `database.py:101` |
| X7 | m | Les entrées incomplètes sont ignorées silencieusement, sans en donner le nombre. L'export ne contient ni date, ni version de l'application, ni `created_at`/`updated_at`. | idem |
| X8 | m | L'export n'exporte que ce que renvoie `presets()` sans filtre. Pas d'option pour exporter uniquement la sélection. | |

### 1.4 Interface

| # | Grav. | Constat | Emplacement |
|---|---|---|---|
| U1 | M | Après « Nouveau » ou un enregistrement, `clearSelection()` ne réinitialise pas l'élément courant. Un nouveau clic sur le même preset ne le recharge pas (`currentItemChanged` n'est pas émis). Si l'utilisateur modifie puis enregistre, il crée un **nouveau** preset au lieu de modifier l'existant *(à confirmer par test)*. | `main_window.py:71, 198-201` |
| U2 | M | Sélectionner un autre preset écrase les modifications non enregistrées sans confirmation. | `main_window.py:174` |
| U3 | M | Onglet Détection : « Confirmer » ne fait que changer un libellé. Il ne pilote rien (ni filtre, ni éditeur). Il est décoratif au sens de la Definition of Done. | `main_window.py:124-125` |
| U4 | M | Onglets Catalogue et Détection construits une seule fois : un import ou un changement du catalogue ne les met pas à jour. | `main_window.py:135-138` |
| U5 | m | Les filtres côté et opérateur sont indépendants : « Attaque » + « Smoke » donne une liste vide. Aucun message d'état vide, aucun bouton de réinitialisation. | `main_window.py:66-69, 165` |
| U6 | m | Le message de statut (« PRESET ENREGISTRÉ ») ne s'efface jamais. Mélange de libellés anglais et français dans l'en-tête (« LOCAL DATABASE • READY »). | `main_window.py:45` |
| U7 | m | Validation des champs limitée au nom non vide : pas de longueur maximale, pas de nettoyage des caractères de contrôle. | `main_window.py:189-192` |
| U8 | m | Le widget exécute directement la logique de persistance (`db.*`). C'est la dette d'architecture déjà signalée. Elle rend l'interface non testable sans Qt. | partout |
| U9 | m | Aucun journal : une exception dans un slot Qt n'apparaît que sur stderr, qui est invisible dans un `.exe` sans console. | |

### 1.5 Détection

| # | Grav. | Constat |
|---|---|---|
| T1 | m | `DetectionResult` n'a ni liste de candidats, ni explication, ni horodatage, ni validation de `confidence ∈ [0,1]`. |
| T2 | m | Pas d'état « proposition en attente / confirmée / rejetée » : impossible de tester l'exigence « une proposition non confirmée ne modifie pas la sélection ». |
| T3 | m | Le fournisseur visuel n'est branché nulle part. C'est normal à ce stade, mais il faut l'écrire dans la doc. |

### 1.6 Documentation

| # | Constat |
|---|---|
| DOC1 | `TECHNICAL_SPEC.md` (V0.3 = détection) et `CLAUDE_CODE_HANDOFF.md` (V0.3 = consolidation, V0.4 = détection) se contredisent. **La passation fait foi.** La spec sera alignée. |
| DOC2 | Le README annonce « catalogue éditable » (spec §11) alors qu'aucune édition du catalogue n'existe. |

---

## 2. Ce qui fonctionne et sera conservé

- Requêtes SQL paramétrées partout (pas d'injection SQL).
- `PRAGMA foreign_keys = ON` à chaque connexion.
- Import atomique : en cas d'erreur, la transaction est annulée.
- Thème Midnight (feuille de style Qt) et navigation par onglets : conservés tels quels.
- Contrat `DetectionProvider` isolé, sans lecture de la mémoire du jeu ni injection.
- Organisation de la page Bibliothèque (liste à gauche, éditeur à droite).

---

## 3. Corrections prioritaires (ordre d'exécution)

1. **I1** : corriger `requirements.txt` et ajouter `requirements-dev.txt` (pytest, pytest-qt).
2. **Infrastructure** : chemin des données dans `%LOCALAPPDATA%\R6ProfileManager\`, connexion fermée correctement, journal local.
3. **D4** : système de migrations numérotées avec `user_version`, **sauvegarde automatique du fichier avant migration**, transaction et retour arrière.
4. **D5 / D3** : migration 2, qui passe à `operator_weapons`. Les armes de même nom sont fusionnées et `presets.weapon_id` est remappé sans perte. Le jeu de démonstration est inséré par nom, plus par id.
5. **D1 / D2** : règle de domaine « l'arme doit être associée à l'opérateur », vérifiée dans le service. Dans l'éditeur, un preset dont la référence est invalide s'affiche avec un avertissement « opérateur/arme introuvable » et ne peut pas être réenregistré tant que la référence n'est pas corrigée.
6. **X1–X7** : format d'export `schema_version: 2` avec références **par nom** (opérateur, arme, côté, emplacement), métadonnées (version de l'application, date), validation stricte, limite de taille (2 Mo), rapport d'analyse avant écriture (valides, ignorés + motif, doublons), stratégie explicite ajouter/remplacer/ignorer. Lecture du `schema_version: 1` conservée en compatibilité, **uniquement vers la même base**.
7. **U1 / U2** : réinitialiser l'élément courant, détecter les modifications non enregistrées.
8. Séparation des couches (services/repositories) **au fur et à mesure** des points 3 à 7, pas en une seule refonte.

---

## 4. Plan d'implémentation V0.3

Chaque lot est livrable seul, testé, et noté dans le `CHANGELOG.md`.

### Lot 1 — Socle (sans changement visible)
- Arborescence cible :
  ```
  app/
    domain/        models.py (dataclasses Operator, Weapon, Attachment, Preset), errors.py, validation.py
    infra/         paths.py (dossier utilisateur), db.py (connexion), migrations/ (001_initial.py, 002_operator_weapons.py…), logging.py
    repositories/  catalog_repo.py, preset_repo.py
    services/      catalog_service.py, preset_service.py, exchange_service.py (import/export)
    detection/     contract.py, manual.py
    ui/            main_window.py, pages/library.py, pages/detection.py, pages/catalog.py, theme.py
  tests/
  ```
- `app/database.py` reste en façade de compatibilité le temps de la transition, puis il est supprimé.
- Correction de I1, I2, D6, U9.
- Tests : initialisation d'une base vierge, réouverture sans perte, chemins Windows.

### Lot 2 — Migrations et relation plusieurs-à-plusieurs
- Migration 001 : reconnaît une base V0.2 existante (`user_version = 0` avec des tables présentes) et la marque version 1 sans la modifier.
- Migration 002 : `operator_weapons`, fusion des armes de même nom et même emplacement, remappage de `presets.weapon_id`, suppression de `weapons.operator_id` (reconstruction de la table, procédure officielle SQLite pour ALTER).
- Colonnes de traçabilité : `source_name`, `source_url`, `verified_at`, `is_demo` sur les opérateurs et les armes.
- Copie `r6_profiles.db.bak-AAAAMMJJ-HHMMSS` avant toute migration.
- Tests : base V0.2 fabriquée dans le test → migration → mêmes presets, mêmes noms opérateur/arme. Échec simulé en cours de migration → base intacte.

### Lot 3 — Presets fiables
- `PresetService` : créer, modifier (erreur si l'id n'existe pas), dupliquer (nom unique « (copie 2) »…), supprimer, rechercher (`LIKE` échappé), filtrer (côté, opérateur, arme).
- Validation : nom de 1 à 80 caractères, champs texte bornés, arme associée à l'opérateur.
- Interface : avertissement pour une référence invalide, confirmation en cas de modifications non enregistrées, filtres liés (l'opérateur filtré selon le côté), bouton « Réinitialiser les filtres », état vide, dates affichées.

### Lot 4 — Import / export v2
- `ExchangeService.analyze(path) -> ImportReport`, puis `apply(report, strategy)`.
- Boîte de dialogue de résumé avant import.
- Tests (voir §5.3).

### Lot 5 — Accessoires et compatibilité
- Tables `attachments`, `weapon_attachments`, `preset_attachments` (migration 003). Les colonnes `optic`/`barrel`/`grip` sont conservées en texte libre : une valeur saisie à la main qui ne correspond à aucun accessoire connu n'est **pas** perdue.
- Dans l'éditeur, une liste déroulante est proposée quand la compatibilité est vérifiée, sinon la saisie reste libre.

### Lot 6 — Catalogue vérifié et page Catalogue
- Le catalogue est livré en fichier de données (`data/catalog/*.json`, jamais de code exécutable) avec, pour chaque entrée : source, URL, date de vérification et statut `verified` / `to_verify` / `demo`.
- Collecte des données : recherche web sur des sources publiques identifiables, chaque entrée datée. Ce qui n'est pas vérifiable reste marqué « à vérifier ».
- Page Catalogue : recherche, filtre par côté, opérateur → armes → accessoires, badge d'état des données.
- Édition du catalogue (ajout ou désactivation d'opérateurs et d'armes) : **en dernier**, et seulement si le temps le permet. Sinon elle passe en V0.4.

### Hors V0.3 (rappel)
Reconnaissance visuelle (V0.4), packaging `.exe`/installateur (V0.5). L'onglet Détection reste manuel, mais son bouton « Confirmer » sera relié à un vrai état de sélection testé (lot 3) au lieu d'être décoratif.

---

## 5. Tests manquants (à créer avec pytest)

Il n'existe aujourd'hui **aucun** test. Priorité de rédaction : 5.1 → 5.3 → 5.2 → 5.4 → 5.5.

### 5.1 Base de données / migrations
- base vierge → schéma à la dernière version, jeu de démonstration inséré par nom ;
- réouverture : données conservées, aucune migration rejouée ;
- base V0.2 réelle → migration sans perte de presets ;
- arme partagée par deux opérateurs : une seule ligne `weapons`, deux lignes `operator_weapons` ;
- échec de migration simulé → retour arrière + fichier de sauvegarde présent ;
- clés étrangères actives (insertion d'un id inexistant refusée) ;
- connexions fermées : le fichier peut être renommé après une opération (vérifie D6 sous Windows).

### 5.2 Presets
- plusieurs presets pour la même combinaison opérateur/arme ;
- modification sans doublon ; modification d'un id inexistant → erreur ;
- duplication : nom unique, champs copiés, nouvelles dates ;
- suppression ;
- recherche : nom, opérateur, arme, notes ; `%` et `_` traités littéralement ; accents ;
- filtres côté / opérateur / arme, combinés ;
- arme non associée à l'opérateur → refus ;
- champs facultatifs vides, longueurs maximales.

### 5.3 Import / export
- export puis import dans une **base vierge** → presets identiques (par nom) ;
- JSON invalide, racine non-objet, `schema_version` inconnue ;
- opérateur/arme inconnus → ignorés avec motif, rien n'est écrit pour eux ;
- `null` dans les références → refusé (pas d'orphelin) ;
- doublons : stratégies ajouter / remplacer / ignorer ;
- fichier > limite → refus avant lecture complète ;
- Unicode et accents conservés à l'aller-retour ;
- compatibilité de lecture du format v1.

### 5.4 Détection
- résultat sans candidat ; confiance faible (sous le seuil) ; deux candidats proches → ambigu ;
- `confidence` hors de [0,1] → erreur ;
- proposition en attente : la sélection active n'est pas modifiée ;
- confirmation → la sélection est modifiée ; rejet → inchangée.

### 5.5 Interface (pytest-qt, mode offscreen)
- lancement et navigation entre onglets ;
- création puis modification d'un preset ; nouveau clic sur le même preset après « Nouveau » (U1) ;
- preset à référence invalide : pas de réaffectation silencieuse (D1) ;
- filtres et état vide ;
- messages d'erreur d'import lisibles.

---

## 6. Points ouverts

- **Environnement :** Python 3.11+ n'est pas installé sur ce poste. Il le faut pour exécuter l'application et les tests.
- **Périmètre :** conformément au §1 de la passation, aucune fonction d'application de valeurs de recul ni de pilotage de périphérique ne sera développée. Les presets restent des métadonnées d'accessoires et de notes.
