# R6 PROFILE MANAGER — DOSSIER TECHNIQUE & PASSATION CLAUDE CODE

**Version du dossier :** 1.0  
**État du code de départ :** prototype V0.2  
**Plateforme cible :** Windows 10/11 x64  
**Langue de l'interface :** français  
**Direction artistique validée :** Midnight, accent bleu électrique, navigation horizontale en haut  
**Mode de sélection :** hybride — sélection manuelle + reconnaissance visuelle avec confirmation humaine

---

## 0. Instructions de reprise pour Claude Code

Tu interviens sur un projet existant nommé **R6 Profile Manager**. Commence par lire l'intégralité de ce dossier, puis inspecte le code source réel avant de modifier quoi que ce soit.

### Règles impératives de travail

1. Ne réécris pas le projet de zéro sans justification. Fais d'abord un audit du dépôt et conserve ce qui fonctionne.
2. Le code actuel est un prototype : corrige les défauts et consolide l'architecture avant d'ajouter beaucoup de fonctionnalités.
3. Ne prétends jamais qu'une fonction est terminée si elle n'a pas été implémentée et testée.
4. Ne remplis pas le catalogue R6 avec des données supposées. Sépare les données vérifiées des données de démonstration et documente les sources et la date de vérification.
5. Conserve une application Windows desktop locale, en français, avec le thème Midnight et l'accent bleu.
6. La sélection manuelle doit rester entièrement utilisable si la reconnaissance visuelle est indisponible.
7. Toute détection visuelle doit être présentée comme une **proposition** avec un niveau de confiance et nécessiter une confirmation explicite de l'utilisateur avant de modifier la sélection active.
8. Ne pas lire ou modifier la mémoire du processus du jeu, ne pas injecter de code dans le jeu, ne pas contourner les protections ou systèmes anti-triche et ne pas automatiser les entrées de souris/clavier en jeu.
9. Avant chaque lot de changements : annoncer brièvement le plan. Après : lancer les tests, signaler les résultats et mettre à jour ce dossier ou le journal de changements.
10. Favoriser des changements incrémentaux, des fonctions courtes, des noms explicites, des types et des tests.

### Première mission demandée

Effectue un audit technique de la V0.2 et produis :
- la liste des problèmes et risques constatés ;
- les corrections prioritaires ;
- un plan d'implémentation V0.3 ;
- les tests qui manquent.

Ne commence pas par une refonte graphique complète. Corrige d'abord la fiabilité des données, les relations opérateurs/armes, l'édition des presets, l'import/export et la persistance.

---

# 1. Vision produit

R6 Profile Manager est une application Windows indépendante destinée à organiser les opérateurs, armes, équipements et presets personnels liés à Rainbow Six Siege.

Le produit doit fournir un espace de gestion clair et rapide permettant à l'utilisateur de :
- parcourir un catalogue d'opérateurs et leurs armes ;
- filtrer par côté (Attaque / Défense) ;
- sélectionner manuellement un opérateur et une arme ;
- créer plusieurs presets par arme ;
- enregistrer les accessoires et des notes ;
- modifier, dupliquer, supprimer et rechercher des presets ;
- exporter et importer les configurations ;
- à terme, obtenir une suggestion de sélection à partir des informations visuelles affichées à l'écran ;
- garder le contrôle et confirmer toute proposition de détection.

Le produit est d'abord un **gestionnaire de catalogue et de configurations local**. Il ne doit pas dépendre de Razer Synapse pour la gestion de ses données.

## Objectifs UX

- Interface desktop soignée, cohérente et rapide.
- Navigation principale horizontale.
- Palette sombre bleu nuit, accent bleu électrique.
- Information importante visible sans surcharger l'écran.
- Parcours manuel simple en quelques actions.
- Détection visuelle non bloquante et toujours corrigible.
- Aucun compte obligatoire ni envoi de données par défaut vers un serveur.

## Hors périmètre de ce dépôt

Ce projet ne doit pas implémenter de contrôle automatisé de souris/clavier, de compensation automatique du recul, d'injection d'entrées en jeu, de lecture/écriture de mémoire du processus du jeu ou de contournement d'anti-triche. Les valeurs de configuration, lorsqu'elles existent, restent des métadonnées locales éditables et consultables par l'utilisateur.

---

# 2. Choix techniques

## Stack actuelle

| Domaine | Choix |
|---|---|
| OS cible | Windows 10/11 x64 |
| Langage | Python 3.11+ recommandé |
| Interface | PySide6 / Qt |
| Base de données | SQLite |
| Détection visuelle future | OpenCV et/ou OCR, à évaluer |
| Packaging envisagé | PyInstaller |
| Tests recommandés | pytest |
| Format d'échange | JSON versionné |

