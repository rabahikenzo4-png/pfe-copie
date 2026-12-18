# Rapport d'expertise : refonte du Copilot Business Sécurisé (SGA)

> **Remplacé par `docs/RAPPORT_EXPERT_REFONTE_2.md` (2026-12-18).** Conservé pour la traçabilité des ADR
> 0012 à 0020. La version 2 supprime midPoint, Keycloak et la famille ADM, et ajoute la stratégie portable et station.

> **Objet.** Ce document réunit ce qu'il faut savoir pour lancer la refonte sans incohérence :
> les défauts à corriger, les incohérences et les décisions qui les règlent, les familles et les postes,
> le découpage de la base, le graphe de connaissances, l'optimiseur, le RAG, l'IAM et les interfaces.
>
> **Base de l'analyse.** Le dépôt `pfe-copie` (phases 0 à 8 terminées, phase 9 frontend pas commencée)
> relu le 2026-12-01, ainsi que le cahier des charges et les ADR 0001 à 0011.
>
> **Comment le lire.** Les parties 2 à 11 sont les **décisions cibles**. La partie 12 liste chaque défaut
> avec sa correction. La partie 13 donne l'ordre de réalisation. Les décisions qui attendent l'avis de
> l'encadrante sont marquées **[À VALIDER]** et regroupées dans la partie 14.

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
10. [IAM : midPoint, Keycloak et parcours RH](#10-iam--midpoint-keycloak-et-parcours-rh)
11. [Interfaces et fonctionnalités (pas que le Copilot)](#11-interfaces-et-fonctionnalités)
12. [Registre des défauts et incohérences, avec leur correction](#12-registre-des-défauts-et-incohérences)
13. [Plan de réalisation](#13-plan-de-réalisation)
14. [Questions à faire valider par l'encadrante](#14-questions-à-faire-valider-par-lencadrante)
15. [Démarrage pratique (station du binôme)](#15-démarrage-pratique)
16. [ADR à rédiger](#16-adr-à-rédiger)

---

## 1. Diagnostic en une page

**Ce qui est solide et doit être gardé.**
- La chaîne PEP → PDP, avec le principe « le LLM ne décide jamais » imposé par import-linter et un test AST.
- Le journal d'audit chaîné par hachage, en ajout seul.
- `sql_guard` fondé sur l'arbre syntaxique (sqlglot) et non sur des expressions régulières.
- Le détecteur d'attaques par différence (bitsets).
- La RLS sur le RAG, avec un contrôle à trois niveaux.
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
| I6 | Les comptes de démonstration sont créés par l'import du realm Keycloak, **hors midPoint**. La RH est un **compte de service** et non une personne | midPoint n'est pas la source de vérité, l'audit RH n'est pas nominatif |
| I7 | Le RAG est un glossaire calé sur les 5 profils, avec des textes périmés (« vue des 39 variables », « k = 15 pour tous ») | Faible valeur, contredit la refonte |

**La refonte en une phrase.** Familles et postes au lieu des profils, un **catalogue unique** comme source
de vérité, une base normalisée, **Neo4j comme couche sémantique** qui compile le SQL (le LLM n'écrit plus de
SQL), NSGA-II déplacé sur **l'optimisation de la matrice d'accès**, une RH humaine dans midPoint, et une
application par famille dont le Copilot n'est qu'un des modules.

---

## 2. Périmètre et principes directeurs

### 2.1 Périmètre
- **Utilisateurs.** Le **siège social de SGA**, département **Retail et Marketing**, plus les fonctions
  de contrôle (Conformité et Audit) et d'administration (RH et IAM). **Pas les agences** : il n'y a donc
  pas de famille « Réseau » ni de filtrage des lignes par agence ou par région.
- **Données.** 100 % synthétiques (graine fixe), rien ne sort de l'infrastructure locale, aucune API cloud.
- **L'agence et la wilaya** restent des **axes d'analyse** (« attrition par wilaya ») et non des portées d'accès.

### 2.2 Principes non négociables
1. **Le LLM ne décide jamais.** Il traduit (texte vers JSON) et il résume. Les droits, le SQL, les
   seuils et les exports sont décidés par du code déterministe et testé.
2. **Une seule source de vérité par information.**

   | Information | Source de vérité | Projections |
   |---|---|---|
   | Catalogue des données (colonnes, sensibilité, groupes) | `policy/catalogue.yaml` (versionné) | Tables `ref.*`, graphe Neo4j, prompts |
   | Matrice d'accès famille × groupe | `policy/matrice.yaml` (versionnée, validée par le DPO) | PDP, graphe (`PEUT_VOIR`), page « Mes accès » |
   | Identités, postes, contrats | **midPoint** | Keycloak (claims), `iam.*` (lecture) |
   | Modèle sémantique (tables, jointures, indicateurs, synonymes) | `semantic/modele.yaml` | Graphe Neo4j |
   | Données client | PostgreSQL `core.*` | Vue matérialisée `copilot.*` |
   | Journal d'audit | PostgreSQL `audit.*` | Interface Audit |
3. **Échec fermé** (*fail-closed*) partout : un composant indisponible entraîne un refus, jamais une ouverture.
4. **Défense en profondeur** : le PDP, puis le compilateur sémantique, puis `sql_guard`, puis l'anti-inférence,
   puis le contrôle de sortie.

---

## 3. Familles, postes et matrice d'accès

### 3.1 Principe
- **La famille** porte le **modèle de droits** (RBAC) : quelles colonnes et à quel niveau de détail.
- **Le poste** est rattaché à **une** famille et porte des **attributs** (ABAC). Aujourd'hui, un seul
  attribut de portée est utile : `produit`.
- **La demande** porte une **finalité** (ABAC contextuel), obligatoire pour tout accès nominatif.
- Personne ne reçoit de droits directement : une personne occupe un poste, qui donne une famille.

### 3.2 Les 6 familles

| Famille | Postes | Attribut de poste | Habilitation MLS | Niveau de détail |
|---|---|---|---|---|
| **DIR – Direction et Pilotage** | Directeur Retail, Directeur Marketing, Contrôleur de gestion commerciale, Responsable animation commerciale | — | 4 | Agrégé uniquement (k ≥ 15) |
| **MKT – Marketing et Fidélisation** | Responsable CRM, Chargé de campagnes, Responsable segmentation, Responsable rétention | — | 3 | Agrégé, plus un **export de ciblage** nominatif avec la finalité `campagne` |
| **PRD – Produits et Digital** | Chef de produit (épargne, crédit PPI, crédit PPO, crédit moto, location, carte, pack), Responsable banque digitale | `produit` ∈ {epargne, ppi, ppo, moto, location, carte, pack, appli} | 3 | Agrégé uniquement (k ≥ 15) |
| **DAT – Études et Data** | Data analyst, Chargé d'études marketing | — | 4 | Détail **pseudonymisé** avec quasi-identifiants **généralisés**, pas d'export |
| **AUD – Conformité et Audit** | DPO, Responsable conformité, RSSI | — | 0 (aucune donnée client) | Journal d'audit, politiques, revue des accès |
| **ADM – Administration** | Gestionnaire RH, Administrateur IAM | — | 0 (aucune donnée client) | Personnes, postes, contrats |

Regroupements faits par rapport à ta liste initiale de 9 familles, tous **[À VALIDER]** :
- Digital entre dans Produits, avec le poste « Responsable banque digitale » et `produit = appli`.
- Fidélisation entre dans Marketing : mêmes besoins en listes et en scores.
- Pilotage entre dans Direction : agrégats globaux dans les deux cas.
- Animation réseau est retirée : l'outil sert le siège. Le « Responsable animation commerciale » du siège
  rejoint Direction, car il suit les agences en agrégé.

### 3.3 Groupes de colonnes (utilisés par la matrice)

| Groupe | Colonnes (après normalisation) | Sensibilité (rang) |
|---|---|---|
| `IDENTIFIANT` | `radical` | Hors rang : stocké à part (`core.client_identite`) |
| `QUASI_ID` | `age`, `date_entree_relation`, `code_agence`, `wilaya` | 2 (Moyenne) |
| `REFERENTIEL` | `segment`, `categorie_client` | 1 (Faible) |
| `ACTIVITE` | `top_client_actif`, `top_csm` (calculés) | 1 (Faible) |
| `PRODUITS` | détention de chaque produit (`client_produit`) | 2 (Moyenne) |
| `SCORE_ATTRITION` | score d'attrition | 3 (Restreinte) |
| `SCORES_APPETENCE` | scores d'appétence par produit | 3 (Restreinte) |
| `FLUX` | montants et fréquences de débit et de crédit par mois | 4 (Sensible) |

> Cette classification **remplace** celle de `seed.cypher` (correction de l'incohérence I2). Elle suit ton
> tableau : quasi-identifiants avec agrégation obligatoire, produits internes, scores restreints, flux sensibles.
> **[À VALIDER]** : « Engagement » est-il un indicateur oui/non (alors `PRODUITS`) ou un montant (alors `FLUX`) ?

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

| Groupe | DIR | MKT | PRD (produit = X) | DAT | AUD | ADM |
|---|---|---|---|---|---|---|
| IDENTIFIANT | REFUSE | EXPORT_FINALISE | REFUSE | PSEUDONYMISE | REFUSE | REFUSE |
| QUASI_ID | AGREGE | AGREGE (tranche d'âge et wilaya dans l'export) | AGREGE | GENERALISE | REFUSE | REFUSE |
| REFERENTIEL | AGREGE | AGREGE | AGREGE | CLAIR | REFUSE | REFUSE |
| ACTIVITE | AGREGE | AGREGE | AGREGE | CLAIR | REFUSE | REFUSE |
| PRODUITS | AGREGE | AGREGE | AGREGE (tous produits : analyse de ventes croisées) | CLAIR | REFUSE | REFUSE |
| SCORE_ATTRITION | AGREGE | AGREGE (+ export) | AGREGE | CLAIR | REFUSE | REFUSE |
| SCORES_APPETENCE | AGREGE | AGREGE (+ export) | **AGREGE, seulement le score de son produit X** | CLAIR | REFUSE | REFUSE |
| FLUX | AGREGE | **REFUSE** (« sans montants ») | REFUSE | CLAIR | REFUSE | REFUSE |

Ce que chaque famille voit en plus :
- **AUD** : le journal d'audit, la matrice, les décisions du PDP et la revue des accès.
- **ADM** : les personnes, les postes et les contrats.

**[À VALIDER]** : le chef de produit a-t-il droit à une liste nominative des clients à fort score de son produit ?
Ce document suppose que **non** (agrégé seulement). Si c'est oui, on lui ajoute `EXPORT_FINALISE`.

### 3.6 Séparation des tâches (SoD)
- Une personne ne peut pas cumuler **AUD** avec une famille qui voit des données (DIR, MKT, PRD, DAT).
- Une personne ne peut pas cumuler **ADM** avec une famille qui voit des données.
- Un gestionnaire RH ne peut pas modifier sa propre affectation.
- Ces règles s'appliquent **dans midPoint** (exclusions de rôles) **et** sont revérifiées dans le PDP.

---

## 4. Modèle de sécurité cohérent

Correction de l'incohérence I1 : chaque modèle s'appuie désormais sur **une information différente**.

| Modèle | S'appuie sur | Règle |
|---|---|---|
| **RBAC** | La **famille** (claim `famille`) | Mode d'accès par groupe (matrice 3.5) |
| **ABAC** | Les attributs du **poste** (`produit`), de la **demande** (`finalite`) et du **contexte** (heure, canal) | PRD ne voit que le score d'appétence de son produit. L'export exige `finalite = campagne` et un plafond de lignes |
| **MLS (Bell-LaPadula)** | **Habilitation** de la famille (0 à 4) comparée au **rang** de sensibilité effectif de la colonne | Pas de lecture vers le haut : habilitation ≥ rang effectif. Pas d'écriture vers le bas : DAT (habilitation 4) **n'exporte rien** |
| **UCON** | `valid_until` (fin de CDD) et l'état de la session | Refus dès la date de fin, révocation des sessions à la mutation |
| **SoD** | Combinaison des postes d'une personne | Partie 3.6 |
| **k-anonymat** | Le **nombre de clients distincts** par groupe | `COUNT(DISTINCT id_client) >= 15` pour tout mode `AGREGE`. Classes d'équivalence ≥ 15 sur les quasi-identifiants généralisés pour `GENERALISE` |
| **Anti-inférence** | L'historique des groupes déjà publiés pour l'utilisateur | `0 < |A Δ B| < 15` entraîne un refus (déjà en place, déplacé dans PostgreSQL) |

Points précis :
- **Le claim `mls` disparaît du jeton.** L'habilitation se **déduit de la famille** dans `matrice.yaml` :
  le jeton dit qui tu es, la politique dit ce que tu peux voir.
- **Le claim `direction` disparaît** : il ne discriminait plus rien, puisque tout le monde est au siège.
- **Les claims du jeton** : `famille`, `poste`, `produit` (facultatif) et `valid_until`. Ils sont tous issus de midPoint.
- **Le rang effectif** : agréger ou pseudonymiser une colonne abaisse son rang d'un niveau (plancher 1),
  comme dans l'ADR 0006.
- **k = 15 n'est plus appliqué uniformément**. Il s'applique au mode `AGREGE` et aux classes de `GENERALISE`.
  L'export MKT n'y est pas soumis : il est protégé par la finalité, le plafond, la journalisation et l'absence de montants.

---

## 5. Base de données : découpage et schéma

### 5.1 Schémas PostgreSQL

| Schéma | Contenu | Qui y accède |
|---|---|---|
| `ref` | Référentiels : wilaya, agence, segment, catégorie client, produit, modèle de score | Lecture pour tous les rôles techniques |
| `core` | Données client normalisées | Le chargeur (écriture), la vue matérialisée (lecture) |
| `copilot` | **Vue matérialisée** dénormalisée et généralisée, servie au Copilot | `sga_app_reader` (lecture seule) |
| `iam` | Miroir en lecture de midPoint, **registre de révocation** | Le service de provisionnement (écriture), l'API (lecture) |
| `securite` | **Historique anti-inférence** (groupes publiés), `client_index` | `sga_inference` |
| `mkt` | Campagnes et exports de ciblage | L'API (journal des exports) |
| `audit` | Journal chaîné | En ajout seul. Lecture pour AUD |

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
  code_agence          char(3)  NOT NULL REFERENCES ref.agence
  -- wilaya du client = wilaya de son agence ([À VALIDER], sinon ajouter code_wilaya ici)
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
| `wilaya`, `code_agence` | `ref.agence` → `ref.wilaya` |
| `libelle_segment` | `ref.segment` |
| `top_client_actif`, `top_csm` | **Calculés** dans la vue à partir de `mouvement_mensuel` (plus stockés : une seule vérité) **[À VALIDER : règle de calcul]** |
| `cpt_cheque_dinars_115`, `cpt_devise_122`, `cpt_ccp_128` | Lignes de `client_produit`, produits de la famille `compte` |
| `top_epargne`, `top_carte`, `pack`, `appli`, `top_credit_ppi`, `top_credit_ppo`, `credit_moto`, `credit_location`, `top_engagement` | Lignes de `client_produit` |
| `score_attrition` | `client_score` avec `code_modele = 'attrition'` |
| `score_appetence_*` (épargne, carte, appli, ppi, ppo) | `client_score` avec `code_modele = 'app_<produit>'` |
| Les 12 variables de flux (janvier à mars) | `core.mouvement_mensuel`, 3 lignes par client |

### 5.4 Vue matérialisée du Copilot

`copilot.client_360` : une ligne par client, avec `id_client`, la **tranche d'âge**, l'**année d'entrée**,
la wilaya, l'agence, le segment, la catégorie, l'activité et le CSM calculés, un indicateur par produit,
le dernier score par modèle, et les flux pivotés par mois.
- `REFRESH MATERIALIZED VIEW CONCURRENTLY` après chaque chargement (cela exige un index unique sur `id_client`).
- Index sur `(wilaya)`, `(id_segment)` et `(code_agence)`.
- Elle **remplace** `v_clients_39_vars`, qui refaisait un GROUP BY sur 600 000 lignes à chaque requête.
- Le compilateur sémantique interroge **les tables `core` pour les jointures déclarées**, et la vue pour les
  questions simples, plus rapides.

### 5.5 Schémas `iam`, `mkt` et `securite`

```sql
CREATE TABLE iam.revocation (sub text PRIMARY KEY, revoked_before timestamptz NOT NULL);
CREATE TABLE iam.personne_miroir (matricule text PRIMARY KEY, sub text UNIQUE, nom text, prenom text,
                                  poste text, famille text, produit text, valid_until timestamptz,
                                  actif boolean NOT NULL, synchro_at timestamptz NOT NULL);

CREATE TABLE mkt.campagne (id_campagne bigserial PRIMARY KEY, nom text NOT NULL,
                           finalite text NOT NULL CHECK (finalite = 'campagne'),
                           cree_par text NOT NULL, cree_le timestamptz NOT NULL DEFAULT now());
CREATE TABLE mkt.export_ciblage (id_export bigserial PRIMARY KEY,
                           id_campagne bigint NOT NULL REFERENCES mkt.campagne,
                           nb_lignes integer NOT NULL CHECK (nb_lignes BETWEEN 1 AND 5000),
                           requete_semantique jsonb NOT NULL, audit_seq bigint NOT NULL,
                           cree_le timestamptz NOT NULL DEFAULT now());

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
ni la révocation ni les bitsets.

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
| `:Famille` | `code` (DIR, MKT…), `habilitation` | `matrice.yaml` |
| `:Poste` | `code`, `libelle`, `attribut_portee` | midPoint (exporté) |
| `:Finalite` | `code` (`campagne`, `etude`, `pilotage`) | `matrice.yaml` |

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
- Le graphe est **généré** (`python -m sga.graph seed`) à partir des trois fichiers YAML et des tables `ref`.
  On ne l'édite **jamais** à la main.
- Un test vérifie que chaque `Colonne` du graphe existe dans `information_schema` et inversement.
- Un test vérifie que chaque `PEUT_VOIR` correspond exactement à `matrice.yaml`.
- Si Neo4j est indisponible, `/ask` répond `503 semantique_indisponible` (échec fermé). L'authentification
  et les tableaux de bord précalculés continuent de fonctionner.

---

## 7. Pipeline du Copilot

### 7.1 Nouveau flux

```
Question
  → PEP d'entrée : jeton RS256, révocation (iam.revocation), UCON valid_until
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

Ordre de grandeur : de 4 à 6 modes sur environ 40 positions, soit plus de 10²⁴ matrices. Avec une
granularité **colonne** plutôt que groupe (environ 35 colonnes), on dépasse 10⁸⁰ : l'énumération est impossible.

**Objectifs** (à minimiser) :
1. `-couverture` : la part des **questions métier de référence** de chaque famille qui deviennent
   répondables, pondérée par leur importance (corpus de 20 à 30 questions par famille, rédigées avec
   l'encadrante). Chaque question est annotée par ses indicateurs et dimensions, que `semantic/modele.yaml`
   traduit en colonnes nécessaires : une question est répondable si toutes ses colonnes ont un mode utile
   pour la famille. Ce calcul n'a **pas besoin du compilateur SQL** : l'optimiseur ne dépend donc pas de l'étape 3.
2. `exposition` : la somme, sur les familles et les colonnes, de `poids(rang effectif) × effectif estimé de la famille`.
3. `complexite` : le nombre d'exceptions à la règle par défaut du groupe (une politique simple est auditable).

**Contraintes dures** (une matrice invalide est réparée ou pénalisée) :
- MLS : rang effectif ≤ habilitation de la famille ;
- AUD et ADM : tout à REFUSE ;
- FLUX : REFUSE pour MKT et PRD (exigence métier « sans montants ») ;
- IDENTIFIANT jamais en CLAIR ;
- SoD : aucune famille ne cumule données et audit.

**Opérateurs** (pymoo) : codage entier, échantillonnage aléatoire sur les modes autorisés plus la
matrice actuelle comme individu initial, croisement uniforme, mutation entière, réparation des
contraintes dures, `seed = 42`.

**Résultat** : un **front de Pareto** de matrices, présenté au DPO dans l'interface Audit
(« + 8 % de couverture pour + 12 % d'exposition »). Le DPO **choisit**, et le choix produit une proposition
de `policy/matrice.yaml`, vérifiée par Z3 puis versionnée. **L'humain décide, l'algorithme éclaire.**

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
- **Le temps** : hors ligne, quelques minutes sont acceptables. L'exigence de moins de 2 secondes du cahier
  ne s'applique plus à l'optimiseur. **[À VALIDER]** avec l'encadrante, car c'est un écart au cahier.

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
   n° 1, par exemple « un score d'attrition élevé est supérieur à 0,7 » ou « un client actif a au moins un
   mouvement sur 3 mois ». Le graphe donne la **structure**, le RAG donne le **sens**.
2. **Répondre aux questions documentaires** : procédures, fiches produits, règles de campagne.
3. **Expliquer les refus** : un extrait de la politique d'accès lisible, pour la page « Mes accès ».

### 9.3 Corpus cible (synthétique, de 30 à 40 documents)

| Catégorie | Exemples | Visibilité |
|---|---|---|
| Dictionnaire des indicateurs | Taux de détention, taux d'équipement, attrition, potentiel | Toutes les familles de données |
| Fiches produits | Épargne, PPI, PPO, moto, location, carte, pack, appli | Toutes. Fiche détaillée pour PRD selon le produit |
| Règles métier | Seuils de score, définition d'un client actif ou CSM | DIR, MKT, PRD, DAT |
| Procédures marketing | Montage d'une campagne, règles d'export, opposition client | MKT |
| Méthodologie data | Construction des scores, pseudonymisation, généralisation | DAT |
| Politique d'accès expliquée | Ce que voit chaque famille et pourquoi | Toutes, y compris AUD et ADM |
| Procédures de contrôle | Revue des accès, traitement d'une alerte d'inférence | AUD |
| Procédures RH | Embauche, CDD, mutation, départ | ADM |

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
- **Embeddings** : `nomic-embed-text` sur GPU sur la station (`OLLAMA_EMBED_NUM_GPU=-1`). Ré-ingestion
  automatique quand le corpus change (somme de contrôle par document).

---

## 10. IAM : midPoint, Keycloak et parcours RH

### 10.1 Rôle de chaque outil
- **midPoint est la source de vérité** des personnes, postes et contrats. **Tous** les comptes y naissent.
- **Keycloak** n'est qu'une **projection** : l'authentification, l'émission des jetons et les sessions.
- **L'API** lit le jeton. Elle consulte `iam.revocation` dans PostgreSQL, et non plus Neo4j.

### 10.2 Modèle midPoint

| Objet midPoint | Correspond à |
|---|---|
| `OrgType` | Siège SGA, puis Département Retail et Marketing, Conformité et Audit, DSI et RH (structure seulement, sans droits) |
| `RoleType` **métier** | Un par **poste** (ex. `Chef de produit Épargne`). Porte l'attribut `produit` |
| `RoleType` **applicatif** | Un par **famille** (DIR, MKT, PRD, DAT, AUD, ADM) |
| **Inducement** | Le poste donne sa famille. Exemple : `Chef de produit Épargne` donne `PRD` avec `produit = epargne` |
| `activation/validTo` | Fin de CDD, qui devient `valid_until` |
| Règles d'exclusion | SoD de la partie 3.6 |
| **Workflow d'approbation** | Affectation à un poste DAT ou MKT validée par le responsable (facultatif, belle démonstration) |
| **Campagne de certification** | Revue trimestrielle des accès par AUD (fonction native de midPoint) |
| **Tâche de réconciliation planifiée** | Désactive les comptes en fin de CDD et révoque les sessions |

### 10.3 Keycloak
- Claims : `famille`, `poste`, `produit` (facultatif) et `valid_until`. On **retire `mls` et `direction`**.
- **Le realm livré ne contient plus d'utilisateurs ni de clients de test.** Ils passent dans un fichier
  `realm-sga-test.json` chargé uniquement par la CI.
- `sslRequired: external` au minimum, pas de *direct grant* sur les clients publics.
- Comptes de service : `sga-provisioning` (synchronisation depuis midPoint). Le compte `sga-hr` **disparaît** :
  la RH est une personne de la famille ADM.

### 10.4 Parcours RH (l'interface RH de la partie 11)
1. **Le gestionnaire RH se connecte** : c'est une personne authentifiée, de famille ADM et de poste Gestionnaire RH.
2. **Il tape une phrase** : « Embauche de Karim Benali en CDD de 3 mois comme chef de produit épargne à
   partir du 5 janvier ».
3. **Le LLM produit un JSON** (schéma contraint) qui **pré-remplit un formulaire** : nom, prénom, poste
   (liste fermée), produit, type de contrat, début, durée ou date de fin.
4. **Le gestionnaire corrige et confirme.** La validation déterministe (`hr_rules`) reste obligatoire :
   poste connu, durée de CDD de 1 à 24 mois, SoD, interdiction de modifier sa propre affectation.
5. **midPoint crée la personne et l'affectation.** Les inducements donnent la famille, puis la projection
   Keycloak est faite et le miroir `iam` est mis à jour.
6. **L'audit est nominatif** : l'acteur est le gestionnaire RH, plus le compte de service seulement.
7. Mutation et départ suivent le même chemin. La révocation des sessions et de `iam.revocation` est immédiate.

> On corrige au passage l'effet de bord des alias (`hr_rules.py`). Les mots-clés deviennent ceux des
> **postes** (liste fermée affichée dans le formulaire), et non plus « marketing », qui classait un
> Directeur Marketing comme Analyste.

---

## 11. Interfaces et fonctionnalités

> **Principe** : une **application par famille**, avec le Copilot comme **panneau contextuel** intégré à
> chaque page. Il n'est plus la seule interface.

### 11.1 Socle commun (toutes les familles)
- **Accueil personnalisé** selon la famille et le poste.
- **Copilot** en panneau latéral. Il connaît la page en cours : « Explique ce pic sur Oran » depuis la carte.
- **Mes accès** : ce que je peux voir, à quel niveau et pourquoi. Généré à partir du graphe et de la matrice.
- **Pourquoi ce refus ?** : un bouton sur chaque refus, qui donne une explication tirée du RAG et de la politique.
- **Mes questions** : historique, favoris, questions enregistrées et réexécutables.
- **Signalement de groupes masqués** : « 3 groupes de moins de 15 clients masqués » dans chaque tableau ou graphique.

### 11.2 Par famille

| Famille | Pages et fonctionnalités |
|---|---|
| **DIR** | **Tableau de bord** : clients actifs, taux d'attrition élevé, taux d'équipement moyen, taux de digitalisation (KPI avec évolution sur 3 mois). **Carte de l'Algérie par wilaya** (ECharts). **Comparatif par segment et par catégorie**. **Flux agrégés mensuels**. Export PDF du tableau de bord |
| **MKT** | **Constructeur de segments** : filtres visuels, nombre de clients en direct, contrôle k. **Ciblage de campagne** : par exemple non-détenteurs d'épargne avec un score d'appétence > 0,7, avec aperçu agrégé puis **export journalisé** (finalité, plafond, nom de campagne). **Suivi des campagnes et exports** (`mkt.campagne`). **Vue rétention** : clients à risque par segment et par wilaya |
| **PRD** | **Fiche de mon produit** : taux de détention par segment et par wilaya, **potentiel** (nombre de non-détenteurs à score élevé), **matrice de ventes croisées** (détention croisée en carte de chaleur), répartition du score de mon produit |
| **DAT** | **Explorateur pseudonymisé** : tableau filtrable avec quasi-identifiants généralisés. **Profilage** des distributions. **Requêtes sémantiques enregistrées**. Aucun bouton d'export (règle MLS) |
| **AUD** | **Journal d'audit** filtrable (utilisateur, type, verdict) avec **vérification de la chaîne** en un clic. **Tableau des refus par motif** (RBAC, ABAC, MLS, k, inférence). **Alertes d'inférence**. **Exports de ciblage** à contrôler. **Front de Pareto de l'optimiseur** avec choix et proposition de matrice. **Revue des accès** (certification midPoint) |
| **ADM** | **Collaborateurs** (liste, recherche, statut). **Nouvelle instruction** (phrase vers formulaire vers confirmation). **Échéances** (CDD qui se terminent sous 30 jours). **Mutations et départs**. **Historique RH** |

### 11.3 Qualité du rendu
- **Pile technique** : Next.js 14, TypeScript, Tailwind, shadcn/ui, ECharts, TanStack Query.
  Authentification OIDC avec PKCE vers Keycloak.
- **Système de design** : une couleur par famille, des **badges de sensibilité** sur les colonnes (Faible,
  Moyenne, Restreinte, Sensible) et des états vides soignés.
- **Format algérien** : montants en DZD avec séparateurs (`1 234 567,00 DA`), dates en `jj/mm/aaaa`.
- **Graphiques** générés par le serveur (déjà déterministes) : le frontend ne fait que les afficher.
- **Accessibilité** : contrastes, navigation au clavier, textes alternatifs sur les graphiques.
- **Ordre de réalisation** : socle, puis DIR, puis MKT, puis ADM, puis AUD, puis PRD, puis DAT.
  Trois familles bien faites valent mieux que six à moitié.

---

## 12. Registre des défauts et incohérences

Légende : 🔴 critique, 🟠 important, 🟡 mineur. La colonne « Étape » renvoie au plan de la partie 13.

### 12.1 Sécurité

| ID | Gravité | Défaut | Où | Correction | Étape |
|---|---|---|---|---|---|
| D1 | 🔴 | MIN et MAX autorisés sur les colonnes « agrégat seul » : ils révèlent la valeur d'un client (fuite confirmée) | `tools/sql_guard.py:34` | Interdire `exp.Min` et `exp.Max` sur toute colonne `AGREGE`. Tests d'attaque dédiés | 0 |
| D2 | 🔴 | k-anonymat compté sur les **lignes** au lieu des clients distincts ou des classes de quasi-identifiants. Détail âge, wilaya et agence en clair pour l'Analyste | `pdp/engine.py:50`, matrice | `COUNT(DISTINCT id_client)` et classes d'équivalence. Généralisation des quasi-identifiants (partie 4) | 0 puis 2 |
| D3 | 🟠 | Secrets par défaut (`change-me`, `dev-salt`, `Change-me-1`) et DSN en dur | `pep/wiring.py:32-74`, `docker-compose.yml` | Classe `Settings` (pydantic-settings) qui **refuse de démarrer** avec une valeur par défaut. `.env` hors Git | 0 |
| D4 | 🟠 | Pseudonyme en `SHA256(radical‖sel)` tronqué : sel connu, donc dictionnaire de 10⁸ radicaux trivial | `sql_guard.py:221-225` | `HMAC-SHA256(clé secrète, radical)` avec la clé dans `.env`, et rotation documentée | 0 |
| D5 | 🟠 | Course entre `check` et `release` de l'anti-inférence | `pipeline.py:242/293` | Historique dans PostgreSQL, une seule transaction avec `pg_advisory_xact_lock(hashtext(sub))` | 2 |
| D6 | 🟠 | Ports Docker sur `0.0.0.0`, conteneur API en root, `CMD --dry-run` | `docker-compose.yml`, `Dockerfile` | `127.0.0.1:port:port`, `USER app`, vraie commande `uvicorn` | 0 |
| D7 | 🟠 | Clients publics de test avec *direct grant* et `sslRequired: none` dans le realm livré | `realm-sga.json` | Realm de test séparé pour la CI (partie 10.3) | 0 |
| D8 | 🟠 | Pas de limite de débit sur `/ask` (saturation du GPU) | `main.py` | Limite par `sub` (par exemple 10 requêtes par minute) et file d'attente LLM bornée | 2 |
| D9 | 🟡 | Purge des groupes sans index sur la date | `graph/inference_store.py` | Index `(sub, publie_le)` dans PostgreSQL (partie 5.5) | 2 |

### 12.2 Architecture et cohérence

| ID | Gravité | Incohérence | Correction | Étape |
|---|---|---|---|---|
| I1 | 🔴 | RBAC, ABAC et MLS dépendent tous du rôle | Partie 4 : RBAC par famille, ABAC par poste, finalité et contexte, MLS par habilitation de famille. Claims `mls` et `direction` retirés | 2 |
| I2 | 🔴 | La classification du code contredit la classification métier | `policy/catalogue.yaml` aligné sur la partie 3.3, tout le reste généré | 1 |
| I3 | 🟠 | Le nombre 39 est écrit en dur à six endroits | Catalogue unique, vue matérialisée générée, graphe généré, optimiseur sans vecteur fixe | 1 |
| I4 | 🟠 | Neo4j est une copie inutilisée (`graph/catalog.py` n'est lu nulle part), avec la révocation et les bitsets | Neo4j devient la couche sémantique (partie 6). Révocation et historique dans PostgreSQL | 2 et 3 |
| I5 | 🟠 | NSGA-II sur un espace minuscule, front ignoré, substituts incohérents | Partie 8 : optimisation hors ligne de la matrice. Substituts supprimés | 5 |
| I6 | 🟠 | Comptes créés hors midPoint, RH en compte de service, réconciliation non planifiée | Partie 10 | 4 |
| I7 | 🟡 | RAG calé sur les 5 profils, textes périmés, pas de seuil | Partie 9 | 6 |
| I8 | 🟡 | Z3 appelé à chaque requête alors qu'un moteur équivalent existe | Z3 en CI pour les preuves, moteur Python à l'exécution **[À VALIDER]** | 2 |
| I9 | 🟡 | Le LLM écrit du SQL libre, ce qui ouvre une grande surface et une relance coûteuse | Couche sémantique : le LLM produit un JSON et le compilateur écrit le SQL | 3 |
| I10 | 🟡 | `libelle_profil_sga` se confond avec les profils utilisateurs | Renommé `categorie_client` | 1 |
| I11 | 🟡 | `top_client_actif` et `top_csm` sont stockés alors qu'ils se déduisent des mouvements | Calculés dans la vue | 1 |
| I12 | 🟡 | Alias RH : « marketing » donne Analyste | Liste fermée de postes dans le formulaire | 4 |

### 12.3 Performance, qualité et documentation

| ID | Gravité | Défaut | Correction | Étape |
|---|---|---|---|---|
| P1 | 🟠 | Vue `v_clients_39_vars` recalculée à chaque requête (GROUP BY sur 600 000 lignes) | Vue matérialisée `copilot.client_360` | 1 |
| P2 | 🟡 | Pas de pool de connexions | `psycopg_pool` | 2 |
| P3 | 🟡 | Modèle `qwen2.5-coder:1.5b` : p50 de 13 s, routage faible | Benchmark sur la station (partie 15.3) | 8 |
| Q1 | 🟡 | `pipeline.ask` fait environ 180 lignes | Découpage en étapes nommées (partie 7.3) | 3 |
| Q2 | 🟡 | README périmé (phases 0 à 6, lien vers le repo privé, `pnpm e2e`) | Réécrit à l'étape 0, puis mis à jour à chaque étape | 0 |
| Q3 | 🟡 | `.gitkeep` inutiles | Supprimés | 0 |
| Q4 | 🟡 | CI : pas de `pip-audit`, actions non épinglées par SHA, image Docker non construite | Ajoutés | 0 |
| Q5 | 🟡 | ADR 0010 : « Reste à consigner » (décisions de la phase 6) | Rédigé | 0 |

---

## 13. Plan de réalisation

| Étape | Contenu | Terminé quand… | Durée indicative |
|---|---|---|---|
| **0. Cadrage et correctifs rapides** | ADR 0012 à 0020 (partie 16) validés par l'encadrante. Correction de D1, D3, D4, D6, D7, Q2 à Q5 | ADR signés. Tests d'attaque MIN/MAX au vert. L'API refuse de démarrer sans `.env` | 1 semaine |
| **1. Données** | `catalogue.yaml`. Schémas `ref` et `core`. Générateur synthétique adapté (graine 42). Vue matérialisée. Tests de schéma | Le chargement et le rafraîchissement passent. Le nombre de lignes et les distributions correspondent à l'ancien jeu | 1 à 2 semaines |
| **2. Politique** | `matrice.yaml`. PDP par famille, poste et finalité. k sur les clients distincts. `iam.revocation` et `securite.groupe_publie` avec transaction unique. Limite de débit. Invariants Z3 en CI | Tests de matrice exhaustifs (famille × groupe × mode). Invariants prouvés. Test de concurrence de l'anti-inférence | 1 à 2 semaines |
| **3. Couche sémantique** | `modele.yaml`. Graphe généré. LLM vers JSON. Compilateur avec jointures. `sql_guard` étendu. Découpage du pipeline | 50 questions du benchmark réécrites en sémantique, 0 fuite sur les attaques, jointures testées | 2 semaines |
| **4. IAM** | midPoint (postes, familles, inducements, SoD, réconciliation planifiée). Projection Keycloak. API RH (formulaire et confirmation). Realm nettoyé | Embauche, mutation, fin de CDD et départ testés de bout en bout. Audit nominatif | 1 à 2 semaines |
| **5. Optimiseur** | Problème de matrice, corpus de questions par famille, front, hypervolume, vérification Z3 | Front comparé à la recherche aléatoire et gloutonne. Une matrice choisie qui produit un `matrice.yaml` valide | 1 semaine |
| **6. RAG** | Nouveau corpus, étiquetage par famille, recherche hybride, seuil, jeu d'évaluation | Rappel@4 et MRR mesurés. Phrases-témoins jamais visibles hors portée | 3 à 4 jours |
| **7. Frontend** | Socle, puis DIR, MKT, ADM, AUD, PRD, DAT (partie 11) | Démonstration de bout en bout par famille | 2 à 3 semaines |
| **8. Mesures et rapport** | Benchmark des modèles sur la station, mesures de latence, de précision, de fuites et de propagation IAM | Tableaux du rapport remplis | 1 semaine |

**Dépendances entre étapes.**

| Étape | Dépend de | Pourquoi |
|---|---|---|
| 0. Cadrage | — | Point de départ |
| 1. Données | 0 | Le schéma applique les décisions des ADR |
| 2. Politique | 1 | La matrice s'appuie sur le catalogue et les schémas `iam` et `securite` |
| 3. Sémantique | 1 et 2 | Le compilateur interroge le schéma et le PDP décide avant compilation |
| 4. IAM | 2 | Les claims `famille`, `poste` et `produit` sont définis par la matrice |
| 5. Optimiseur | 2 (+ `modele.yaml`) | Il produit une `matrice.yaml` ; pas besoin du compilateur (partie 8.2) |
| 6. RAG | 2 ; 3 pour l'injection dans le prompt | Corpus et RLS d'abord, branchement sur le LLM n° 1 à la fin |
| 7. Frontend | 2 pour le socle ; 3, 4 et 5 pour leurs pages | Le socle se fait sur des maquettes d'API, chaque page suit son API |
| 8. Mesures | 3 et 6 (et le reste pour les mesures complètes) | On mesure le pipeline final |

```
0 → 1 → 2 ─┬→ 3 ──────────→ 8
           ├→ 4
           ├→ 5
           ├→ 6 (fin branchée sur 3)
           └→ 7 (pages branchées sur 3, 4, 5)
```

**Répartition dans le binôme.**
- Les étapes 0 à 2 se font **ensemble** : ce sont les fondations communes.
- Ensuite, **la personne A** prend les étapes 3, 6 et 8 (données, sémantique, LLM).
- **La personne B** prend les étapes 4, 5 et 7 (IAM, optimiseur, frontend).
- Les étapes 4 et 5 ne dépendent pas de l'étape 3 : elles avancent en parallèle.

**Si le temps manque.**
- **Indispensable** : les étapes 0 à 4, plus le frontend socle, DIR, MKT et ADM.
- **Version réduite** :
  - optimiseur : garder l'actuel en l'assumant dans le rapport (« petit espace, vérifié par un oracle ») ;
  - RAG : seulement réécrire le corpus ;
  - Z3 : le laisser à l'exécution.
- **À ne jamais sacrifier** : l'étape 0. Coder la refonte sans validation, c'est risquer de la refaire.

---

## 14. Questions à faire valider par l'encadrante

1. Le regroupement en **6 familles** (Digital dans Produits, Fidélisation dans Marketing, Pilotage dans
   Direction, Réseau retiré) convient-il ?
2. La **wilaya du client** est-elle toujours celle de son agence ?
3. « **Engagement** » est-il un indicateur oui/non ou un montant ?
4. **Règles de calcul** de « client actif » et de « CSM » (sans mouvement) : sur combien de mois ?
5. Le **chef de produit** a-t-il droit à une liste nominative des clients à fort score ?
6. L'**export de ciblage** MKT contient-il le **radical en clair** ou un pseudonyme résolu par l'outil de campagne ?
   Quel plafond de lignes ?
7. Accepte-t-elle que **NSGA-II optimise la matrice hors ligne** au lieu de la sélection de colonnes en
   moins de 2 s, ce qui est un écart au cahier ?
8. **Z3** doit-il rester dans le chemin de chaque requête, ou les preuves en CI suffisent-elles ?
9. La Direction a-t-elle besoin d'une notion de **région commerciale** comme axe d'analyse ? Si oui, on ajoute
   une table `ref.region`.
10. Faut-il un **workflow d'approbation** midPoint pour les postes de la famille DAT ?

---

## 15. Démarrage pratique

### 15.1 Station du binôme (RTX 5070, 12 Go de VRAM, 32 Go de RAM)
- **Docker Desktop avec WSL2** : fichier `%UserProfile%\.wslconfig` avec `memory=16GB` et `processors=6`,
  pour faire tourner midPoint, l'API, PostgreSQL, Neo4j et Keycloak ensemble.
- **Ollama natif Windows** (accès direct au GPU) avec `OLLAMA_HOST=127.0.0.1` : ne **jamais** l'exposer sur
  le réseau.
- **Synchronisation** entre vos deux PC par Git (branche par étape, revue croisée). Pour utiliser le GPU de
  la station à distance, passer par un VPN privé (Tailscale) et jamais par Internet.

### 15.2 Fichier `.env` (modèle, aucune valeur réelle commitée)
```
SGA_ENV=dev
POSTGRES_PASSWORD=<généré>
SGA_APP_READER_PASSWORD=<généré>
SGA_INFERENCE_PASSWORD=<généré>
NEO4J_PASSWORD=<généré>
KEYCLOAK_ADMIN_PASSWORD=<généré>
MIDPOINT_ADMIN_PASSWORD=<généré>
SGA_PSEUDO_HMAC_KEY=<32 octets aléatoires en base64>
OLLAMA_MODEL=<choisi par le benchmark>
OLLAMA_EMBED_NUM_GPU=-1
```
Générer chaque secret, par exemple avec `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

### 15.3 Choix du modèle (sur la station)
- **Candidats** : un 7-8B en quantification Q8, un 14B en Q4 (Qwen2.5-Coder 14B, Qwen3 14B), et un MoE de
  20 à 30B (gpt-oss-20b, Qwen3-30B-A3B), tant qu'il tient dans environ 11 Go de VRAM.
- **Protocole** : le même benchmark `tests/eval/` réécrit en requêtes sémantiques (étape 3), 3 passes chacun.
- **Mesures** : précision (stricte et souple), fuites (doivent rester à 0), latence p50 et p95, VRAM.
- **Choix** : le plus précis avec une p95 inférieure à 8 s. Le JSON contraint (sortie structurée d'Ollama)
  est obligatoire pour tous.

### 15.4 Arborescence cible des nouveaux fichiers
```
policy/
  catalogue.yaml        # colonnes, groupes, rangs (source de vérité, partie 3.3)
  matrice.yaml          # famille × groupe → mode, habilitations, finalités (partie 3.5)
semantic/
  modele.yaml           # tables, jointures, indicateurs, dimensions, synonymes (partie 6)
rag/corpus/*.md         # documents étiquetés (familles, rang)
backend/src/sga/
  semantic/             # validation JSON, compilateur SQL, accès au graphe
  pdp/                  # moteur famille, poste, finalité ; preuves Z3
  optimizer/            # problème de matrice (hors ligne)
infra/postgres/init/    # schémas ref, core, copilot, iam, securite, mkt, audit
frontend/               # Next.js (partie 11)
docs/adr/0012…0020      # partie 16
```

---

## 16. ADR à rédiger

| ADR | Titre | Remplace ou complète |
|---|---|---|
| 0012 | Familles, postes et matrice d'accès | Remplace les 5 profils (ADR 0005 et 0006) |
| 0013 | Modèle de sécurité : rôle distinct de RBAC, ABAC, MLS, UCON, SoD et du k-anonymat | Complète l'ADR 0006 |
| 0014 | Schéma normalisé, isolement de l'identifiant, vue matérialisée | Remplace l'ADR 0003 |
| 0015 | Couche sémantique Neo4j, compilateur SQL, le LLM n'écrit plus de SQL | Remplace une partie de l'ADR 0009, complète l'ADR 0007 |
| 0016 | Révocation et historique anti-inférence dans PostgreSQL (transaction unique) | Modifie les ADR 0010 et 0011 |
| 0017 | NSGA-II : optimisation de la matrice d'accès hors ligne | Remplace l'ADR 0008 |
| 0018 | RAG recâblé (corpus, étiquetage par famille, recherche hybride, seuil) | Remplace la décision 3 de l'ADR 0010 |
| 0019 | IAM : postes et familles dans midPoint, RH humaine, réconciliation planifiée | Remplace l'ADR 0011 |
| 0020 | Frontend par famille et Copilot contextuel | Nouveau (phase 9) |

---

*Rapport établi à partir de la relecture du dépôt `pfe-copie` au 2026-12-01. Les numéros de lignes cités
correspondent à cette version.*
