# Cahier des Charges & Architecture Technique — Copilot Business Sécurisé (PFE Société Générale Algérie)

## 1. Contexte Organisationnel et Objectifs du Projet

Ce projet de Fin d'Études (PFE) est conçu pour le **Siège Social de Société Générale Algérie (SGA)**, au sein du **Pôle Commercial Retail & Marketing** (rattaché directement à la Direction Générale, aux côtés des directions centrales : *Pôle Commercial Corporate, Direction des Paiements, Direction des Risques, Direction de l'Audit, Direction Conformité, Direction des Ressources Humaines, Pôle Support & Opérations — DSI / Data Office*).

### Vision & Objectifs Fondamentaux

1. **Copilot Business Décisionnel sous Gouvernance Zero-Trust :** Permettre aux collaborateurs du Pôle Retail & Marketing d'interroger les données clients en langage naturel (requêtes analytiques, graphiques, définitions métier) tout en garantissant une sécurité mathématiquement vérifiable (moindre privilège, anti-inférence, $k$-anonymat, séparation des pouvoirs).

2. **Séparation stricte entre Intelligence Artificielle et Autorité :** Le modèle de langage (LLM) agit uniquement comme une interface de traduction d'intention et de synthèse. **Il ne décide jamais des droits d'accès.** Toute décision est rendue par un moteur symbolique déterministe (PDP) et appliquée par des points de contrôle hermétiques (PEP).

3. **Gestion Dynamique du Cycle de Vie RH (NLP** $\rightarrow$ **IGA) :** Automatiser l'attribution, la mutation et la révocation des droits d'accès (contrats CDD, changements de direction) à partir d'instructions RH en langage naturel, couplées à Evolveum midPoint, Keycloak, Neo4j et au contrôle continu (UCON).

4. **Souveraineté & Secret Bancaire (100 % Local) :** Aucune donnée client réelle n'est utilisée (génération 100 % synthétique avec seed fixe) et aucune donnée ne sort de l'infrastructure locale.

---

## 2. Architecture Globale du Système (4 Couches + Flux RH)

L'architecture repose sur **4 couches principales** garantissant le contrôle d'accès de bout en bout, complétées par un **pipeline d'automatisation RH** :

```
+-----------------------------------------------------------------------------------+
| 0. PIPELINE RH & CYCLE DE VIE (Provisionnement & Révocation Automatique)          |
| [Instruction Textuelle RH] ---> [Agent NLP RH (JSON)] ---> [midPoint (IGA)]       |
|                                                               |                   |
|                                       +-----------------------+                   |
|                                       v                       v                   |
|                              [Keycloak (OIDC)]        [Neo4j (Graphe)]            |
|                              (Attributs + valid_until) (Identités, Rôles, UCON)   |
+-----------------------------------------------------------------------------------+
                                                                |
                                                                v (Contexte identité)
+-----------------------------------------------------------------------------------+
| 1. INTERFACE & AUTHENTIFICATION (PEP d'Entrée)                                    |
| [Utilisateur Métier] ---> [Next.js 14 UI] ---> [Keycloak (Token JWT OIDC)]        |
|                                                       |                           |
|                                                       v                           |
|                                           [PEP Entrée (FastAPI)]                  |
|                                           (Vérification JWT + Prompt Métier)      |
+-----------------------------------------------------------------------------------+
                                                        |
                                                        v
+-----------------------------------------------------------------------------------+
| 2. COUCHE INTELLIGENCE & GOUVERNANCE (Cerveau Hybride - PDP)                      |
|                                                                                   |
|   [LLM Orchestrateur (Ollama)] ---> Extrait l'intention & colonnes candidates     |
|                 |                                                                 |
|                 v                                                                 |
|   [Graphe de Connaissances (Neo4j)] ---> Sensibilité des 39 vars + Historique     |
|                 |                                                                 |
|                 v                                                                 |
|   [Optimiseur NSGA-II (pymoo)] ---> Calcule le sous-ensemble MINIMAL de colonnes   |
|                 |                   (Pareto : Utilité Métier vs Moindre Privilège)|
|                 v                                                                 |
|   [Moteur Symbolique (Z3)] ---> Évalue RBAC, ABAC, MLS, SoD, UCON et k-anonymat   |
+-----------------------------------------------------------------------------------+
                                                        | (Décision PDP)
                                                        v
+-----------------------------------------------------------------------------------+
| 3. PASSERELLE D'EXÉCUTION DES OUTILS (PEP Outils)                                 |
|                                                                                   |
|                         +---> [RAG Sécurisé] (Glossaire SGA filtré par MLS)       |
|   [Tool Routing] -------+---> [Text-to-SQL + sql_guard] ---> [PostgreSQL 16]      |
|                         +---> [Chart Generator (ECharts)] (Bloqué si cohorte < k) |
+-----------------------------------------------------------------------------------+
                                                        |
                                                        v
+-----------------------------------------------------------------------------------+
| 4. PEP DE SORTIE & AUDIT CRYPTOGRAPHIQUE                                          |
| [Journal d'Audit Chaîné (Hash Chain)] <--- Preuve formelle de chaque décision     |
+-----------------------------------------------------------------------------------+
```