Le fichier `requirements.txt` actuel ne contient que PySide6. Les dépendances de test et de détection ne doivent être ajoutées que lorsqu'elles sont réellement utilisées.

## Principes d'architecture cible

Séparer progressivement le projet en couches :

1. **UI** : fenêtres, pages, composants Qt et interactions.
2. **Services** : logique métier pour catalogue, presets, import/export et détection.
3. **Repositories** : accès à SQLite.
4. **Domain** : objets métier et règles de validation.
5. **Infrastructure** : chemins, logs, configuration et packaging.

Éviter que les widgets Qt exécutent directement des requêtes SQL. La V0.2 le fait encore dans plusieurs endroits : c'est une dette technique à réduire.

---

# 3. État réel du prototype V0.2

Le projet fourni contient actuellement :

```text
r6_profile_manager/
├── README.md
├── main.py
├── requirements.txt
├── app/
│   ├── __init__.py
│   ├── database.py
│   ├── detection.py
│   └── main_window.py
├── data/
│   └── (créé automatiquement au lancement)
└── docs/
    └── TECHNICAL_SPEC.md
```

## Fonctions présentes dans le code V0.2

- Fenêtre desktop PySide6.
- Thème sombre Midnight avec accent bleu.
- Navigation supérieure par onglets : Bibliothèque, Détection, Catalogue.
- Filtrage Attaque / Défense et filtre opérateur.
- Recherche textuelle dans les noms de presets, opérateurs, armes et notes.
- Création et modification de presets.
- Duplication d'un preset.
- Suppression avec confirmation.
- Export et import JSON avec `schema_version: 1`.
- Base SQLite locale créée au premier lancement.
- Sélection manuelle dans l'onglet Détection.

## Fonctions non implémentées

- Catalogue exhaustif et validé des opérateurs, armes et accessoires.
- Gestion complète des accessoires compatibles par arme.
- Reconnaissance visuelle réelle.
- Capture d'écran / sélection de zone.
- Score de confiance et gestion de plusieurs candidats.
- Historique/versioning des presets.
- Tests automatisés.
- Migrations de base de données.
- Packaging `.exe` et installateur Windows.
- Sauvegarde/restauration guidée.

**Important :** le catalogue embarqué est un jeu de données réduit de démonstration. Il ne doit pas être présenté comme complet ni à jour.

---

# 4. Fonctionnalités détaillées attendues

## 4.1 Catalogue

Entités :

### Operator
- `id`
- `name`
- `side` : `Attaque` ou `Défense`
- `icon_path` facultatif
- `is_active`
- `source_name`, `source_url`, `verified_at` facultatifs pour la traçabilité

### Weapon
- `id`
- `name`
- `slot` : `Principale` ou `Secondaire`
- `icon_path` facultatif
- métadonnées facultatives

### Relation Operator ↔ Weapon
Ne pas supposer qu'une arme appartient exclusivement à un seul opérateur. Une arme peut être partagée. La conception cible doit donc utiliser une table de jointure `operator_weapons(operator_id, weapon_id)`.

Le prototype actuel utilise `weapons.operator_id`. Prévoir une migration SQLite propre vers une relation plusieurs-à-plusieurs, sans perdre les presets existants.

### Attachment
- `id`
- `weapon_id` ou relation de compatibilité dédiée
- `category` : optique, canon, poignée, autre
- `name`
- `icon_path` facultatif

La compatibilité des accessoires doit être fondée sur des données vérifiées. Ne pas afficher un accessoire comme compatible sans source ou validation.

## 4.2 Presets

Un preset représente un ensemble de choix sauvegardés pour un contexte opérateur/arme.

Champs minimum :
- identifiant ;
- nom ;
- opérateur ;
- arme ;
- accessoire optique ;
- accessoire canon ;
- accessoire poignée ;
- notes ;
- date de création ;
- date de mise à jour.

Fonctions :
- créer ;
- ouvrir ;
- modifier ;
- dupliquer ;
- supprimer ;
- rechercher ;
- filtrer ;
- exporter ;
- importer.

Plusieurs presets doivent pouvoir exister pour une même combinaison opérateur/arme.

À terme, utiliser une table `preset_attachments` plutôt que des colonnes fixes si les catégories d'accessoires deviennent variables.

## 4.3 Import / export

- JSON avec version de schéma.
- Validation stricte avant écriture.
- Montrer un résumé avant import : nombre de presets, entrées ignorées, erreurs.
- Éviter les doublons accidentels ; proposer une stratégie explicite (ajouter, remplacer, ignorer).
- Ne jamais exécuter de contenu provenant d'un fichier JSON.
- Gérer les identifiants étrangers : un export doit idéalement contenir des identifiants stables ou des noms résolus, car les IDs SQLite locaux peuvent différer d'une installation à l'autre.
- Exporter les métadonnées de version et la date.

