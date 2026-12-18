# Rapport d'expertise : refonte du Copilot Business Sécurisé (SGA), version 2

> **Objet.** Ce document réunit ce qu'il faut savoir pour lancer la refonte sans incohérence :
> les défauts à corriger, les incohérences et les décisions qui les règlent, les familles et les postes,
> le découpage de la base, le graphe de connaissances, l'optimiseur, le RAG, l'authentification et les interfaces.
>
> **Base de l'analyse.** Le dépôt `pfe-copie` (phases 0 à 8 terminées, phase 9 frontend pas commencée)
> relu le 2026-12-01, le cahier des charges, les ADR 0001 à 0011 et la version 1 de ce rapport (2026-12-11).
>
> **Comment le lire.** Les parties 2 à 11 sont les **décisions cibles**. La partie 12 liste chaque défaut
> avec sa correction. La partie 13 donne l'ordre de réalisation. Les décisions qui attendent l'avis de
> l'encadrante sont marquées **[À VALIDER]** et regroupées dans la partie 14.

---

## Ce qui change par rapport à la version 1

| Sujet | Version 1 | Version 2 | Pourquoi |
|---|---|---|---|
| Gestion des identités | midPoint (source de vérité), workflows RH, campagnes de certification | `policy/utilisateurs.yaml` (source), projeté dans `iam.utilisateurs` | midPoint pèse 2 à 4 Go et tout doit tourner sur un portable de 12 Go |
| Authentification | Keycloak (OIDC), FastAPI vérifie le jeton | **FastAPI émet et vérifie** un JWT RS256, avec les mêmes claims | Infrastructure allégée. Les claims identiques permettent de rebrancher Keycloak plus tard |
| Familles | 6 (dont ADM : RH et IAM) | **5** (DIR, MKT, PRD, DAT, AUD) | Plus de parcours RH, donc plus de famille ADM |
| Parcours RH en langage naturel | Phrase RH, puis JSON, puis midPoint (`hr_rules.py`) | **Supprimé** | Conséquence de l'abandon de midPoint. **Écart à l'objectif 3 du cahier [À VALIDER]** |
| Gestion des comptes | Interface ADM | **AUD consulte, révoque et mène la revue des accès.** Création et modification par revue de code sur le YAML | Un auditeur qui crée des comptes violerait la séparation des tâches |
| Séparation des tâches | Exclusions de rôles dans midPoint | **SoD structurelle** (un compte, un poste) **et SoD dynamique sur les actions** | Avec un seul poste par compte, l'ancienne règle de cumul devenait toujours vraie |
| Organisation technique | Station du binôme pour tout | **Tout sur le portable**, seul le LLM tourne sur la station via **Tailscale** | Développement autonome, la station n'est pas toujours disponible |
| LLM | Client Ollama unique | Interface `LlmClient` avec trois modes : `mock`, `local`, `remote` | Développer et tester le pipeline sans GPU |

Toutes les autres décisions de la version 1 sont **conservées** : pipeline neurosymbolique (le LLM produit
un JSON et n'écrit jamais de SQL), couche sémantique Neo4j, PDP Python déterministe (RBAC, ABAC, MLS, UCON,
SoD, k-anonymat ≥ 15), `sql_guard`, anti-inférence transactionnelle dans PostgreSQL, RAG hybride filtré
(`pgvector`, `tsvector`, RLS), NSGA-II hors ligne et preuves Z3.

---

## Sommaire