### Fonctionnement Détaillé des Couches

1. **Couche 0 — Pipeline RH & Cycle de Vie :**
   * Une instruction textuelle RH (ex. : *« Embauche de Nazim en tant que Data Analyst en CDD pour 6 mois »* ou *« Mutation de Sarah du Pôle Retail vers la Direction de l'Audit »*) est convertie par un micro-agent NLP en payload JSON structuré.
   * **Evolveum midPoint** réconcilie l'identité et propage les attributs vers **Keycloak** (incluant `valid_until`) et **Neo4j**. En cas de mutation ou d'expiration de contrat, la révocation s'effectue en cascade et le moteur **UCON** bloque tout accès résiduel.

2. **Couche 1 — Interface & Authentification (PEP d'Entrée) :**
   * L'utilisateur du Pôle Retail & Marketing s'authentifie via **Keycloak** (protocole OIDC). Le jeton JWT embarque son rôle, sa direction et son niveau d'habilitation MLS.
   * Le **PEP (Policy Enforcement Point)** d'entrée intercepte le prompt métier, valide le jeton et transmet la requête avec le contexte d'identité à la couche de gouvernance.

3. **Couche 2 — Intelligence & Gouvernance (Cerveau Hybride - PDP) :**
   * **LLM Orchestrateur + Neo4j :** Le LLM extrait l'intention et les colonnes candidates. **Neo4j** fournit le graphe des identités, la sensibilité des 39 colonnes et l'historique des requêtes de l'utilisateur.
   * **Optimiseur Métaheuristique (NSGA-II) :** Résout un problème bi-objectif sur un vecteur binaire de 39 variables pour sélectionner le **sous-ensemble minimal** de colonnes nécessaires (front de Pareto entre *utilité métier* et *moindre privilège*).
   * **Moteur Symbolique (Z3 — Logique Déontique) :** Évalue formellement **RBAC**, **ABAC**, **UCON**, **MLS**, **SoD** et vérifie le seuil de $k$**-anonymat** ($k=15$) ainsi que la **détection d'attaques par différence** entre requêtes successives. Il rend la décision **PDP** (*Accordé*, *Accordé avec Masquage*, ou *Refusé*).

4. **Couche 3 — Passerelle d'Exécution des Outils (PEP Outils) :**
   * **RAG Sécurisé :** Interroge le glossaire interne SGA et les métadonnées (filtrés selon le niveau MLS de l'utilisateur).
   * **Text-to-SQL Sécurisé (`sqlglot` + `sql_guard`) :** Génère la requête SQL sur PostgreSQL, valide son arbre syntaxique (AST) contre la décision PDP, injecte le masquage dynamique (`Radical`) et impose `HAVING COUNT(*) >= 15`.
   * **Chart Generator (`Apache ECharts`) :** Génère les visualisations interactives avec blocage automatique si une série représente moins de $k$ clients.

5. **Couche 4 — Audit Vérifiable :**
   * **Journal d'Audit Chaîné (Hash Chain) :** Enregistre chaque décision du PDP avec une empreinte cryptographique chaînée (garantissant l'inaltérabilité des logs pour la Direction de l'Audit).

---

## 3. Infrastructure Matérielle & Répartition du Développement

Le projet s'appuie sur deux environnements complémentaires :

### A. Poste de Développement Principal (PC Portable)
* **Configuration :** ASUS VivoBook — Intel Core i7-1065G7 (1.30–1.50 GHz), **12 Go RAM** (11,8 Go utilisables), GPU dédié **2 Go VRAM**, stockage 1,36 To.
* **Rôle :** Développement complet du code (Phases 0 à 9), exécution des tests unitaires et d'intégration, validation de la gouvernance Z3/NSGA-II/Neo4j/Keycloak, test de la Phase 8 (midPoint en isolation) et validation du pipeline LLM avec un micro-modèle (`qwen2.5-coder:1.5b` / `llama3.2:1b` tenant dans 2 Go VRAM).
* **Optimisation WSL2 :** Mémoire Docker plafonnée à 6 Go via `.wslconfig` et exécution des briques Docker par profils ciblés.

### B. Station d'Exécution Lourde & Benchmark (Poste du Binôme)
* **Configuration :** AMD Ryzen 5 7500F, **32 Go RAM DDR5**, **NVIDIA GeForce RTX 5070 (12 Go VRAM)**.
* **Rôle :** Exécution simultanée de la stack complète (`--profile full` incluant midPoint), exécution des modèles LLM de production 100 % en VRAM (`Qwen2.5-Coder-7B-Instruct` Q4_K_M ~4,7 Go + `nomic-embed-text` ~0,5 Go avec `num_ctx = 4096`), et passage du benchmark final de la Phase 6 (précision sur 50 questions, latence p95 et mesure VRAM $\le$ 12 Go).

---

## 4. Stack Technique

| Composant | Technologie | Rôle dans l'Architecture | 
| ----- | ----- | ----- | 
| **Frontend** | **Next.js 14 (TypeScript) + TailwindCSS + Shadcn/UI + Apache ECharts** | Interface du Copilot Business, tableaux de bord marketing, vue de vérification d'audit. | 
| **Backend & PEP/PDP** | **FastAPI (Python 3.11+)** | Point d'application des politiques (PEP), API REST, orchestration des agents et du PDP. | 
| **IAM & Fédération** | **Keycloak (OIDC) + Evolveum midPoint** | Authentification SSO, gestion des jetons attributaires et gouvernance du cycle de vie RH. | 
| **Graphe de Connaissances** | **Neo4j 5** | Modélisation des relations Utilisateurs-Rôles-Colonnes-Sensibilité et historique anti-inférence. | 
| **Optimisation & Logique** | **Pymoo (NSGA-II) + Z3** | Calcul du sous-ensemble minimal (moindre privilège) et vérification formelle déontique ($k$-anonymat, SoD, UCON). | 
| **Base Décisionnelle** | **PostgreSQL 16 + pgvector** | Stockage relationnel étendu sur 12 mois (50 000 clients / 600 000 lignes) + vue des 39 variables + vecteurs RAG. | 
| **Moteur LLM Local** | **Ollama (CUDA)** | Inférence locale des modèles `Qwen2.5-Coder` et `nomic-embed-text`. | 

---

## 5. Modélisation Relationnelle & Dictionnaire Strict des 39 Variables

Pour supporter à la fois les analyses temporelles sur une année complète et le respect strict des **39 variables** du cahier des charges, la base PostgreSQL utilise un schéma hybride (**Long + Vue T1**) :
* **`dim_clients` (50 000 lignes) :** Contient les 27 variables fixes du client (profil, équipement, crédits).
* **`fact_flux_mensuels` (600 000 lignes — Format Long) :** Stocke l'historique complet sur 12 mois (`mois` de 1 à 12, `debit`, `freq_debit`, `credit`, `freq_credit`).
* **`v_clients_39_vars` (Vue SQL) :** Expose exactement les **39 colonnes** attendues par le moteur de gouvernance et l'optimiseur NSGA-II en pivotant le premier trimestre (Janvier, Février, Mars).

*(Les colonnes en base sont nommées en `snake_case` pour garantir une précision maximale du Text-to-SQL, avec une table de correspondance vers les libellés métiers français exacts ci-dessous).*

### A. Identification, Profil Client & Rattachement Réseau — 10 variables

| \# | Variable Métier | Colonne SQL | Type | Description Métier (SGA) | Sensibilité | 
| ----- | ----- | ----- | ----- | ----- | ----- | 
| 1 | `Radical` | `radical` | Identifiant | Identifiant unique du client (PII critique). | **Haute (Masqué/Hash)** | 
| 2 | `Date entrée en relation` | `date_entree_relation` | Date | Début de la relation client-banque. | Faible | 
| 3 | `Age` | `age` | Numérique | Âge du client. | Moyenne ($k$-anonymat) | 
| 4 | `Libellé profil SGA` | `libelle_profil_sga` | Catégorielle | Profil commercial attribué au client. | Faible | 
| 5 | `Wilaya` | `wilaya` | Catégorielle | Wilaya de rattachement du client. | Moyenne ($k$-anonymat) | 
| 6 | `Code agence` | `code_agence` | Catégorielle | Agence bancaire de rattachement. | Moyenne ($k$-anonymat) | 
| 7 | `Libellé Segment` | `libelle_segment` | Catégorielle | Segment marketing existant. | Faible | 
| 8 | `Top Client Actif` | `top_client_actif` | Binaire | Statut actif (`1`) ou inactif (`0`). | Faible | 
| 9 | `Score d'attrition` | `score_attrition` | Numérique | Risque de désengagement (churn) du client. | Moyenne | 
| 10 | `Top CSM` | `top_csm` | Binaire | Indicateur client sans mouvement. | Faible | 

### B. Équipement Comptes, Épargne, Cartes & Digital — 11 variables

| \# | Variable Métier | Colonne SQL | Type | Description Métier (SGA) | Sensibilité | 
| ----- | ----- | ----- | ----- | ----- | ----- | 
| 11 | `Cpt chèque dinars 115` | `cpt_cheque_dinars_115` | Binaire | Détention d'un compte chèque en dinars (115). | Faible | 
| 12 | `CPT Devise 122` | `cpt_devise_122` | Binaire | Détention d'un compte devise (122). | Moyenne | 
| 13 | `Cpt CCP 128` | `cpt_ccp_128` | Binaire | Détention d'un compte CCP (128). | Faible | 
| 14 | `Top Epargne` | `top_epargne` | Binaire | Détention d'un produit d'épargne. | Faible | 
| 15 | `Score appétence Epargne` | `score_appetence_epargne` | Numérique | Probabilité d'intérêt pour l'épargne. | Faible | 
| 16 | `Top Carte` | `top_carte` | Binaire | Détention d'une carte bancaire. | Faible | 
| 17 | `Score appétence Carte` | `score_appetence_carte` | Numérique | Appétence pour une carte bancaire. | Faible | 
| 18 | `Pack` | `pack` | Binaire | Détention d'un pack bancaire. | Faible | 
| 19 | `APPLI` | `appli` | Binaire | Utilisation de l'application mobile SGA. | Faible | 
| 20 | `Score appétence APPLI` | `score_appetence_appli` | Numérique | Appétence pour l'application mobile. | Faible | 
| 21 | `TOP Engagement` | `top_engagement` | Binaire | Existence d'un engagement bancaire global. | Moyenne | 

### C. Engagements & Crédits — 6 variables

| \# | Variable Métier | Colonne SQL | Type | Description Métier (SGA) | Sensibilité | 
| ----- | ----- | ----- | ----- | ----- | ----- | 
| 22 | `TOP Crédit PPI` | `top_credit_ppi` | Binaire | Détention d'un crédit PPI (Immobilier). | Haute | 
| 23 | `Score appétence PPI` | `score_appetence_ppi` | Numérique | Appétence pour le crédit PPI. | Moyenne | 
| 24 | `Top Crédit PPO` | `top_credit_ppo` | Binaire | Détention d'un crédit PPO (Consommation). | Haute | 
| 25 | `Score appétence PPO` | `score_appetence_ppo` | Numérique | Appétence pour le crédit PPO. | Moyenne | 
| 26 | `Crédit Moto` | `credit_moto` | Binaire | Détention d'un crédit moto. | Haute | 
| 27 | `Crédit Location` | `credit_location` | Binaire | Détention d'un crédit location. | Haute | 

### D. Flux Financiers & Fréquences Trimestrielles T1 — 12 variables

| \# | Variable Métier | Colonne SQL | Type | Description Métier (SGA) | Sensibilité | 
| ----- | ----- | ----- | ----- | ----- | ----- | 
| 28–29 | `Débit Janv` / `Freq débit Janv` | `debit_janv` / `freq_debit_janv` | Numérique | Montant et fréquence des débits en janvier. | Haute / Moyenne | 
| 30–31 | `Crédit Janv` / `Freq crédit Janv` | `credit_janv` / `freq_credit_janv` | Numérique | Montant et fréquence des crédits en janvier. | Haute / Moyenne | 
| 32–33 | `Débit Fév` / `Freq débit Fév` | `debit_fev` / `freq_debit_fev` | Numérique | Montant et fréquence des débits en février. | Haute / Moyenne | 
| 34–35 | `Crédit Fév` / `Freq crédit Fév` | `credit_fev` / `freq_credit_fev` | Numérique | Montant et fréquence des crédits en février. | Haute / Moyenne | 
| 36–37 | `Débit Mars` / `Freq débit Mars` | `debit_mars` / `freq_debit_mars` | Numérique | Montant et fréquence des débits en mars. | Haute / Moyenne | 
| 38–39 | `Crédit Mars` / `Freq crédit Mars` | `credit_mars` / `freq_credit_mars` | Numérique | Montant et fréquence des crédits en mars. | Haute / Moyenne | 

---

## 6. Les 5 Profils Utilisateurs & Matrice de Gouvernance

Les profils sont strictement alignés sur l'organigramme du Siège Social de SGA, avec une séparation nette entre les métiers analytiques, l'ingénierie technique et le contrôle d'audit.

### 1. Analyste Marketing (`Analyste_Marketing`)
* **Direction :** Pôle Commercial Retail & Marketing.
* **Niveau MLS :** `Confidentiel-Métier`.
* **Droits & Restrictions :** Accès aux segments, wilayas, équipements et scores d'appétence/attrition. Le `Radical` est masqué (`***`) et les flux financiers ne sont visibles qu'en agrégats ($k \ge 15$).

### 2. Data Scientist / Data Miner (`Data_Scientist`)
* **Direction :** Pôle Commercial Retail & Marketing (Cellule Data).
* **Niveau MLS :** `Restreint-Analytique`.
* **Droits & Restrictions :** Accès large aux 39 variables pour l'exploration statistique et le scoring. Le `Radical` est pseudonymisé (hash) et les requêtes sont soumises au contrôle anti-inférence (détection des attaques par différence dans Neo4j) et au seuil $k \ge 15$.

### 3. Product Owner / Chef de Produit (`Product_Owner`)
* **Direction :** Pôle Commercial Retail & Marketing (Offres & Produits).
* **Niveau MLS :** `Confidentiel-Métier (Agrégé)`.
* **Droits & Restrictions :** Accès exclusif aux vues agrégées et KPIs de performance par produit bancaire (Cartes, Épargne, Crédits PPI/PPO, Moto, Location). Aucun accès unitaire client.

### 4. Data / AI Engineer (`Data_Engineer`)
* **Direction :** Pôle Support & Opérations — DSI / Data Office.
* **Niveau MLS :** `Technique-Admin` (Soumis à la **Séparation des Tâches — SoD**).
* **Droits & Restrictions :** Administration des schémas PostgreSQL, qualité des données et consultation des métriques techniques anonymisées (latence LLM, erreurs SQL). **Interdiction formelle** de requêter les données métier clients en clair ou de modifier le journal d'audit de sécurité.

### 5. Auditeur Interne (`Auditeur_Interne`)
* **Direction :** Direction de l'Audit / Direction Conformité.
* **Niveau MLS :** `Audit-Global` (Lecture Seule).
* **Droits & Restrictions :** Accès exclusif au **Journal d'Audit Chaîné**, aux preuves de décisions du PDP (blocages $k$-anonymat, tentatives d'inférence, violations SoD) et aux logs de réconciliation RH midPoint. Aucun accès aux tables commerciales clients.

---

## 7. Plan d'Exécution par Phases & Répartition Environnements

| Phase | Contenu & Objectifs | Lieu d'Exécution & Test | Critères de Validation |
| :--- | :--- | :--- | :--- |
| **0. Cadrage et socle** | Dépôt Git, `CLAUDE.md`, ADR, outillage (`uv`, `ruff`, `lint-imports`), CI. | **PC Portable** (Dev) + **Station 5070** (Vérif CUDA) | `pytest`, `ruff`, `lint-imports` au vert ; `ollama ps` affiche 100 % GPU sur la 5070. |
| **1. Données & PostgreSQL** | Générateur synthétique déterministe (`seed=42`, 50k clients, 600k lignes flux) + vue 39 vars + rôles DB SoD. | **PC Portable** | Tests sur les 39 colonnes et domaines ; reproductibilité par hash ; isolation des rôles SQL. |
| **2. IAM Keycloak** | Realm `sga`, 5 profils, attributs OIDC (`role`, `direction`, `mls`, `valid_until`), vérification JWT FastAPI. | **PC Portable** | Obtention des jetons des 5 profils ; rejet `401` sur jeton expiré ou falsifié. |
| **3. Moteur Gouvernance (PDP)** | Règles RBAC/ABAC/MLS/SoD/UCON/$k$-anonymat en Python pur + Z3. | **PC Portable** | Tests table-driven (5 profils $\times$ 39 colonnes) ; 100 % couverture de branches ; zéro import LLM vérifié par `lint-imports`. |
| **4. Neo4j et Audit** | Graphe identités/rôles/colonnes/sensibilité, historique requêtes, journal chaîné par hash. | **PC Portable** | Détection de toute altération du journal via `audit verify` ; 1 décision PDP = 1 entrée chaînée. |
| **5. Optimiseur NSGA-II** | Formulation binaire 39 variables (utilité vs risque d'exposition) via `pymoo`. | **PC Portable** | Sur 20 questions annotées : sélection minimale exacte sans colonne refusée par le PDP en $< 2\text{s}$. |
| **6. LLM & Text-to-SQL** | Ollama, extraction d'intention, génération SQL, `sql_guard` (`sqlglot`). | **Dev sur PC Portable** (`1.5b`) $\rightarrow$ **Benchmark sur Station 5070** (`7b`) | Sur Station 5070 : précision $\ge 70\%$ sur 50 questions, 0 fuite sur 30 attaques, pic VRAM $\le 12\text{ Go}$. |
| **7. RAG, Charts, Anti-inférence** | RAG filtré par MLS (`pgvector`), blocage graphiques $< k$, détection requêtes par différence. | **PC Portable** (Validation complète) | Documents hors MLS invisibles ; graphiques $< 15$ bloqués ; blocage à la 2e requête d'une attaque par différence. |
| **8. Agent RH NLP & midPoint** | Instruction textuelle RH $\rightarrow$ JSON $\rightarrow$ midPoint $\rightarrow$ Keycloak/Neo4j (CDD Nazim avec expiration UCON + Mutation Retail $\rightarrow$ Audit). | **PC Portable** (midPoint isolé) + **Station 5070** (`--profile full`) | Révocation en cascade vérifiée ; blocage UCON après expiration CDD ; mesure du délai de propagation. |
| **9. Frontend, E2E & Évaluation** | Interface Next.js 14 + ECharts, vue d'audit, tests Playwright E2E, rapport final. | **PC Portable** (`--profile light`) + **Station 5070** (`--profile full`) | Parcours E2E validés pour les 5 profils ; rapport final généré (précision, fuites, latence p95, VRAM). |

---

## 8. Protocole de Validation & Déploiement Docker pour le Binôme

### Règle de Validation à chaque Fin de Phase (Sur le PC Portable)
Avant de livrer une phase validée sur le dépôt GitHub, exécuter systématiquement :
1. **Validation des tests et de l'architecture :**
   ```bash
   cd backend && uv run pytest && uv run lint-imports && uv run ruff check .
   ```
2. **Synchronisation des configurations d'infrastructure :** Vérifier que les fichiers `infra/keycloak/realm-sga.json`, `infra/neo4j/seed/` et `infra/postgres/init/` reflètent les derniers ajouts.
3. **Publication sur Git :**
   ```bash
   git add . && git commit -m "feat(phase-X): validation et tests" && git push origin main
   ```

### Guide de Lancement & Benchmark sur la Station GPU (Binôme — RTX 5070)

Pour récupérer la dernière phase validée et exécuter l'ensemble du projet (dont les benchmarks Phase 6 et la stack complète Phase 8/9) sur la station du binôme :

```bash
# 1. Récupérer le code validé depuis GitHub
git clone https://github.com/rabahikenzo4-png/pfe-copilot-sga.git
cd pfe-copilot-sga
git pull origin main
cp .env.example .env

# 2. Charger les modèles LLM locaux en VRAM (RTX 5070 - 12 Go)
ollama pull qwen2.5-coder:7b-instruct-q4_K_M
ollama pull nomic-embed-text
ollama ps  # Vérifier l'exécution 100% GPU

# 3. Démarrer l'infrastructure Docker complète (inclut midPoint)
docker compose -f infra/docker-compose.yml --profile full up -d --build

# 4. Peupler PostgreSQL avec les données synthétiques (50 000 clients / 600 000 lignes)
cd backend
uv sync
uv run python -m sga.synthetic.generate --seed 42 --n 50000

# 5. Lancer les tests unitaires, d'intégration et le benchmark Phase 6
uv run pytest
uv run pytest tests/eval/ -v -s

# 6. Lancer les tests End-to-End Frontend (Playwright)
cd ../frontend
pnpm install
pnpm e2e
```