Le format V0.2 actuel exporte `operator_id` et `weapon_id` locaux. Il est donc acceptable pour un prototype sur la même base, mais pas encore robuste pour un échange universel entre ordinateurs. Corriger ce point avant de déclarer l'import/export prêt pour la production.

## 4.4 Recherche et filtres

- Recherche par nom du preset, opérateur, arme, notes.
- Filtres par côté et opérateur.
- Prévoir filtres par arme et par accessoire.
- Bouton de réinitialisation des filtres.
- Afficher un état vide clair si aucun résultat.

## 4.5 Détection hybride

La détection doit être une couche indépendante.

### Mode manuel
- Toujours disponible.
- Sélection du côté.
- Sélection de l'opérateur.
- Sélection de l'arme.
- Confirmation manuelle.

### Mode visuel futur
- Source : capture d'écran fournie par l'utilisateur ou capture d'une zone d'écran explicitement configurée.
- Analyser uniquement les éléments visuels nécessaires à la proposition de sélection.
- Retourner un objet `DetectionResult` avec :
  - côté proposé ;
  - opérateur proposé ;
  - arme proposée si reconnaissable ;
  - confiance numérique entre 0 et 1 ;
  - explication ou indices ;
  - horodatage ;
  - source de l'image.
- Afficher le candidat et son niveau de confiance.
- Demander confirmation ou correction manuelle.
- En cas d'ambiguïté, ne rien appliquer automatiquement.
- Ne pas conserver les captures au-delà du nécessaire, sauf choix explicite de l'utilisateur.
- Traitement local par défaut.

Le fichier `app/detection.py` contient déjà un contrat minimal `DetectionProvider` et `DetectionResult`. Il doit évoluer vers une interface testable et asynchrone si l'analyse d'image prend du temps.

### Exigence d'acceptation de la détection
Une proposition détectée ne modifie jamais la sélection active tant que l'utilisateur n'a pas cliqué sur Confirmer.

---

# 5. Modèle de données cible

Schéma conceptuel recommandé :

```sql
operators(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  side TEXT NOT NULL,
  icon_path TEXT,
  is_active INTEGER NOT NULL DEFAULT 1
);

weapons(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  slot TEXT NOT NULL,
  icon_path TEXT
);

operator_weapons(
  operator_id INTEGER NOT NULL REFERENCES operators(id),
  weapon_id INTEGER NOT NULL REFERENCES weapons(id),
  PRIMARY KEY(operator_id, weapon_id)
);

attachments(
  id INTEGER PRIMARY KEY,
  category TEXT NOT NULL,
  name TEXT NOT NULL,
  icon_path TEXT
);

weapon_attachments(
  weapon_id INTEGER NOT NULL REFERENCES weapons(id),
  attachment_id INTEGER NOT NULL REFERENCES attachments(id),
  PRIMARY KEY(weapon_id, attachment_id)
);

presets(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  operator_id INTEGER REFERENCES operators(id),
  weapon_id INTEGER REFERENCES weapons(id),
  notes TEXT DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

preset_attachments(
  preset_id INTEGER NOT NULL REFERENCES presets(id) ON DELETE CASCADE,
  attachment_id INTEGER NOT NULL REFERENCES attachments(id),
  PRIMARY KEY(preset_id, attachment_id)
);
```

Ajouter un système de migrations numérotées. Ne pas modifier le schéma silencieusement sur une base déjà créée.

---

# 6. Direction artistique et UX

## Direction validée

- Nom : R6 Profile Manager.
- Thème : Midnight.
- Fond général : bleu nuit très sombre.
- Panneaux : bleu ardoise foncé.
- Accent : bleu électrique.
- Texte : blanc cassé / gris bleuté.
- Navigation : barre horizontale supérieure avec onglets.
- Style : premium, sobre, technique, gaming, sans surcharge visuelle.

## Pages prévues

### Bibliothèque
- liste des presets ;
- recherche et filtres ;
- éditeur à droite ;
- actions créer, modifier, dupliquer, supprimer ;
- import/export.

### Détection
- choix manuel toujours visible ;
- zone de capture ou import d'image dans une future version ;
- candidat détecté ;
- score de confiance ;
- actions Confirmer / Corriger / Ignorer.

### Catalogue
- navigation par côté ;
- opérateurs ;
- armes ;
- accessoires compatibles ;
- recherche ;
- état des données (vérifié / à vérifier).

### Paramètres (à ajouter)
- emplacement de la base ;
- sauvegarde/restauration ;
- langue ;
- thème ;
- confidentialité et stockage des captures ;
- version de l'application.

---

# 7. Sécurité, confidentialité et robustesse