1. [Diagnostic en une page](#1-diagnostic-en-une-page)
2. [Périmètre et principes directeurs](#2-périmètre-et-principes-directeurs)
3. [Familles, postes et matrice d'accès](#3-familles-postes-et-matrice-daccès)
4. [Modèle de sécurité cohérent (RBAC, ABAC, MLS, UCON, SoD, k-anonymat)](#4-modèle-de-sécurité-cohérent)
5. [Base de données : découpage et schéma](#5-base-de-données--découpage-et-schéma)
6. [Graphe de connaissances Neo4j (couche sémantique)](#6-graphe-de-connaissances-neo4j-couche-sémantique)
7. [Pipeline du Copilot (le LLM n'écrit plus de SQL)](#7-pipeline-du-copilot)
8. [Optimiseur NSGA-II (requalifié)](#8-optimiseur-nsga-ii-requalifié)
9. [RAG documentaire (recâblé)](#9-rag-documentaire-recâblé)
10. [Authentification JWT, gestion des profils et révocation](#10-authentification-jwt-gestion-des-profils-et-révocation)
11. [Interfaces et fonctionnalités (pas que le Copilot)](#11-interfaces-et-fonctionnalités)
12. [Registre des défauts et incohérences, avec leur correction](#12-registre-des-défauts-et-incohérences)
13. [Plan de réalisation](#13-plan-de-réalisation)
14. [Questions à faire valider par l'encadrante](#14-questions-à-faire-valider-par-lencadrante)
15. [Démarrage pratique et stratégie bi-machines](#15-démarrage-pratique-et-stratégie-bi-machines)
16. [ADR à rédiger](#16-adr-à-rédiger)

---

## 1. Diagnostic en une page

**Ce qui est solide et doit être gardé.**
- La chaîne PEP → PDP, avec le principe « le LLM ne décide jamais » imposé par import-linter et un test AST.
- Le journal d'audit chaîné par hachage, en ajout seul.
- `sql_guard` fondé sur l'arbre syntaxique (sqlglot) et non sur des expressions régulières.
- Le détecteur d'attaques par différence (bitsets).
- La RLS sur le RAG, avec un contrôle à trois niveaux.
- La vérification des jetons RS256 (`iam/jwt.py`), réutilisée telle quelle par l'authentification interne.
- Les tests (100 % des branches sur les modules critiques) et la CI.

**Ce qui est incohérent : la cause unique.** Tout le projet a été construit autour des **5 profils
du cahier** et de la **vue des 39 variables**. Il en découle :

| # | Incohérence de fond | Conséquence |
|---|---|---|
| I1 | RBAC, ABAC et MLS dépendent tous du rôle : la direction et le niveau MLS sont **déduits du rôle** (`iam/models.py`), l'ABAC se résume à `direction == Retail` (`pdp/engine.py:39`) | Trois modèles qui n'en font qu'un. C'est la première question du jury |
| I2 | La classification du code (`seed.cypher`) contredit la classification métier (scores en « Faible », date d'entrée en « Faible », crédits en « Haute ») | Des règles d'accès fausses par rapport au besoin |
| I3 | Le nombre 39 est écrit en dur à six endroits : vue, catalogue, `ref_colonnes`, graphe, vecteur de l'optimiseur, textes du RAG | Impossible de normaliser la base sans tout casser |
| I4 | Neo4j est une simple copie de la politique : `graph/catalog.py` n'est lu nulle part. Il porte aussi la révocation et des bitsets | « À quoi sert Neo4j ? » n'a pas de bonne réponse |
| I5 | NSGA-II tourne sur 2 à 8 variables utiles (au plus 256 combinaisons). Le front est ignoré (sélection lexicographique). Les tests le comparent à un oracle exhaustif | « Pourquoi une métaheuristique ? » n'a pas de bonne réponse |
| I7 | Le RAG est un glossaire calé sur les 5 profils, avec des textes périmés (« vue des 39 variables », « k = 15 pour tous ») | Faible valeur, contredit la refonte |

> Les identifiants sont gardés d'une version à l'autre pour la traçabilité avec les ADR.
> **I6** (comptes créés hors midPoint, RH en compte de service) est **sans objet** depuis l'abandon de midPoint.

**La refonte en une phrase.** Familles et postes au lieu des profils, un **catalogue unique** comme source
de vérité, une base normalisée, **Neo4j comme couche sémantique** qui compile le SQL (le LLM n'écrit plus de
SQL), NSGA-II déplacé sur **l'optimisation de la matrice d'accès**, une authentification légère portée par
PostgreSQL et FastAPI, et une application par famille dont le Copilot n'est qu'un des modules.

---

## 2. Périmètre et principes directeurs

### 2.1 Périmètre
- **Utilisateurs.** Le **siège social de SGA**, département **Retail et Marketing**, plus la fonction
  de contrôle (Conformité et Audit). **Pas les agences** : il n'y a donc pas de famille « Réseau » ni de
  filtrage des lignes par agence ou par région. **Pas de parcours RH** : les comptes sont déclarés dans un
  fichier versionné (partie 10).
- **Données.** 100 % synthétiques (graine fixe), aucune API cloud de LLM. Le seul trafic hors du portable
  est le dialogue avec le LLM de la station du binôme, chiffré par Tailscale (partie 15).
- **L'agence et la wilaya** restent des **axes d'analyse** (« attrition par wilaya ») et non des portées d'accès.

### 2.2 Principes non négociables
1. **Le LLM ne décide jamais.** Il traduit (texte vers JSON) et il résume. Les droits, le SQL, les
   seuils et les exports sont décidés par du code déterministe et testé.
2. **Une seule source de vérité par information.**

   | Information | Source de vérité | Projections |
   |---|---|---|
   | Catalogue des données (colonnes, sensibilité, groupes) | `policy/catalogue.yaml` (versionné) | Tables `ref.*`, graphe Neo4j, prompts |
   | Matrice d'accès famille × groupe, **postes** et habilitations | `policy/matrice.yaml` (versionnée, validée par le DPO) | PDP, `iam.poste`, graphe (`PEUT_VOIR`, `RATTACHE_A`), page « Mes accès » |
   | Identités, poste occupé, fin de contrat | `policy/utilisateurs.yaml` (versionné, modifié par revue de code) | `iam.utilisateurs`, claims du jeton |
   | État d'exécution des comptes (mot de passe haché, verrouillage, sessions, révocations) | PostgreSQL `iam.*` | Interface AUD |
   | Modèle sémantique (tables, jointures, indicateurs, synonymes) | `semantic/modele.yaml` | Graphe Neo4j |
   | Données client | PostgreSQL `core.*` | Vue matérialisée `copilot.*` |
   | Journal d'audit | PostgreSQL `audit.*` | Interface Audit |

   Le YAML décrit **qui occupe quel poste**. La base porte **ce qui se passe à l'exécution**. Aucune
   information n'est éditable aux deux endroits.
3. **Échec fermé** (*fail-closed*) partout : un composant indisponible entraîne un refus, jamais une ouverture.
   Cela vaut aussi pour le LLM distant : station éteinte, donc `503 llm_indisponible`.
4. **Défense en profondeur** : le PDP, puis le compilateur sémantique, puis `sql_guard`, puis l'anti-inférence,
   puis le contrôle de sortie.

---

## 3. Familles, postes et matrice d'accès

### 3.1 Principe
- **La famille** porte le **modèle de droits** (RBAC) : quelles colonnes et à quel niveau de détail.
- **Le poste** est rattaché à **une** famille et porte des **attributs** (ABAC). Un seul attribut de
  portée est utile : `produit`, et uniquement pour PRD.
- **La demande** porte une **finalité** (ABAC contextuel), obligatoire pour tout accès nominatif.
- Personne ne reçoit de droits directement : un compte occupe **un seul** poste, qui donne une famille.

### 3.2 Les 5 familles

| Famille | Postes | Attribut de poste | Habilitation MLS | Niveau de détail |
|---|---|---|---|---|
| **DIR – Direction et Pilotage** | Directeur Retail, Directeur Marketing, Contrôleur de gestion commerciale, Responsable animation commerciale | — | 4 | Agrégé uniquement (k ≥ 15) |
| **MKT – Marketing et Fidélisation** | Responsable CRM, Chargé de campagnes, Responsable segmentation, Responsable rétention | — | 3 | Agrégé, plus un **export de ciblage** nominatif avec la finalité `campagne` |
| **PRD – Produits et Digital** | Chef de produit (épargne, crédit PPI, crédit PPO, crédit moto, location, carte, pack), Responsable banque digitale | `produit` ∈ {epargne, ppi, ppo, moto, location, carte, pack, appli} | 3 | Agrégé uniquement (k ≥ 15). **Seule famille où le poste filtre les droits** |
| **DAT – Études et Data** | Data analyst, Chargé d'études marketing | — | 4 | Détail **pseudonymisé** avec quasi-identifiants **généralisés**, pas d'export |
| **AUD – Conformité et Audit** | DPO, Responsable conformité, RSSI | — | 0 (aucune donnée client) | Journal d'audit, politiques, revue et révocation des comptes, front de Pareto |

Regroupements faits par rapport à la liste initiale de 9 familles, tous **[À VALIDER]** :
- Digital entre dans Produits, avec le poste « Responsable banque digitale » et `produit = appli`.
- Fidélisation entre dans Marketing : mêmes besoins en listes et en scores.
- Pilotage entre dans Direction : agrégats globaux dans les deux cas.
- Animation réseau est retirée : l'outil sert le siège. Le « Responsable animation commerciale » du siège
  rejoint Direction, car il suit les agences en agrégé.
- La famille Administration (RH et IAM) de la version 1 est supprimée avec le parcours RH.

### 3.3 Groupes de colonnes (utilisés par la matrice)

| Groupe | Colonnes (après normalisation) | Sensibilité (rang) |
|---|---|---|
| `IDENTIFIANT` | `radical` | Hors rang : stocké à part (`core.client_identite`) |
| `QUASI_ID` | `age`, `date_entree_relation`, `code_agence`, `wilaya` | 2 (Moyenne) |
| `REFERENTIEL` | `segment`, `categorie_client` | 1 (Faible) |
| `ACTIVITE` | `top_client_actif`, `top_csm` (fournis par la source) | 1 (Faible) |
| `PRODUITS` | détention de chaque produit (`client_produit`) et `top_engagement` | 2 (Moyenne) |
| `SCORE_ATTRITION` | score d'attrition | 3 (Restreinte) |
| `SCORES_APPETENCE` | scores d'appétence par produit | 3 (Restreinte) |
| `FLUX` | montants et fréquences de débit et de crédit par mois | 4 (Sensible) |

> Cette classification **remplace** celle de `seed.cypher` (correction de l'incohérence I2). Elle suit le
> tableau métier : quasi-identifiants avec agrégation obligatoire, produits internes, scores restreints, flux sensibles.
> **Tranché (2026-12-18, dictionnaire des données)** : « TOP Engagement » est **binaire** (« existence d'un engagement
> bancaire ») : il entre dans `PRODUITS`.

### 3.4 Modes d'accès

| Mode | Signification |
|---|---|
| `REFUSE` | La colonne n'apparaît jamais, même dans un filtre |
| `AGREGE` | Seulement dans `COUNT`, `AVG`, `SUM` et les taux, par groupes d'au moins 15 clients distincts. **MIN et MAX sont interdits** |
| `GENERALISE` | En détail, mais généralisée : âge en tranches de 10 ans, année d'entrée, wilaya (l'agence est refusée) |
| `PSEUDONYMISE` | L'identifiant est remplacé par `HMAC-SHA256(clé secrète, radical)` |
| `CLAIR` | En détail, valeur exacte (réservé à DAT, ligne par ligne, jamais pour l'identifiant) |
| `EXPORT_FINALISE` | En clair, **seulement** dans un export journalisé avec la finalité `campagne`, jamais affiché dans le chat |

### 3.5 Matrice d'accès (famille × groupe)

| Groupe | DIR | MKT | PRD (produit = X) | DAT | AUD |
|---|---|---|---|---|---|
| IDENTIFIANT | REFUSE | EXPORT_FINALISE | REFUSE | PSEUDONYMISE | REFUSE |
| QUASI_ID | AGREGE | AGREGE (tranche d'âge et wilaya dans l'export) | AGREGE | GENERALISE | REFUSE |
| REFERENTIEL | AGREGE | AGREGE | AGREGE | CLAIR | REFUSE |
| ACTIVITE | AGREGE | AGREGE | AGREGE | CLAIR | REFUSE |
| PRODUITS | AGREGE | AGREGE | AGREGE (tous produits : analyse de ventes croisées) | CLAIR | REFUSE |
| SCORE_ATTRITION | AGREGE | AGREGE (+ export) | AGREGE | CLAIR | REFUSE |
| SCORES_APPETENCE | AGREGE | AGREGE (+ export) | **AGREGE, seulement le score de son produit X** | CLAIR | REFUSE |
| FLUX | AGREGE | **REFUSE** (« sans montants ») | REFUSE | CLAIR | REFUSE |

Ce que voit **AUD** en plus des données (qu'il ne voit pas) : le journal d'audit, la matrice, les décisions
du PDP, les comptes et leur état, la revue des accès et le front de Pareto de l'optimiseur.

**[À VALIDER]** : le chef de produit a-t-il droit à une liste nominative des clients à fort score de son produit ?
Ce document suppose que **non** (agrégé seulement). Si c'est oui, on lui ajoute `EXPORT_FINALISE`.

### 3.6 Séparation des tâches (SoD)

Avec un seul poste par compte, la règle de la version 1 (« ne pas cumuler AUD et une famille de données »)
devient toujours vraie par construction. La SoD est donc portée à **deux niveaux**.

**SoD structurelle (garantie par le schéma).**
- Un compte occupe **exactement un** poste, donc une famille : contrainte de clé étrangère composite
  `(poste, famille)` vers `iam.poste` (partie 5.5).
- AUD a l'habilitation 0 et `REFUSE` sur tous les groupes : un contrôleur ne voit jamais les données qu'il contrôle.

**SoD dynamique (vérifiée par le PDP sur les actions).**

| Règle | Action contrôlée | Vérification |
|---|---|---|
| S1 | Un membre d'AUD ne peut ni révoquer ni réviser **son propre** compte | PDP, sur `/aud/comptes/*` |
| S2 | L'auteur d'une campagne MKT ne valide pas **son propre** export de ciblage (double validation) **[À VALIDER]** | PDP, sur `/mkt/exports/{id}/valider` |
| S3 | Le DPO qui **choisit** une matrice sur le front de Pareto n'est pas la personne qui la **fusionne** dans `policy/matrice.yaml` | Revue de code obligatoire (auteur ≠ relecteur) |
| S4 | Toute création ou modification de compte passe par une revue de code sur `policy/utilisateurs.yaml` | Auteur ≠ relecteur, protection de branche |

S1 et S2 sont testées comme des règles du PDP (refus motivé `sod_violation`). S3 et S4 sont des règles de
processus, documentées dans l'ADR 0019 et vérifiables dans l'historique Git.

---

## 4. Modèle de sécurité cohérent

Correction de l'incohérence I1 : chaque modèle s'appuie désormais sur **une information différente**.

| Modèle | S'appuie sur | Règle |
|---|---|---|
| **RBAC** | La **famille** (claim `famille`) | Mode d'accès par groupe (matrice 3.5) |
| **ABAC** | Les attributs du **poste** (`produit`), de la **demande** (`finalite`) et du **contexte** (heure, canal) | PRD ne voit que le score d'appétence de son produit. L'export exige `finalite = campagne` et un plafond de lignes |
| **MLS (Bell-LaPadula)** | **Habilitation** de la famille (0 à 4) comparée au **rang** de sensibilité effectif de la colonne | Pas de lecture vers le haut : habilitation ≥ rang effectif. Pas d'écriture vers le bas : DAT (habilitation 4) **n'exporte rien** |
| **UCON** | `valid_until` (fin de CDD) et l'état du compte et de la session | Refus dès la date de fin. Révocation immédiate au changement de poste ou sur décision d'AUD |
| **SoD** | Le poste unique et l'auteur des actions | Partie 3.6 |
| **k-anonymat** | Le **nombre de clients distincts** par groupe | `COUNT(DISTINCT id_client) >= 15` pour tout mode `AGREGE`. Classes d'équivalence ≥ 15 sur les quasi-identifiants généralisés pour `GENERALISE` |
| **Anti-inférence** | L'historique des groupes déjà publiés pour l'utilisateur | `0 < |A Δ B| < 15` entraîne un refus (déjà en place, déplacé dans PostgreSQL) |

Points précis :
- **Le claim `mls` disparaît du jeton.** L'habilitation se **déduit de la famille** dans `matrice.yaml` :
  le jeton dit qui tu es, la politique dit ce que tu peux voir.
- **Le claim `direction` disparaît** : il ne discriminait plus rien, puisque tout le monde est au siège.
- **Les claims du jeton** : `sub`, `famille`, `poste`, `produit` (facultatif, PRD seulement) et `valid_until`.
  Ils sont émis par FastAPI à partir de `iam.utilisateurs` (partie 10).
- **Le jeton n'est pas cru sur parole pour l'UCON** : à chaque requête, le PEP relit `actif` et `valid_until`
  dans `iam.utilisateurs` (cache de 30 s au plus). Un jeton encore valide d'un compte désactivé est refusé.
- **Le rang effectif** : agréger ou pseudonymiser une colonne abaisse son rang d'un niveau (plancher 1),
  comme dans l'ADR 0006.
- **k = 15 n'est plus appliqué uniformément**. Il s'applique au mode `AGREGE` et aux classes de `GENERALISE`.
  L'export MKT n'y est pas soumis : il est protégé par la finalité, le plafond, la double validation, la
  journalisation et l'absence de montants.

---

## 5. Base de données : découpage et schéma

### 5.1 Schémas PostgreSQL

| Schéma | Contenu | Qui y accède |
|---|---|---|
| `ref` | Référentiels : wilaya, agence, segment, catégorie client, produit, modèle de score | Lecture pour tous les rôles techniques |
| `core` | Données client normalisées | Le chargeur (écriture), la vue matérialisée (lecture) |
| `copilot` | **Vue matérialisée** dénormalisée et généralisée, servie au Copilot | `sga_app_reader` (lecture seule) |
| `iam` | Postes, **utilisateurs**, sessions, **registre de révocation**, revue des accès | `sga_auth` (le service d'authentification et le chargeur du YAML) |
| `securite` | **Historique anti-inférence** (groupes publiés), `client_index` | `sga_inference` |
| `mkt` | Campagnes et exports de ciblage | L'API (journal des exports) |
| `audit` | Journal chaîné | En ajout seul. Lecture pour AUD |

`sga_app_reader` n'a **aucun** droit sur `iam` : la requête du Copilot ne peut pas lire les hachés de mots de passe.

### 5.2 Schéma `ref` et `core`

```sql
-- ===== Référentiels =====
CREATE TABLE ref.wilaya   (code_wilaya smallint PRIMARY KEY, libelle text NOT NULL);
CREATE TABLE ref.agence   (code_agence char(3) PRIMARY KEY, libelle text NOT NULL,
                           code_wilaya smallint NOT NULL REFERENCES ref.wilaya);
CREATE TABLE ref.segment  (id_segment smallint PRIMARY KEY, libelle text NOT NULL UNIQUE);
CREATE TABLE ref.categorie_client (id_categorie smallint PRIMARY KEY, libelle text NOT NULL UNIQUE);
CREATE TABLE ref.produit  (code_produit text PRIMARY KEY, libelle text NOT NULL,
                           famille_produit text NOT NULL
                             CHECK (famille_produit IN ('compte','epargne','credit','monetique','digital')));
CREATE TABLE ref.modele_score (code_modele text PRIMARY KEY, libelle text NOT NULL,
                           type text NOT NULL CHECK (type IN ('attrition','appetence')),
                           code_produit text REFERENCES ref.produit,      -- NULL pour l'attrition
                           CHECK ((type = 'attrition') = (code_produit IS NULL)));

-- ===== Cœur client =====
-- L'identifiant direct est isolé : seule la fonction d'export et la fonction HMAC y accèdent.
CREATE TABLE core.client_identite (id_client bigint PRIMARY KEY, radical char(8) NOT NULL UNIQUE);

CREATE TABLE core.client (
  id_client            bigint   PRIMARY KEY REFERENCES core.client_identite,
  age                  smallint NOT NULL CHECK (age BETWEEN 18 AND 110),
  date_entree_relation date     NOT NULL,
  id_categorie         smallint NOT NULL REFERENCES ref.categorie_client,
  id_segment           smallint NOT NULL REFERENCES ref.segment,
  code_agence          char(3)  NOT NULL REFERENCES ref.agence,
  -- Wilaya de rattachement du client : le plus souvent celle de son agence, mais pas toujours (Q3).
  code_wilaya          smallint NOT NULL REFERENCES ref.wilaya,
  -- Indicateurs fournis tels quels par la source (Q4, Q5) : aucune règle de calcul n'est connue.
  top_client_actif     boolean  NOT NULL,
  top_csm              boolean  NOT NULL,          -- client sans mouvement
  top_engagement       boolean  NOT NULL           -- existence d'un engagement bancaire
);

CREATE TABLE core.client_produit (           -- format long : une ligne par produit détenu
  id_client         bigint NOT NULL REFERENCES core.client,
  code_produit      text   NOT NULL REFERENCES ref.produit,
  date_souscription date,
  PRIMARY KEY (id_client, code_produit));

CREATE TABLE core.client_score (             -- format long et historisé
  id_client   bigint       NOT NULL REFERENCES core.client,
  code_modele text         NOT NULL REFERENCES ref.modele_score,
  date_calcul date         NOT NULL,
  valeur      numeric(5,4) NOT NULL CHECK (valeur BETWEEN 0 AND 1),
  PRIMARY KEY (id_client, code_modele, date_calcul));

CREATE TABLE core.mouvement_mensuel (
  id_client      bigint        NOT NULL REFERENCES core.client,
  mois           date          NOT NULL CHECK (mois = date_trunc('month', mois)::date),
  debit_montant  numeric(14,2) NOT NULL CHECK (debit_montant  >= 0),
  debit_freq     integer       NOT NULL CHECK (debit_freq     >= 0),
  credit_montant numeric(14,2) NOT NULL CHECK (credit_montant >= 0),
  credit_freq    integer       NOT NULL CHECK (credit_freq    >= 0),
  PRIMARY KEY (id_client, mois));
```

### 5.3 Correspondance avec les 39 anciennes variables

| Ancienne variable | Nouvel emplacement |
|---|---|
| `radical` | `core.client_identite.radical` |
| `date_entree_relation`, `age` | `core.client` |
| `libelle_profil_sga` | `ref.categorie_client` (renommé pour ne plus être confondu avec les profils utilisateurs) |
| `wilaya`, `code_agence` | `core.client.code_wilaya` (wilaya du client) et `core.client.code_agence` → `ref.agence` (Q3 : elles diffèrent parfois) |
| `libelle_segment` | `ref.segment` |
| `top_client_actif`, `top_csm` | Colonnes de `core.client`, **stockées telles que fournies** : le dictionnaire les définit sans règle de calcul (Q5) |
| `cpt_cheque_dinars_115`, `cpt_devise_122`, `cpt_ccp_128` | Lignes de `client_produit`, produits de la famille `compte` |
| `top_epargne`, `top_carte`, `pack`, `appli`, `top_credit_ppi`, `top_credit_ppo`, `credit_moto`, `credit_location` | Lignes de `client_produit` |
| `top_engagement` | Colonne de `core.client` (indicateur global fourni par la source, pas un produit souscrit) |
| `score_attrition` | `client_score` avec `code_modele = 'attrition'` |
| `score_appetence_*` (épargne, carte, appli, ppi, ppo) | `client_score` avec `code_modele = 'app_<produit>'` |
| Les 12 variables de flux (janvier à mars) | `core.mouvement_mensuel`, 3 lignes par client |

### 5.4 Vue matérialisée du Copilot

`copilot.client_360` : une ligne par client, avec `id_client`, la **tranche d'âge**, l'**année d'entrée**,
la wilaya, l'agence, le segment, la catégorie, l'activité, le CSM et l'engagement, un indicateur par produit,
le dernier score par modèle, et les flux pivotés par mois.
- `REFRESH MATERIALIZED VIEW CONCURRENTLY` après chaque chargement (cela exige un index unique sur `id_client`).
- Index sur `(wilaya)`, `(id_segment)` et `(code_agence)`.
- Elle **remplace** `v_clients_39_vars`, qui refaisait un GROUP BY sur 600 000 lignes à chaque requête.
- Le compilateur sémantique interroge **les tables `core` pour les jointures déclarées**, et la vue pour les
  questions simples, plus rapides.

### 5.5 Schémas `iam`, `mkt` et `securite`

```sql
-- ===== Identités et authentification =====
-- Projection de policy/matrice.yaml (postes) : jamais éditée à la main.
CREATE TABLE iam.poste (
  code      text PRIMARY KEY,                       -- ex. 'CDP_EPARGNE'
  libelle   text NOT NULL,
  famille   text NOT NULL CHECK (famille IN ('DIR','MKT','PRD','DAT','AUD')),
  produit   text REFERENCES ref.produit,            -- portée ABAC, PRD seulement
  CHECK ((famille = 'PRD') = (produit IS NOT NULL)),
  UNIQUE (code, famille));

-- Projection de policy/utilisateurs.yaml, plus l'état d'exécution du compte.
CREATE TABLE iam.utilisateurs (
  sub                 text PRIMARY KEY,             -- identifiant stable, ex. 'u-mkt-01'
  login               text NOT NULL UNIQUE,
  nom                 text NOT NULL,
  prenom              text NOT NULL,
  poste               text NOT NULL,
  famille             text NOT NULL,
  produit             text,                         -- recopié du poste, pour les claims
  valid_until         timestamptz,                  -- fin de CDD (UCON), NULL pour un CDI
  mot_de_passe_hache  text,                         -- argon2id ; NULL = connexion par mot de passe impossible
  actif               boolean NOT NULL DEFAULT true,
  echecs_connexion    smallint NOT NULL DEFAULT 0,
  verrouille_jusqua   timestamptz,
  version_source      text NOT NULL,                -- empreinte du YAML chargé
  synchro_at          timestamptz NOT NULL,
  FOREIGN KEY (poste, famille) REFERENCES iam.poste (code, famille));  -- un compte = un poste = une famille

-- Sessions : un jeton de rafraîchissement opaque, stocké haché.
CREATE TABLE iam.session (
  id_session   uuid PRIMARY KEY,
  sub          text NOT NULL REFERENCES iam.utilisateurs,
  hache        bytea NOT NULL,                      -- SHA-256 du jeton de rafraîchissement
  cree_le      timestamptz NOT NULL DEFAULT now(),
  expire_le    timestamptz NOT NULL);
CREATE INDEX ON iam.session (sub);

-- Révocation immédiate : tout jeton émis avant revoked_before est refusé.
CREATE TABLE iam.revocation (
  sub            text PRIMARY KEY REFERENCES iam.utilisateurs,
  revoked_before timestamptz NOT NULL,
  motif          text NOT NULL,                     -- 'decision_aud', 'changement_poste', 'fin_contrat'...
  revoque_par    text NOT NULL,                     -- sub de l'acteur ou 'systeme'
  CHECK (revoque_par <> sub));                      -- SoD S1 : personne ne se révoque soi-même

-- Revue périodique des accès (remplace les campagnes de certification de midPoint).
CREATE TABLE iam.revue_acces (
  id_revue     bigserial PRIMARY KEY,
  campagne     text NOT NULL,                       -- ex. '2027-T1'
  sub_revu     text NOT NULL REFERENCES iam.utilisateurs,
  decision     text NOT NULL CHECK (decision IN ('confirme','a_revoquer')),
  commentaire  text,
  revu_par     text NOT NULL,
  revu_le      timestamptz NOT NULL DEFAULT now(),
  CHECK (revu_par <> sub_revu),                     -- SoD S1
  UNIQUE (campagne, sub_revu));

-- ===== Marketing =====
CREATE TABLE mkt.campagne (id_campagne bigserial PRIMARY KEY, nom text NOT NULL,
                           finalite text NOT NULL CHECK (finalite = 'campagne'),
                           cree_par text NOT NULL, cree_le timestamptz NOT NULL DEFAULT now());
CREATE TABLE mkt.export_ciblage (id_export bigserial PRIMARY KEY,
                           id_campagne bigint NOT NULL REFERENCES mkt.campagne,
                           nb_lignes integer NOT NULL CHECK (nb_lignes BETWEEN 1 AND 5000),
                           requete_semantique jsonb NOT NULL,
                           demande_par text NOT NULL,
                           valide_par  text,                     -- SoD S2 : double validation
                           CHECK (valide_par IS NULL OR valide_par <> demande_par),
                           audit_seq bigint NOT NULL,
                           cree_le timestamptz NOT NULL DEFAULT now());

-- ===== Anti-inférence =====
CREATE TABLE securite.groupe_publie (sub text NOT NULL, audit_seq bigint NOT NULL, ord integer NOT NULL,
                           bits bytea NOT NULL, taille integer NOT NULL, publie_le timestamptz NOT NULL,
                           PRIMARY KEY (audit_seq, ord));
CREATE INDEX ON securite.groupe_publie (sub, publie_le);   -- purge à 90 jours et recherche par utilisateur
```

> **Pourquoi PostgreSQL et plus Neo4j** pour la révocation et l'historique : la vérification
> anti-inférence et l'enregistrement se font dans **une seule transaction** avec
> `pg_advisory_xact_lock(hashtext(sub))`. Cela corrige la course entre la vérification et l'enregistrement
> (défaut D5), et une panne de Neo4j ne bloque plus l'authentification.

---

## 6. Graphe de connaissances Neo4j (couche sémantique)

Correction de l'incohérence I4 : Neo4j devient **le cerveau sémantique** du Copilot. Il ne porte **plus**
ni la révocation, ni les bitsets, ni les identités.

### 6.1 Modèle du graphe

**Nœuds**

| Label | Propriétés principales | Source |
|---|---|---|
| `:Table` | `nom`, `schema`, `grain` (client, client×produit, client×mois…) | `semantic/modele.yaml` |
| `:Colonne` | `nom`, `type`, `groupe`, `rang`, `libelle` | `policy/catalogue.yaml` |
| `:Groupe` | `nom` (IDENTIFIANT, QUASI_ID…), `rang` | `catalogue.yaml` |
| `:Indicateur` | `nom`, `libelle`, `formule` (gabarit SQL), `agregat` (true) | `modele.yaml` |
| `:Dimension` | `nom`, `libelle`, `colonne`, `generalisation` (ex. tranches d'âge) | `modele.yaml` |
| `:Produit` | `code`, `libelle`, `famille_produit` | `ref.produit` |
| `:ModeleScore` | `code`, `type` | `ref.modele_score` |
| `:Synonyme` | `texte` (« épargnants », « taux d'équipement », « churn »…) | `modele.yaml` |
| `:Famille` | `code` (DIR, MKT, PRD, DAT, AUD), `habilitation` | `matrice.yaml` |
| `:Poste` | `code`, `libelle`, `attribut_portee` | `matrice.yaml` (section `postes`) |
| `:Finalite` | `code` (`campagne`, `etude`, `pilotage`) | `matrice.yaml` |

Le graphe ne contient **aucune personne** : il décrit des postes et des droits, pas qui les occupe.

**Relations**

| Relation | Sens |
|---|---|
| `(:Colonne)-[:DANS]->(:Table)` | Emplacement physique |
| `(:Colonne)-[:DU_GROUPE]->(:Groupe)` | Classification |
| `(:Table)-[:JOINT_AVEC {cle_gauche, cle_droite, cardinalite}]->(:Table)` | **Chemins de jointure autorisés** (les seuls que le compilateur emprunte) |
| `(:Indicateur)-[:UTILISE]->(:Colonne)` | Colonnes nécessaires au calcul |
| `(:Indicateur)-[:PAR_PRODUIT]->(:Produit)` | Indicateurs paramétrés par produit (taux de détention, potentiel) |
| `(:Dimension)-[:SUR]->(:Colonne)` | Axe d'analyse |
| `(:Produit)-[:A_POUR_SCORE]->(:ModeleScore)` | Lien produit et score d'appétence (sert à l'ABAC de PRD) |
| `(:Synonyme)-[:DESIGNE]->(:Indicateur\|:Dimension\|:Produit)` | Vocabulaire métier |
| `(:Poste)-[:RATTACHE_A]->(:Famille)` | Hiérarchie |
| `(:Poste)-[:LIMITE_A]->(:Produit)` | Attribut ABAC du poste |
| `(:Famille)-[:PEUT_VOIR {mode}]->(:Groupe)` | **Projection** de `matrice.yaml` (non éditable dans le graphe) |
| `(:Famille)-[:PEUT_DECLARER]->(:Finalite)` | Finalités autorisées par famille |

### 6.2 Exemple de contenu

```cypher
// Tables et jointures
MERGE (c:Table {nom:'client', grain:'client'})
MERGE (cp:Table {nom:'client_produit', grain:'client_produit'})
MERGE (cs:Table {nom:'client_score', grain:'client_modele_date'})
MERGE (mm:Table {nom:'mouvement_mensuel', grain:'client_mois'})
MERGE (ag:Table {nom:'agence', grain:'agence'})
MERGE (cp)-[:JOINT_AVEC {cle_gauche:'id_client', cle_droite:'id_client', cardinalite:'N-1'}]->(c)
MERGE (cs)-[:JOINT_AVEC {cle_gauche:'id_client', cle_droite:'id_client', cardinalite:'N-1'}]->(c)
MERGE (mm)-[:JOINT_AVEC {cle_gauche:'id_client', cle_droite:'id_client', cardinalite:'N-1'}]->(c)
MERGE (c)-[:JOINT_AVEC {cle_gauche:'code_agence', cle_droite:'code_agence', cardinalite:'N-1'}]->(ag)

// Indicateur paramétré par produit
MERGE (i:Indicateur {nom:'taux_detention', libelle:'Taux de détention',
       formule:'COUNT(DISTINCT cp.id_client) FILTER (WHERE cp.code_produit = :produit)::numeric / COUNT(DISTINCT c.id_client)'})
MERGE (s:Synonyme {texte:'taux d''équipement'})-[:DESIGNE]->(i)

// Famille, poste, ABAC
MERGE (f:Famille {code:'PRD', habilitation:3})
MERGE (p:Poste {code:'CDP_EPARGNE', libelle:'Chef de produit Épargne', attribut_portee:'produit'})
MERGE (p)-[:RATTACHE_A]->(f)
MERGE (p)-[:LIMITE_A]->(:Produit {code:'epargne'})
```

### 6.3 Comment le graphe sert le Copilot
1. **Contexte du LLM filtré.** Pour un utilisateur PRD/épargne, on extrait **le sous-graphe visible** :
   indicateurs, dimensions et synonymes dont toutes les colonnes ont un mode différent de `REFUSE` pour sa
   famille et son poste. Le LLM ne voit **jamais** l'existence des colonnes interdites.
2. **Résolution du vocabulaire.** « épargnants » → `Produit epargne`, « churn » → `score_attrition`.
3. **Chemin de jointure.** Le compilateur demande le plus court chemin `JOINT_AVEC` entre les tables
   nécessaires (`shortestPath`). Aucun chemin, donc refus.
4. **Explication.** « Mes accès » et « pourquoi ce refus » lisent `PEUT_VOIR` et `LIMITE_A`.

### 6.4 Règles de cohérence du graphe
- Le graphe est **généré** (`python -m sga.graph seed`) à partir des trois fichiers YAML de politique et de
  sémantique et des tables `ref`. On ne l'édite **jamais** à la main.
- Un test vérifie que chaque `Colonne` du graphe existe dans `information_schema` et inversement.
- Un test vérifie que chaque `PEUT_VOIR` correspond exactement à `matrice.yaml`, et chaque `Poste` à `iam.poste`.
- Si Neo4j est indisponible, `/ask` répond `503 semantique_indisponible` (échec fermé). L'authentification
  et les tableaux de bord précalculés continuent de fonctionner.

---

## 7. Pipeline du Copilot

### 7.1 Nouveau flux

```
Question
  → PEP d'entrée : jeton RS256 émis par l'API, révocation (iam.revocation),
                   état du compte et UCON valid_until (iam.utilisateurs)
  → Contexte sémantique visible (Neo4j, filtré famille et poste)
  → LLM n° 1 : question → requête sémantique JSON (schéma contraint)
  → Validation déterministe du JSON (indicateurs et dimensions connus et visibles)
  → PDP (moteur Python) : RBAC, ABAC, MLS, UCON, SoD par colonne nécessaire
  → Compilateur sémantique : SQL avec jointures, généralisation, COUNT(DISTINCT id_client) et HAVING ≥ 15
  → sql_guard (défense en profondeur : jointures déclarées seulement, pas de MIN ni de MAX sur AGREGE)
  → Anti-inférence (PostgreSQL, même transaction que l'enregistrement)
  → Exécution (rôle en lecture seule, délai maximal, limite de lignes)
  → Contrôle de sortie (k par ligne, masquage) → graphique ECharts déterministe
  → LLM n° 2 (facultatif) : phrase de synthèse à partir du résultat déjà filtré
  → Journal d'audit chaîné
```

Le LLM est atteint par l'interface `LlmClient` (partie 15.4). Le pipeline ignore s'il parle à un
simulateur, à un modèle local sur CPU ou au GPU de la station : seules la latence et la qualité changent.

### 7.2 Format de la requête sémantique (sortie du LLM)

```json
{
  "outil": "donnees",
  "indicateurs": [{"nom": "taux_detention", "produit": "epargne"}],
  "dimensions": ["wilaya", "segment"],
  "filtres": [{"champ": "score_attrition", "op": ">", "valeur": 0.7}],
  "tri": {"champ": "taux_detention", "sens": "desc"},
  "limite": 20,
  "graphique": "barres"
}
```

### 7.3 Ce que cela change
- **Le LLM n'écrit plus de SQL.** On supprime la génération SQL et sa relance : une étape LLM en moins,
  soit environ 40 % de latence en moins, et toute la surface d'injection SQL disparaît.
- **Les jointures sont réelles et sûres** : produits × scores × flux × agences.
- **Le moindre privilège est garanti par construction** : le compilateur ne sélectionne que les colonnes
  nécessaires à l'indicateur. L'optimiseur n'a plus de rôle à l'exécution (partie 8).
- **Les petits groupes sont masqués** (`HAVING COUNT(DISTINCT id_client) >= 15`) et la réponse indique
  « n groupes masqués ». L'anti-inférence reste active, car le masquage seul ne protège pas contre les différences.
- **Z3** : il **prouve les invariants** de la matrice en CI (partie 8.4). Le moteur Python décide à
  l'exécution (équivalence déjà testée). **[À VALIDER]** si le cahier exige Z3 pendant l'exécution.
- **Le découpage de `pipeline.ask`** se fait en étapes nommées (`entree`, `semantique`, `decision`,
  `compilation`, `controle`, `execution`, `sortie`), chacune testable seule.
- **Le mode `mock` permet de tester tout ce pipeline sans GPU** : les questions du benchmark ont une
  requête sémantique attendue, que le simulateur renvoie. Toutes les étapes après le LLM tournent pour de vrai.

---

## 8. Optimiseur NSGA-II (requalifié)

### 8.1 Pourquoi l'optimiseur actuel ne tient pas
- **L'espace de recherche est minuscule** : seules les colonnes de la question sont candidates (2 à 8),
  soit au plus 256 combinaisons. La population est même plafonnée à 2ⁿ/4 (`optimizer/nsga.py:70`), et les
  tests comparent le résultat à un **oracle exhaustif**.
- **Le front de Pareto est calculé puis jeté** : `_pick` (`nsga.py:83`) prend d'abord l'utilité maximale.
  C'est un problème à un objectif déguisé.
- **Les substituts violent le moindre privilège ou le sens** (`tools/needs.py`) :
  - `wilaya → code_agence` remplace une colonne par une colonne plus fine, donc plus identifiante ;
  - `top_epargne → score_appetence_epargne` remplace une détention par une probabilité, donc donne une réponse fausse ;
  - `segment ↔ profil SGA` relie deux concepts différents.
- **Il dépend du vecteur de 39 variables**, ce qui est incompatible avec le schéma normalisé.

### 8.2 Nouveau rôle : optimiser la matrice d'accès (hors ligne)

C'est un vrai problème multi-objectif, combinatoire et de grande taille, donc une métaheuristique s'y justifie.

**Variables.** Pour chaque couple (famille de données, groupe) avec 4 familles de données (DIR, MKT, PRD,
DAT) × 8 groupes, et pour PRD par produit sur les scores, un mode ∈ {REFUSE, AGREGE, GENERALISE,
PSEUDONYMISE, CLAIR, EXPORT_FINALISE}, restreint aux modes applicables au groupe.

AUD n'est **pas** une variable : sa ligne est fixée à `REFUSE` partout. Le passage de 6 à 5 familles ne
change donc **pas** l'espace de recherche (ADM était lui aussi fixé à `REFUSE`).

Ordre de grandeur : de 4 à 6 modes sur environ 40 positions, soit plus de 10²⁴ matrices. Avec une
granularité **colonne** plutôt que groupe (environ 35 colonnes), on dépasse 10⁸⁰ : l'énumération est impossible.

**Objectifs** (à minimiser) :
1. `-couverture` : la part des **questions métier de référence** de chaque famille qui deviennent
   répondables, pondérée par leur importance (corpus de 20 à 30 questions par famille, rédigées avec
   l'encadrante). Chaque question est annotée par ses indicateurs et dimensions, que `semantic/modele.yaml`
   traduit en colonnes nécessaires : une question est répondable si toutes ses colonnes ont un mode utile
   pour la famille. Ce calcul n'a **pas besoin du compilateur SQL** : l'optimiseur ne dépend donc pas de l'étape 3.
2. `exposition` : la somme, sur les familles et les colonnes, de `poids(rang effectif) × effectif estimé de la famille`.
   L'effectif d'une famille se compte dans `policy/utilisateurs.yaml`.
3. `complexite` : le nombre d'exceptions à la règle par défaut du groupe (une politique simple est auditable).

**Contraintes dures** (une matrice invalide est réparée ou pénalisée) :
- MLS : rang effectif ≤ habilitation de la famille ;
- AUD : tout à REFUSE (aucune famille ne cumule contrôle et accès aux données) ;
- FLUX : REFUSE pour MKT et PRD (exigence métier « sans montants ») ;
- IDENTIFIANT jamais en CLAIR ;
- DAT : aucun mode `EXPORT_FINALISE` (pas d'écriture vers le bas).

**Opérateurs** (pymoo) : codage entier, échantillonnage aléatoire sur les modes autorisés plus la
matrice actuelle comme individu initial, croisement uniforme, mutation entière, réparation des
contraintes dures, `seed = 42`.

**Résultat** : un **front de Pareto** de matrices, présenté au DPO dans l'interface Audit
(« + 8 % de couverture pour + 12 % d'exposition »). Le DPO **choisit**, et le choix produit une proposition
de `policy/matrice.yaml`, vérifiée par Z3 puis fusionnée par une autre personne (SoD S3).
**L'humain décide, l'algorithme éclaire.**

### 8.3 Ce qui reste à l'exécution
Rien d'heuristique : le compilateur sémantique ne prend que les colonnes nécessaires. Les **substituts
sont supprimés**. Seules les **équivalences déclarées** dans `modele.yaml` restent possibles, et
uniquement vers une colonne **moins** sensible et de même sens (ex. tranche d'âge à la place de l'âge).
La réponse le signale toujours.

### 8.4 Vérification
- **Z3** prouve, pour toute matrice candidate, les invariants de 8.2 : contraintes dures, aucun chemin de
  jointure qui expose l'identifiant, etc. Une matrice qui échoue n'est jamais proposée.
- **Une métrique de qualité du front** : l'hypervolume, comparé à une recherche aléatoire et à une
  recherche gloutonne de même budget. C'est l'argument scientifique du chapitre.
- **Le temps** : hors ligne, quelques minutes sur le portable sont acceptables. L'exigence de moins de
  2 secondes du cahier ne s'applique plus à l'optimiseur. **[À VALIDER]** avec l'encadrante, car c'est un écart au cahier.

### 8.5 Alternative si l'encadrante tient au fonctionnement pendant l'exécution
Optimiser **la généralisation des quasi-identifiants** pour une requête de DAT : niveaux d'âge (exact,
5 ans, 10 ans), de géographie (agence, wilaya), de date (jour, mois, année). Les objectifs sont la perte
d'information et le risque (taille de la plus petite classe), sous la contrainte que toutes les classes
comptent au moins 15 clients. Le problème est classique (algorithmes génétiques pour le k-anonymat), mais
l'espace reste petit. C'est donc un argument plus faible que 8.2.

---

## 9. RAG documentaire (recâblé)

### 9.1 Défauts actuels
- Compartiments et rangs calés sur les 5 profils. Le compartiment « Technique » n'a plus de lecteur.
- Textes périmés : « vue des 39 variables », Product Owner, Data Scientist, « k = 15 pour tous ».
- Pas de **seuil de pertinence** : 4 extraits remontent même hors sujet.
- Routage glossaire/données mal fait par le 1.5b. Pas de question de glossaire dans le benchmark.
- Valeur métier faible : il ne fait que définir des termes.

### 9.2 Nouveau rôle : trois usages
1. **Enrichir la traduction sémantique.** Les définitions métier sont injectées dans le prompt du LLM
   n° 1, par exemple « un score d'attrition élevé est supérieur à 0,7 » ou la définition du dictionnaire
   (« Top CSM : client sans mouvement »). Le graphe donne la **structure**, le RAG donne le **sens**.
2. **Répondre aux questions documentaires** : procédures, fiches produits, règles de campagne.
3. **Expliquer les refus** : un extrait de la politique d'accès lisible, pour la page « Mes accès ».

### 9.3 Corpus cible (synthétique, de 30 à 40 documents)

| Catégorie | Exemples | Visibilité |
|---|---|---|
| Dictionnaire des indicateurs | Taux de détention, taux d'équipement, attrition, potentiel | DIR, MKT, PRD, DAT |
| Fiches produits | Épargne, PPI, PPO, moto, location, carte, pack, appli | DIR, MKT, PRD, DAT. Fiche détaillée pour PRD selon le produit |
| Règles métier | Seuils de score, définition d'un client actif ou CSM | DIR, MKT, PRD, DAT |
| Procédures marketing | Montage d'une campagne, règles d'export, double validation, opposition client | MKT |
| Méthodologie data | Construction des scores, pseudonymisation, généralisation | DAT |
| Politique d'accès expliquée | Ce que voit chaque famille et pourquoi | Les 5 familles |
| Procédures de contrôle | Revue des accès, révocation d'un compte, traitement d'une alerte d'inférence | AUD |

**Étiquetage** : chaque document porte une liste de `familles` autorisées et un `rang` (1 à 4).
- La RLS se fait sur `familles && current_setting('sga.famille')` et `rang <= habilitation`.
- Le contrôle à trois niveaux actuel est conservé : PDP, RLS, `ensure_visible`.
- Les phrases-témoins `CANARY-…` sont conservées.

### 9.4 Qualité de recherche
- **Recherche hybride** : plein texte PostgreSQL (`tsvector`, configuration `french`) plus vecteurs
  pgvector, fusionnés par rang réciproque (RRF).
- **Seuil de similarité** : en dessous, la réponse est « aucun document pertinent ».
- **Jeu d'évaluation** de 30 questions avec les documents attendus. On mesure le rappel@4 et la MRR, et on
  ajoute des questions documentaires au benchmark.
- **Embeddings** : `nomic-embed-text` (768 dimensions) calculé **sur le CPU du portable**, toujours au même
  endroit, pour que l'index reste cohérent même quand la station est éteinte (partie 15.5). Chaque extrait
  stocke `embed_model` ; un changement de modèle impose une ré-ingestion complète. Ré-ingestion automatique
  quand le corpus change (somme de contrôle par document).

---

## 10. Authentification JWT, gestion des profils et révocation

### 10.1 Rôle de chaque composant

| Composant | Rôle |
|---|---|
| `policy/matrice.yaml` (section `postes`) | Liste fermée des postes, leur famille et leur produit |
| `policy/utilisateurs.yaml` | **Source de vérité** : qui occupe quel poste, jusqu'à quand. Aucun mot de passe dedans |
| `python -m sga.iam charger` | Projette le YAML dans `iam.poste` et `iam.utilisateurs`. **Révoque automatiquement** tout compte dont le poste, la famille, le produit ou `valid_until` a changé, et désactive les comptes retirés du fichier |
| FastAPI `sga.auth` | Vérifie le mot de passe, **émet** le jeton RS256, gère les sessions, publie la clé publique |
| PEP | **Vérifie** le jeton (code existant de `iam/jwt.py`), la révocation et l'état du compte à chaque requête |
| Interface AUD | Consulte les comptes, **révoque** avec motif, mène la revue des accès |

Exemple de `policy/utilisateurs.yaml` :

```yaml
version: 3
utilisateurs:
  - sub: u-prd-01
    login: k.benali
    nom: Benali
    prenom: Karim
    poste: CDP_EPARGNE          # donne famille PRD et produit epargne (matrice.yaml)
    valid_until: 2027-04-05     # CDD : refus automatique dès cette date
  - sub: u-aud-01
    login: s.haddad
    nom: Haddad
    prenom: Sarah
    poste: DPO
```

### 10.2 Le jeton

| Élément | Valeur |
|---|---|
| Algorithme | **RS256** (clé privée sur le serveur, clé publique pour vérifier) |
| En-tête | `kid` (identifiant de clé, pour la rotation) |
| Claims standard | `iss` (`sga-api`), `aud` (`sga`), `sub`, `iat`, `exp` (**15 minutes**), `jti` |
| Claims métier | `famille`, `poste`, `produit` (PRD seulement), `valid_until` |
| Clé privée | Fichier PEM hors Git (`SGA_JWT_PRIVATE_KEY_FILE`), généré par `python -m sga.settings init` |
| Clé publique | Publiée sur `/.well-known/jwks.json` |
| Rafraîchissement | Jeton opaque de 8 h, stocké haché dans `iam.session`, renouvelé à chaque usage |

**Pourquoi RS256 alors que l'API émet et vérifie elle-même ?**
- Le vérificateur existant (`iam/jwt.py`, testé) fonctionne tel quel avec le JWKS de l'API.
- Les composants qui vérifient (PEP, middleware Next.js) n'ont besoin que de la clé publique.
- **Réversibilité** : les claims et le JWKS sont ceux qu'aurait émis un fournisseur OIDC. Rebrancher
  Keycloak plus tard revient à changer `SGA_OIDC_ISSUER` et `SGA_OIDC_JWKS_URL`, sans toucher au PEP ni au PDP.

**Stockage côté navigateur** : deux cookies `HttpOnly`, `Secure`, `SameSite=Strict` (jeton d'accès et jeton
de rafraîchissement). Jamais de `localStorage` : un script injecté ne doit pas pouvoir lire le jeton.

### 10.3 Contrôles du PEP à chaque requête
1. Signature, `iss`, `aud`, `exp` et `kid` connu, sinon `401`.
2. `iam.revocation` : si `iat < revoked_before`, alors `401 jeton_revoque`.
3. `iam.utilisateurs` (cache de 30 s au plus) : `actif = false`, `valid_until` dépassé ou compte absent, alors `401`.
4. Cohérence : `famille`, `poste` et `produit` du jeton égaux à ceux de la base, sinon `401`.
   Ce cas ne doit jamais arriver, car le chargeur révoque à chaque changement : c'est un filet de sécurité.
5. Base injoignable, alors `503` (échec fermé, jamais d'accès « au bénéfice du doute »).

### 10.4 Durcissement de la connexion
Supprimer le fournisseur d'identité fait de la connexion **notre** code. Elle doit donc respecter :
- **Hachage argon2id** (`argon2-cffi`, paramètres par défaut de la bibliothèque).
- **Pas d'énumération des comptes** : même message et même temps de réponse pour un login inconnu
  (calcul d'un haché factice) et pour un mauvais mot de passe.
- **Verrouillage** : 5 échecs, puis compte verrouillé 15 minutes (`verrouille_jusqua`). Limite de débit par
  adresse IP sur `/auth/connexion`.
- **Journal d'audit** : chaque connexion, échec, verrouillage, déconnexion et révocation y est inscrit.
- **Déconnexion** : suppression de la session et inscription dans `iam.revocation`.
- **Rotation de clé** : nouvelle clé avec un nouveau `kid`, les deux clés publiées pendant 15 minutes, puis l'ancienne retirée.
- **Mots de passe** : jamais dans le YAML ni dans Git. Définis par `python -m sga.iam mot-de-passe <login>`.

### 10.5 Sélecteur de profils de démonstration
- Un écran qui liste les comptes du YAML et ouvre une session **sans mot de passe** pour le profil choisi.
- **Uniquement si `SGA_ENV=dev`**. Hors dev, la route n'est **pas enregistrée** (et pas seulement masquée).
- `sga.settings` **refuse de démarrer** si `SGA_DEMO_SELECTOR=1` avec `SGA_ENV` différent de `dev`.
- Un bandeau « MODE DÉMONSTRATION » reste affiché. Chaque ouverture de session par le sélecteur est journalisée.
- Un test vérifie que la route renvoie `404` quand `SGA_ENV=prod`.

### 10.6 Cycle de vie d'un compte, sans parcours RH

| Événement | Ce qui se passe |
|---|---|
| Arrivée | Ajout dans `utilisateurs.yaml` par revue de code (SoD S4), chargement, définition du mot de passe |
| Fin de CDD | `valid_until` dépassé : refus immédiat par le PEP (UCON), sans tâche planifiée nécessaire |
| Changement de poste | Modification du YAML, chargement, **révocation automatique** : nouvelle connexion avec les nouveaux claims |
| Départ | Retrait du YAML, chargement, compte désactivé et sessions supprimées |
| Incident | **AUD révoque** depuis son interface, avec motif. Effet immédiat |
| Revue trimestrielle | AUD confirme chaque compte ou le marque « à révoquer » (`iam.revue_acces`) |

AUD **ne crée ni ne modifie** de compte (sinon un auditeur pourrait se donner un poste DAT), et ne peut
agir **ni sur son propre compte ni sur sa propre revue** (SoD S1, contraintes `CHECK` de la partie 5.5).

### 10.7 Ce qui est abandonné, et ce que cela coûte
- midPoint, Keycloak, les workflows d'approbation, les campagnes de certification de midPoint, le parsing
  LLM de phrases RH (`hr_rules.py`, `hr_service.py`, `llm/hr_extract.py`), la réconciliation et le
  provisionnement (`midpoint.py`, `keycloak_admin.py`, `provisioning.py`, `reconcile.py`), le stockage des
  identités dans Neo4j (`graph/identity_store.py`) et les realms Keycloak (`infra/keycloak/`).
- **C'est l'objectif 3 du cahier des charges** (« Gestion dynamique du cycle de vie RH, NLP → IGA ») et la
  phase 8 déjà livrée. L'abandon doit être **validé par l'encadrante avant toute suppression de code**
  (question 1 de la partie 14). En cas de refus, on revient à la partie 10 de la version 1.
- Argument à présenter : le projet garde l'essentiel de l'objectif (attribution par poste, expiration UCON,
  révocation immédiate, revue des accès, audit nominatif) et concentre l'effort sur le cœur scientifique
  (couche sémantique, PDP, anti-inférence, NSGA-II), sur un matériel qui ne peut pas faire tourner midPoint.

---

## 11. Interfaces et fonctionnalités

> **Principe** : une **application par famille**, avec le Copilot comme **panneau contextuel** intégré à
> chaque page. Il n'est plus la seule interface.

### 11.1 Socle commun (toutes les familles)
- **Connexion** (identifiant et mot de passe), plus le **sélecteur de profils** en mode dev uniquement.
- **Accueil personnalisé** selon la famille et le poste.
- **Copilot** en panneau latéral. Il connaît la page en cours : « Explique ce pic sur Oran » depuis la carte.
- **Mes accès** : ce que je peux voir, à quel niveau et pourquoi. Généré à partir du graphe et de la matrice.
- **Pourquoi ce refus ?** : un bouton sur chaque refus, qui donne une explication tirée du RAG et de la politique.
- **Mes questions** : historique, favoris, questions enregistrées et réexécutables.
- **Signalement de groupes masqués** : « 3 groupes de moins de 15 clients masqués » dans chaque tableau ou graphique.
- **État du LLM** : un indicateur discret (« LLM distant », « LLM local », « simulateur »). Quand la station est
  injoignable, le Copilot l'annonce clairement au lieu d'attendre.

### 11.2 Par famille

| Famille | Pages et fonctionnalités |
|---|---|
| **DIR** | **Tableau de bord** : clients actifs, taux d'attrition élevé, taux d'équipement moyen, taux de digitalisation (KPI avec évolution sur 3 mois). **Carte de l'Algérie par wilaya** (ECharts). **Comparatif par segment et par catégorie**. **Flux agrégés mensuels**. Export PDF du tableau de bord |
| **MKT** | **Constructeur de segments** : filtres visuels, nombre de clients en direct, contrôle k. **Ciblage de campagne** : par exemple non-détenteurs d'épargne avec un score d'appétence > 0,7, avec aperçu agrégé puis **export journalisé** (finalité, plafond, nom de campagne) et **validation par un second membre MKT** (SoD S2). **Suivi des campagnes et exports** (`mkt.campagne`). **Vue rétention** : clients à risque par segment et par wilaya |
| **AUD** | **Journal d'audit** filtrable (utilisateur, type, verdict) avec **vérification de la chaîne** en un clic. **Tableau des refus par motif** (RBAC, ABAC, MLS, k, inférence, SoD). **Alertes d'inférence**. **Exports de ciblage** à contrôler. **Front de Pareto de l'optimiseur** avec choix et proposition de matrice. **Comptes** : liste, poste, famille, statut, dernière connexion, échéances de CDD sous 30 jours, **révocation avec motif**. **Revue des accès** trimestrielle |
| **PRD** | **Fiche de mon produit** : taux de détention par segment et par wilaya, **potentiel** (nombre de non-détenteurs à score élevé), **matrice de ventes croisées** (détention croisée en carte de chaleur), répartition du score de mon produit |
| **DAT** | **Explorateur pseudonymisé** : tableau filtrable avec quasi-identifiants généralisés. **Profilage** des distributions. **Requêtes sémantiques enregistrées**. Aucun bouton d'export (règle MLS) |

### 11.3 Qualité du rendu
- **Pile technique** : Next.js 14, TypeScript, Tailwind, shadcn/ui, ECharts, TanStack Query.
  Authentification par cookies `HttpOnly` posés par l'API (partie 10.2). Le middleware Next.js vérifie le
  jeton avec la clé publique du JWKS pour protéger les routes.
- **Système de design** : une couleur par famille, des **badges de sensibilité** sur les colonnes (Faible,
  Moyenne, Restreinte, Sensible) et des états vides soignés.
- **Format algérien** : montants en DZD avec séparateurs (`1 234 567,00 DA`), dates en `jj/mm/aaaa`.
- **Graphiques** générés par le serveur (déjà déterministes) : le frontend ne fait que les afficher.
- **Accessibilité** : contrastes, navigation au clavier, textes alternatifs sur les graphiques.
- **Ordre de réalisation** : socle, puis **DIR, MKT, AUD, PRD, DAT**.
  Trois familles bien faites valent mieux que cinq à moitié.

---

## 12. Registre des défauts et incohérences

Légende : 🔴 critique, 🟠 important, 🟡 mineur. La colonne « Étape » renvoie au plan de la partie 13.
Les identifiants sont conservés depuis la version 1 ; ceux devenus sans objet sont signalés.

### 12.1 Sécurité

| ID | Gravité | Défaut | Où | Correction | Étape |
|---|---|---|---|---|---|
| D1 | 🔴 | MIN et MAX autorisés sur les colonnes « agrégat seul » : ils révèlent la valeur d'un client (fuite confirmée) | `tools/sql_guard.py:34` | Interdire `exp.Min` et `exp.Max` sur toute colonne `AGREGE`. Tests d'attaque dédiés | 0 |
| D2 | 🔴 | k-anonymat compté sur les **lignes** au lieu des clients distincts ou des classes de quasi-identifiants. Détail âge, wilaya et agence en clair pour l'Analyste | `pdp/engine.py:50`, matrice | `COUNT(DISTINCT id_client)` et classes d'équivalence. Généralisation des quasi-identifiants (partie 4) | 0 puis 2 |
| D3 | 🟠 | Secrets par défaut (`change-me`, `dev-salt`, `Change-me-1`) et DSN en dur | `pep/wiring.py:32-74`, `docker-compose.yml` | Classe `Settings` (pydantic-settings) qui **refuse de démarrer** avec une valeur par défaut. `.env` hors Git | 0 |
| D4 | 🟠 | Pseudonyme en `SHA256(radical‖sel)` tronqué : sel connu, donc dictionnaire de 10⁸ radicaux trivial | `sql_guard.py:221-225` | `HMAC-SHA256(clé secrète, radical)` avec la clé dans `.env`, et rotation documentée | 0 |
| D5 | 🟠 | Course entre `check` et `release` de l'anti-inférence | `pipeline.py:242/293` | Historique dans PostgreSQL, une seule transaction avec `pg_advisory_xact_lock(hashtext(sub))` | 2 |
| D6 | 🟠 | Ports Docker sur `0.0.0.0`, conteneur API en root, `CMD --dry-run` | `docker-compose.yml`, `Dockerfile` | `127.0.0.1:port:port`, `USER app`, vraie commande `uvicorn` | 0 |
| D7 | 🟠 | *(Adapté.)* Version 1 : clients de test avec *direct grant* dans le realm Keycloak livré. Keycloak étant supprimé, le risque devient **un accès de démonstration actif hors développement** | `sga.auth` | Sélecteur de profils limité à `SGA_ENV=dev`, route non enregistrée sinon, démarrage refusé en cas d'incohérence, test dédié (partie 10.5) | 2 |
| D8 | 🟠 | Pas de limite de débit sur `/ask` (saturation du GPU) | `main.py` | Limite par `sub` (par exemple 10 requêtes par minute) et file d'attente LLM bornée | 2 |
| D9 | 🟡 | Purge des groupes sans index sur la date | `graph/inference_store.py` | Index `(sub, publie_le)` dans PostgreSQL (partie 5.5) | 2 |
| D10 | 🟠 | *(Nouveau.)* La connexion devient du code maison : énumération des comptes, force brute, vol de jeton | `sga.auth` | argon2id, réponse uniforme, verrouillage, limite par IP, cookies `HttpOnly`, rotation de clé (partie 10.4) | 2 |
| D11 | 🟠 | *(Nouveau.)* Ollama n'a aucune authentification : exposé sur le réseau, n'importe qui peut l'utiliser | Station du binôme | Ollama sur `127.0.0.1`, publié **seulement** sur Tailscale, machine partagée et ACL limitée au port 11434 (partie 15.3) | 0 |

### 12.2 Architecture et cohérence

| ID | Gravité | Incohérence | Correction | Étape |
|---|---|---|---|---|
| I1 | 🔴 | RBAC, ABAC et MLS dépendent tous du rôle | Partie 4 : RBAC par famille, ABAC par poste, finalité et contexte, MLS par habilitation de famille. Claims `mls` et `direction` retirés | 2 |
| I2 | 🔴 | La classification du code contredit la classification métier | `policy/catalogue.yaml` aligné sur la partie 3.3, tout le reste généré | 1 |
| I3 | 🟠 | Le nombre 39 est écrit en dur à six endroits | Catalogue unique, vue matérialisée générée, graphe généré, optimiseur sans vecteur fixe | 1 |
| I4 | 🟠 | Neo4j est une copie inutilisée (`graph/catalog.py` n'est lu nulle part), avec la révocation et les bitsets | Neo4j devient la couche sémantique (partie 6). Révocation, identités et historique dans PostgreSQL | 2 et 3 |
| I5 | 🟠 | NSGA-II sur un espace minuscule, front ignoré, substituts incohérents | Partie 8 : optimisation hors ligne de la matrice. Substituts supprimés | 4 |
| I6 | — | *(Sans objet.)* Comptes créés hors midPoint, RH en compte de service | midPoint et le parsing RH sont abandonnés (partie 10.7) | — |
| I7 | 🟡 | RAG calé sur les 5 profils, textes périmés, pas de seuil | Partie 9 | 5 |
| I8 | 🟡 | Z3 appelé à chaque requête alors qu'un moteur équivalent existe | Z3 en CI pour les preuves, moteur Python à l'exécution **[À VALIDER]** | 2 |
| I9 | 🟡 | Le LLM écrit du SQL libre, ce qui ouvre une grande surface et une relance coûteuse | Couche sémantique : le LLM produit un JSON et le compilateur écrit le SQL | 3 |
| I10 | 🟡 | `libelle_profil_sga` se confond avec les profils utilisateurs | Renommé `categorie_client` | 1 |
| I11 | — | *(Révisée.)* La v1 voulait recalculer `top_client_actif` et `top_csm` à partir des mouvements | Le dictionnaire les fournit sans règle de calcul (Q5) : ils restent des données sources. Inventer une règle serait une erreur | — |
| I12 | — | *(Sans objet.)* Alias RH : « marketing » donne Analyste | `hr_rules.py` est supprimé. Les postes sont une liste fermée dans `matrice.yaml` | — |
| I13 | 🟠 | *(Nouveau.)* Avec un seul poste par compte, la règle SoD de cumul devient toujours vraie | SoD structurelle et SoD dynamique sur les actions (partie 3.6) | 2 |

### 12.3 Performance, qualité et documentation

| ID | Gravité | Défaut | Correction | Étape |
|---|---|---|---|---|
| P1 | 🟠 | Vue `v_clients_39_vars` recalculée à chaque requête (GROUP BY sur 600 000 lignes) | Vue matérialisée `copilot.client_360` | 1 |
| P2 | 🟡 | Pas de pool de connexions | `psycopg_pool` | 2 |
| P3 | 🟡 | Modèle `qwen2.5-coder:1.5b` : p50 de 13 s, routage faible | Benchmark sur la station via Tailscale (partie 15.7) | 7 |
| P4 | 🟡 | *(Nouveau.)* Le client LLM ne distingue pas délai de connexion et délai de génération : station éteinte, attente de 180 s | Délai de connexion de 5 s, délai de génération séparé, `503 llm_indisponible` (partie 15.4) | 3 |
| Q1 | 🟡 | `pipeline.ask` fait environ 180 lignes | Découpage en étapes nommées (partie 7.3) | 3 |
| Q2 | 🟡 | README périmé (phases 0 à 6, lien vers le repo privé, `pnpm e2e`) | Réécrit à l'étape 0, puis mis à jour à chaque étape | 0 |
| Q3 | 🟡 | `.gitkeep` inutiles | Supprimés | 0 |
| Q4 | 🟡 | CI : pas de `pip-audit`, actions non épinglées par SHA, image Docker non construite | Ajoutés | 0 |
| Q5 | 🟡 | ADR 0010 : « Reste à consigner » (décisions de la phase 6) | Rédigé | 0 |
| Q6 | 🟡 | *(Nouveau.)* `CLAUDE.md` et le README citent Keycloak et midPoint comme « stack imposé » | Mis à jour après la validation de l'encadrante | 0 |

---

## 13. Plan de réalisation

| Étape | Contenu | Terminé quand… | Durée indicative |
|---|---|---|---|
| **0. Cadrage et correctifs rapides** | Validation de l'abandon de l'objectif 3 et des ADR 0012 à 0021 (partie 16). **Commit de l'état actuel** avant toute suppression. Correction de D1, D3, D4, D6, D11, Q2 à Q6. Après validation seulement : suppression du code midPoint, Keycloak et RH (partie 10.7) | ADR signés. Tests d'attaque MIN/MAX au vert. L'API refuse de démarrer sans `.env`. Ollama de la station joignable via Tailscale et seulement par là | 1 semaine |
| **1. Données** | `catalogue.yaml`. Schémas `ref` et `core`. Générateur synthétique adapté (graine 42). Vue matérialisée. Tests de schéma | Le chargement et le rafraîchissement passent. Le nombre de lignes et les distributions correspondent à l'ancien jeu | 1 à 2 semaines |
| **2. Politique et authentification** | `matrice.yaml` (familles, postes, habilitations, finalités). `utilisateurs.yaml` et son chargeur. PDP par famille, poste et finalité, SoD S1 et S2. k sur les clients distincts. Schéma `iam` (postes, utilisateurs, sessions, révocation, revue). Émission JWT RS256, JWKS, connexion durcie, sélecteur de profils dev. `securite.groupe_publie` avec transaction unique. Limite de débit. Invariants Z3 en CI | Tests de matrice exhaustifs (famille × groupe × mode). Invariants prouvés. Test de concurrence de l'anti-inférence. Tests d'authentification : jeton falsifié, expiré, révoqué, compte désactivé, CDD échu, changement de poste, verrouillage, sélecteur absent hors dev | 2 semaines |
| **3. Couche sémantique** | `modele.yaml`. Graphe généré. Interface `LlmClient` (`mock`, `local`, `remote`). LLM vers JSON. Compilateur avec jointures. `sql_guard` étendu. Découpage du pipeline | 50 questions du benchmark réécrites en sémantique, pipeline complet au vert en mode `mock`, 0 fuite sur les attaques, jointures testées | 2 semaines |
| **4. Optimiseur** | Problème de matrice, corpus de questions par famille, front, hypervolume, vérification Z3 | Front comparé à la recherche aléatoire et gloutonne. Une matrice choisie qui produit un `matrice.yaml` valide | 1 semaine |
| **5. RAG** | Nouveau corpus, étiquetage par famille, recherche hybride, seuil, embeddings sur CPU, jeu d'évaluation | Rappel@4 et MRR mesurés. Phrases-témoins jamais visibles hors portée | 3 à 4 jours |
| **6. Frontend** | Socle (connexion, sélecteur dev), puis DIR, MKT, AUD, PRD, DAT (partie 11) | Démonstration de bout en bout par famille | 2 à 3 semaines |
| **7. Mesures et rapport** | Benchmark des modèles sur la station via Tailscale, mesures de latence (réseau et génération séparés), de précision, de fuites et de délai de révocation | Tableaux du rapport remplis | 1 semaine |

**Dépendances entre étapes.**

| Étape | Dépend de | Pourquoi |
|---|---|---|
| 0. Cadrage | — | Point de départ |
| 1. Données | 0 | Le schéma applique les décisions des ADR |
| 2. Politique et authentification | 1 | La matrice s'appuie sur le catalogue, les postes sur `ref.produit`, et l'authentification sur le schéma `iam` |
| 3. Sémantique | 1 et 2 | Le compilateur interroge le schéma et le PDP décide avant compilation |
| 4. Optimiseur | 2 (+ `modele.yaml`) | Il produit une `matrice.yaml` ; pas besoin du compilateur (partie 8.2) |
| 5. RAG | 2 ; 3 pour l'injection dans le prompt | Corpus et RLS d'abord, branchement sur le LLM n° 1 à la fin |
| 6. Frontend | 2 pour le socle ; 3 et 4 pour leurs pages | Le socle se fait sur des maquettes d'API, chaque page suit son API |
| 7. Mesures | 3 et 5 (et le reste pour les mesures complètes) | On mesure le pipeline final |

```
0 → 1 → 2 ─┬→ 3 ──────────→ 7
           ├→ 4
           ├→ 5 (fin branchée sur 3)
           └→ 6 (pages branchées sur 3 et 4)
```

**Répartition dans le binôme.**
- Les étapes 0 et 1 se font **ensemble** : ce sont les fondations communes.
- L'étape 2 se fait **à deux en parallèle** : la personne A prend la matrice, le PDP et l'anti-inférence ;
  la personne B prend le schéma `iam`, le chargeur YAML, l'émission JWT, la connexion et le sélecteur de profils.
- Ensuite, **la personne A** prend les étapes 3, 5 et 7 (sémantique, LLM, RAG, mesures).
- **La personne B** prend les étapes 4 et 6 (optimiseur, frontend), y compris les pages AUD de gestion des comptes,
  qui s'appuient sur ce qu'elle a construit à l'étape 2.
- Les étapes 4 et 6 ne dépendent pas de l'étape 3 : elles avancent en parallèle. Grâce au mode `mock`,
  le frontend peut afficher des réponses du Copilot avant que la station soit utilisée.
- La personne qui possède la station veille à sa disponibilité pendant les séances de test et de mesure.

**Si le temps manque.**
- **Indispensable** : les étapes 0 à 3, plus le frontend socle, DIR, MKT et AUD.
- **Version réduite** :
  - optimiseur : garder l'actuel en l'assumant dans le rapport (« petit espace, vérifié par un oracle ») ;
  - RAG : seulement réécrire le corpus ;
  - Z3 : le laisser à l'exécution ;
  - revue des accès et double validation des exports : les décrire sans les implémenter.
- **À ne jamais sacrifier** : l'étape 0. Coder la refonte sans validation, c'est risquer de la refaire.

---

## 14. Questions à faire valider par l'encadrante

1. Accepte-t-elle l'**abandon de midPoint, de Keycloak et du parsing RH en langage naturel**, c'est-à-dire
   de l'**objectif 3 du cahier** et de la phase 8 déjà livrée, au profit d'une authentification JWT interne
   avec révocation immédiate (partie 10) ? **C'est la question à poser en premier** : sans accord écrit, on
   ne supprime aucun code.
2. Le regroupement en **5 familles** (Digital dans Produits, Fidélisation dans Marketing, Pilotage dans
   Direction, Réseau et Administration retirés) convient-il ?
3. ~~La wilaya du client est-elle toujours celle de son agence ?~~ **Tranché** : le plus souvent, mais pas
   toujours. Elle est stockée à part (`core.client.code_wilaya`).
4. ~~« Engagement » est-il un indicateur oui/non ou un montant ?~~ **Tranché** : binaire (dictionnaire des données).
5. ~~Règles de calcul de « client actif » et de « CSM » ?~~ **Tranché** : aucune règle connue, seule la définition
   du dictionnaire ; les deux indicateurs sont stockés tels que fournis.
6. Le **chef de produit** a-t-il droit à une liste nominative des clients à fort score ?
7. L'**export de ciblage** MKT contient-il le **radical en clair** ou un pseudonyme résolu par l'outil de campagne ?
   Quel plafond de lignes ? La **double validation** (SoD S2) est-elle souhaitée ?
8. Accepte-t-elle que **NSGA-II optimise la matrice hors ligne** au lieu de la sélection de colonnes en
   moins de 2 s, ce qui est un écart au cahier ?
9. **Z3** doit-il rester dans le chemin de chaque requête, ou les preuves en CI suffisent-elles ?
10. La Direction a-t-elle besoin d'une notion de **région commerciale** comme axe d'analyse ? Si oui, on ajoute
    une table `ref.region`.
11. Accepte-t-elle une **démonstration avec le LLM sur une machine distante** (station du binôme via Tailscale),
    avec un repli sur le portable ou sur une vidéo si la station est injoignable ?
12. Un **ciblage marketing** peut-il filtrer sur une colonne « agrégat seul » (non-détenteurs d'épargne, par
    exemple) ? La matrice actuelle l'interdit ; l'autoriser expose la détention individuelle dans l'export
    (`export: true` sur `PRODUITS` pour MKT). Voir l'ADR 0013.

---

## 15. Démarrage pratique et stratégie bi-machines

### 15.1 Répartition des machines

| Portable de développement (tout le projet) | Station du binôme (le LLM seul) |
|---|---|
| ASUS VivoBook X509JB : Intel Core i7-1065G7 (4 cœurs, 8 threads, AVX-512), 12 Go de RAM, NVIDIA MX110 2 Go | AMD Ryzen 5 7500F (6 cœurs, 12 threads), 32 Go de RAM, NVIDIA RTX 5070 12 Go |
| Docker (WSL2) : PostgreSQL, Neo4j, API FastAPI | Ollama natif Windows, le modèle de production (7B à 14B) |
| Frontend Next.js, IDE, tests, CI locale, optimiseur | — |
| Ollama natif Windows sur **CPU** : embeddings (toujours) et petit modèle de repli | — |

Le portable fonctionne **seul** : la station n'est utile que pour la qualité et la vitesse du LLM.
Rien d'autre que le dialogue avec le LLM ne passe par Tailscale.

### 15.2 Configuration du portable
- **La MX110 n'est pas utilisée** : architecture ancienne (Maxwell), 2 Go de mémoire lente et pilote trop
  ancien pour Ollama. Tout calcul LLM local se fait sur le CPU, que l'AVX-512 accélère.
- **`%UserProfile%\.wslconfig`** :
  ```ini
  [wsl2]
  memory=5GB
  processors=4
  swap=2GB
  ```
  Il reste environ 6 à 7 Go à Windows pour Ollama sur CPU, l'IDE et le navigateur.
- **Budget mémoire Docker** (sans Keycloak ni midPoint, environ 2,3 Go) :

  | Conteneur | Réglage | Mémoire |
  |---|---|---|
  | PostgreSQL 16 + pgvector | `shared_buffers=256MB`, `work_mem=16MB` | environ 0,5 Go |
  | Neo4j 5 | `NEO4J_server_memory_heap_max__size=1G`, `NEO4J_server_memory_pagecache_size=256M` | environ 1,5 Go |
  | API FastAPI | 1 worker uvicorn | environ 0,3 Go |

  Sans ces réglages, Neo4j s'alloue par défaut une grande partie de la mémoire disponible.
- **Ollama natif Windows** sur le portable, `OLLAMA_HOST=127.0.0.1`, avec `nomic-embed-text` et
  `qwen2.5-coder:1.5b` (environ 1 Go en Q4, quelques mots par seconde à une quinzaine selon la charge).

### 15.3 Configuration de la station (à faire une fois par le binôme)
1. Mettre à jour le **pilote NVIDIA** et installer la **dernière version d'Ollama** (la RTX 5070, génération
   Blackwell, exige des versions récentes). Vérifier avec `ollama ps` que le modèle tourne à `100% GPU`.
2. Télécharger les modèles candidats (partie 15.7).
3. Laisser Ollama sur `127.0.0.1` (réglage par défaut) et le publier **uniquement sur le tailnet** avec
   `tailscale serve` en TCP sur le port 11434 (syntaxe exacte : `tailscale serve --help`).
   **Ne jamais utiliser `OLLAMA_HOST=0.0.0.0`**, qui exposerait Ollama, sans authentification, à tout le réseau local.
4. **Partager la machine** avec le compte Tailscale du portable (*Share*), au lieu de réunir les deux PC
   dans un même tailnet. Ajouter une **ACL** qui n'autorise que le port 11434.
5. `OLLAMA_MAX_LOADED_MODELS=1` : les embeddings tournent sur le portable, un seul modèle suffit sur la station.
6. Si Docker est un jour lancé sur la station (pour une démonstration complète),
   `%UserProfile%\.wslconfig` : `memory=16GB`, `processors=6`.

Vérification depuis le portable :
```powershell
tailscale ping <nom-de-la-station>
curl.exe http://<nom-de-la-station>:11434/api/tags
```
Si `tailscale ping` indique `via DERP`, la connexion passe par un relais (fréquent sur un réseau d'école).
Cela fonctionne quand même : seul du texte transite.

**Confidentialité** : les données sont 100 % synthétiques et le trafic est chiffré de bout en bout par
WireGuard. Seul le plan de contrôle de Tailscale est un service cloud ; Headscale en est l'alternative auto-hébergée.

### 15.4 Interface `LlmClient` et ses trois modes

L'interface existe déjà (`llm/client.py`, `Protocol LlmClient` avec `chat(system, user, schema)`).
On ajoute un simulateur et une fabrique pilotée par `.env` :

| `LLM_MODE` | Implémentation | Usage |
|---|---|---|
| `mock` | `MockLlmClient` : renvoie la requête sémantique attendue, lue dans `tests/fixtures/llm/*.json` à partir de la question normalisée. Question inconnue : `LlmError` | Développement sans GPU, tests, CI. Valide **tout** le pipeline après le LLM |
| `local` | `OllamaClient`, `OLLAMA_BASE_URL=http://127.0.0.1:11434`, modèle 1.5B sur CPU | Vérifier le format JSON réel, repli quand la station est éteinte |
| `remote` | `OllamaClient`, `OLLAMA_BASE_URL=http://<station>:11434`, modèle 7B à 14B sur GPU | Benchmark, démonstration, mesures |

```python
def build_llm_client(settings: Settings) -> LlmClient:
    if settings.llm_mode == "mock":
        return MockLlmClient(settings.llm_fixtures_dir)
    return OllamaClient(OllamaSettings(base_url=settings.ollama_base_url,
                                       model=settings.ollama_model,
                                       connect_timeout=5.0,
                                       read_timeout=settings.ollama_timeout))
```

Règles :
- `local` et `remote` sont **la même classe** : seule l'URL change. Passer de l'un à l'autre ne demande
  qu'une modification de `OLLAMA_BASE_URL` et `OLLAMA_MODEL`.
- La variable du client s'appelle **`OLLAMA_BASE_URL`** (et non plus `OLLAMA_HOST`, qui est aussi la variable
  d'écoute du serveur Ollama et créait une confusion).
- **Délais séparés** : 5 s pour la connexion, puis le délai de génération. Station injoignable, alors
  `503 llm_indisponible` en quelques secondes (échec fermé, défaut P4).
- **Garde-fou** : `sga.settings` refuse de démarrer avec `LLM_MODE=mock` si `SGA_ENV` n'est ni `dev` ni `test`.
- Le mode utilisé est écrit dans chaque entrée du journal d'audit et dans chaque rapport de mesure.
- Le test d'architecture vérifie toujours qu'aucun module `sga.llm` n'est importé par `sga.pdp`.

### 15.5 Embeddings du RAG : même principe
- `EMBED_MODE` ∈ {`mock`, `ollama`} et `EMBED_BASE_URL`.
- **Recommandation : `ollama` sur le portable (CPU), en permanence.** `nomic-embed-text` (137 millions de
  paramètres) est rapide sur CPU. Calculer les embeddings toujours au même endroit garde l'index cohérent
  et le RAG utilisable station éteinte.
- `mock` (vecteurs déterministes dérivés d'un hachage, en 768 dimensions) est réservé à la CI : il valide la
  RLS et le stockage, **pas** la pertinence. Aucune mesure de rappel ou de MRR n'est faite en `mock`.
- Chaque extrait stocke `embed_model`. Une requête refuse de comparer des vecteurs de modèles différents,
  et un changement de modèle impose une ré-ingestion complète.

### 15.6 Fichier `.env` (modèle, aucune valeur réelle commitée)
```
SGA_ENV=dev
SGA_DEMO_SELECTOR=1                      # refusé si SGA_ENV n'est pas dev
POSTGRES_PASSWORD=<généré>
SGA_APP_READER_PASSWORD=<généré>
SGA_INFERENCE_PASSWORD=<généré>
SGA_AUTH_DB_PASSWORD=<généré>
NEO4J_PASSWORD=<généré>
SGA_PSEUDO_HMAC_KEY=<32 octets aléatoires en base64>
SGA_JWT_PRIVATE_KEY_FILE=../secrets/jwt-rs256.pem
SGA_JWT_KID=<généré>
LLM_MODE=mock                            # mock | local | remote
OLLAMA_BASE_URL=http://127.0.0.1:11434   # remote : http://<station>:11434
OLLAMA_MODEL=qwen2.5-coder:1.5b          # remote : choisi par le benchmark
OLLAMA_TIMEOUT=180
EMBED_MODE=ollama                        # mock réservé à la CI
EMBED_BASE_URL=http://127.0.0.1:11434
EMBED_MODEL=nomic-embed-text
```
`python -m sga.settings init` génère les secrets et la paire de clés RS256 (`secrets/` est dans `.gitignore`).
Pour un secret isolé : `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

### 15.7 Choix du modèle (sur la station)

| Candidat | Taille | Tient dans 12 Go de VRAM ? |
|---|---|---|
| Qwen2.5-Coder 7B, Q8 | environ 8 Go | Oui |
| Qwen2.5-Coder 14B ou Qwen3 14B, Q4_K_M | environ 9 Go plus le contexte | Oui, avec `num_ctx=4096` |
| gpt-oss-20b | environ 13 Go | Non, déborde en partie sur le CPU |
| Qwen3-30B-A3B, Q4 | environ 18 Go | Non. Modèle MoE utilisable grâce aux 32 Go de RAM, mais plus lent |

- **Protocole** : le même benchmark `tests/eval/` réécrit en requêtes sémantiques (étape 3), 3 passes chacun,
  lancé **depuis le portable** en mode `remote`.
- **Mesures** : précision (stricte et souple), fuites (doivent rester à 0), latence p50 et p95, VRAM, **part
  en GPU** (`ollama ps`), et **temps réseau mesuré à part** (requête vide vers `/api/tags`).
- **Conditions** : station sans autre programme lourd (un jeu occupe la VRAM et fait basculer le modèle sur
  le CPU), versions du pilote et d'Ollama notées dans le rapport.
- **Choix** : le plus précis avec une p95 inférieure à 8 s. Le JSON contraint (sortie structurée d'Ollama)
  est obligatoire pour tous.

### 15.8 Démonstration devant le jury
- **Plan A** : mode `remote`, station allumée, sans autre programme, modèle préchargé avant la séance.
- **Plan B** : mode `local` sur le portable (plus lent, mais fonctionnel). Le Copilot affiche « LLM local ».
- **Plan C** : vidéo de démonstration enregistrée à l'avance.
- Le tableau de bord DIR, les pages AUD et l'explorateur DAT ne dépendent pas du LLM : ils fonctionnent dans tous les cas.

### 15.9 Arborescence cible des nouveaux fichiers
```
policy/
  catalogue.yaml        # colonnes, groupes, rangs (source de vérité, partie 3.3)
  matrice.yaml          # familles, postes, habilitations, famille × groupe → mode, finalités (partie 3.5)
  utilisateurs.yaml     # qui occupe quel poste, jusqu'à quand (partie 10.1), sans mot de passe
semantic/
  modele.yaml           # tables, jointures, indicateurs, dimensions, synonymes (partie 6)
rag/corpus/*.md         # documents étiquetés (familles, rang)
backend/src/sga/
  auth/                 # connexion, émission JWT RS256, JWKS, sessions, sélecteur dev
  iam/                  # chargeur du YAML, révocation, revue des accès (jwt.py conservé)
  semantic/             # validation JSON, compilateur SQL, accès au graphe
  pdp/                  # moteur famille, poste, finalité, SoD ; preuves Z3
  llm/                  # LlmClient : MockLlmClient, OllamaClient, fabrique
  optimizer/            # problème de matrice (hors ligne)
backend/tests/fixtures/llm/   # requêtes sémantiques attendues pour le mode mock
infra/postgres/init/    # schémas ref, core, copilot, iam, securite, mkt, audit
frontend/               # Next.js (partie 11)
docs/adr/0012…0021      # partie 16
secrets/                # clé privée JWT (hors Git)
```

---

## 16. ADR à rédiger

| ADR | Titre | Remplace ou complète |
|---|---|---|
| 0012 | Familles (5), postes et matrice d'accès | Remplace les 5 profils (ADR 0005 et 0006) |
| 0013 | Modèle de sécurité : rôle distinct de RBAC, ABAC, MLS, UCON, SoD (structurelle et dynamique) et du k-anonymat | Complète l'ADR 0006 |
| 0014 | Schéma normalisé, isolement de l'identifiant, vue matérialisée | Remplace l'ADR 0003 |
| 0015 | Couche sémantique Neo4j, compilateur SQL, le LLM n'écrit plus de SQL | Remplace une partie de l'ADR 0009, complète l'ADR 0007 |
| 0016 | Révocation et historique anti-inférence dans PostgreSQL (transaction unique) | Modifie les ADR 0010 et 0011 |
| 0017 | NSGA-II : optimisation de la matrice d'accès hors ligne | Remplace l'ADR 0008 |
| 0018 | RAG recâblé (corpus, étiquetage par famille, recherche hybride, seuil, embeddings sur CPU) | Remplace la décision 3 de l'ADR 0010 |
| 0019 | **Authentification JWT interne, gestion des postes et familles dans PostgreSQL et révocation immédiate** | Remplace les ADR 0005 et 0011, et **l'objectif 3 du cahier** (sous réserve de la question 1). Contenu : abandon de midPoint et Keycloak et pourquoi (12 Go de RAM), `utilisateurs.yaml` comme source unique, émission RS256 avec JWKS et claims compatibles OIDC (réversibilité), contrôles du PEP, durcissement de la connexion, sélecteur dev, révocation par AUD, SoD S1 à S4, ce qui est perdu par rapport au cahier |
| 0020 | Frontend par famille et Copilot contextuel | Nouveau (phase 9) |
| 0021 | Développement sur portable, LLM distant via Tailscale, interface `LlmClient` (mock, local, remote) | Nouveau. Complète l'ADR 0009 |

---

*Rapport établi à partir de la relecture du dépôt `pfe-copie` au 2026-12-01 et de la version 1 du
2026-12-11. Version 2 du 2026-12-18. Les numéros de lignes cités correspondent à la version du dépôt relue.*