- Pas de télémétrie par défaut.
- Pas de transfert d'images vers un service distant par défaut.
- Validation de tous les champs utilisateur.
- Requêtes SQL paramétrées.
- Sauvegarde avant migration de base.
- Gestion des erreurs de lecture/écriture.
- Journalisation locale sans données sensibles.
- Les chemins de fichiers doivent être compatibles Windows.
- Ne pas stocker la base dans le répertoire d'installation si celui-ci est protégé ; utiliser un dossier de données utilisateur.
- Les imports JSON doivent être validés et limités en taille.
- Ne pas charger de fichiers exécutables ou de scripts depuis le catalogue.

---

# 8. Plan de développement

## V0.3 — Consolidation et catalogue

Priorité haute :
1. Audit de l'existant.
2. Séparer UI, services et repositories.
3. Ajouter tests unitaires pour la base et les presets.
4. Corriger la relation opérateurs/armes en plusieurs-à-plusieurs via migration.
5. Ajouter édition complète et validations robustes.
6. Corriger le format d'export/import pour fonctionner entre bases différentes.
7. Ajouter gestion des accessoires et compatibilités.
8. Construire un catalogue de données vérifiées, avec provenance et date.
9. Ajouter recherche/filtres catalogue.
10. Prévoir un écran de gestion du catalogue.

Critères d'acceptation :
- migration d'une base V0.2 sans perte des presets ;
- armes partagées entre plusieurs opérateurs correctement représentées ;
- export d'une base et import dans une base vierge fonctionnels ;
- aucun preset orphelin créé par un import invalide ;
- tests automatisés réussis.

## V0.4 — Reconnaissance visuelle expérimentale

1. Import d'une capture d'écran.
2. Outil de sélection de zone d'intérêt.
3. Prétraitement local de l'image.
4. Reconnaissance de candidats à partir d'éléments visuels connus.
5. Score de confiance et seuils configurables.
6. Confirmation utilisateur obligatoire.
7. Historique local des propositions, désactivable.

Ne pas prétendre reconnaître les éléments de manière fiable avant d'avoir constitué un jeu de captures de test représentatif et mesuré les performances.

## V0.5 — Qualité produit

- tests d'intégration ;
- logs ;
- sauvegarde/restauration ;
- gestion des erreurs ;
- packaging `.exe` ;
- installateur ;
- vérification sur Windows propre ;
- documentation utilisateur.

---

# 9. Stratégie de tests

À créer avec pytest.

## Tests base de données
- initialisation sur base vierge ;
- réouverture sans perte ;
- création / lecture / mise à jour / suppression ;
- contraintes de clés étrangères ;
- migration V0.2 vers schéma cible ;
- rollback en cas d'échec.

## Tests presets
- création de plusieurs presets sur la même arme ;
- modification sans créer de doublon ;
- duplication avec nouveau nom ;
- suppression ;
- recherche par texte ;
- filtres côté/opérateur ;
- valeurs facultatives vides.

## Tests import/export
- export puis import dans une base vierge ;
- fichier JSON invalide ;
- version de schéma inconnue ;
- identifiants d'opérateur/arme absents ;
- doublons ;
- contenu trop volumineux ;
- caractères accentués et Unicode.

## Tests détection
- résultat sans candidat ;
- résultat avec confiance faible ;
- résultat avec candidat ambigu ;
- confirmation manuelle ;
- rejet d'une proposition ;
- vérification qu'une proposition non confirmée ne change pas la sélection.

## Tests UI
- lancement de l'application ;
- navigation entre onglets ;
- création et modification d'un preset ;
- filtres ;
- messages d'erreur ;
- affichage sur résolution Windows standard.

---

# 10. Definition of Done

Une fonctionnalité est terminée seulement si :
- le code est intégré ;
- les cas d'erreur sont gérés ;
- les tests associés passent ;
- l'interface est vérifiée ;
- la documentation est mise à jour ;
- les limites connues sont indiquées.

Ne pas utiliser « terminé » pour un bouton décoratif ou une fonction simulée.

---

# 11. Commandes de développement

Depuis la racine du projet sous PowerShell :

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

Pour les tests après ajout de pytest :

```powershell
pip install pytest
pytest -q
```

---

# 12. Livrables attendus de Claude Code

1. Audit de la V0.2 avant changements.
2. Plan V0.3 découpé en tâches.
3. Code modifié avec architecture progressivement assainie.
4. Migrations SQLite.
5. Tests automatisés et rapport de test.
6. Catalogue avec provenance des données.
7. Documentation utilisateur et développeur mise à jour.
8. Journal `CHANGELOG.md`.
9. Instructions d'installation Windows mises à jour.
10. Liste explicite des fonctions non terminées et risques restants.

**Priorité immédiate : auditer et fiabiliser la V0.2. Ne pas commencer par ajouter des fonctionnalités spectaculaires au détriment de la stabilité.**
