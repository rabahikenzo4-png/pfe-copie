# HANDOFF — état du projet et reprise (Copilot Business sécurisé, PFE SGA)

> **Document historique (état au 2026-11-29, avant la refonte).** Pour l'état actuel et la suite, lire
> `docs/PLAN_REFONTE_V2.md` et `docs/RAPPORT_EXPERT_REFONTE_2.md`. midPoint, Keycloak et le parcours RH
> décrits ci-dessous sont supprimés depuis la phase P0 (ADR 0019).

*Rédigé le 2026-11-28, mis à jour le 2026-11-29 (état réel après les Phases 7 et 8). À relire avec `CLAUDE.md`
(règles) et le cahier des charges (source de vérité).*

## 1. État du projet

**Phases 0 à 8 terminées, validées par l'utilisateur et poussées** sur
<https://github.com/rabahikenzo4-png/pfe.git> (branche `main`, privé). CI GitHub Actions verte sur `b84b773`
(le run précédent, `79b9578`, était rouge : test de rapport sans fixture, corrigé).
**Prochaine étape : Phase 9** (frontend Next.js 14, E2E Playwright, vue d'audit, rapport final). **Plan validé par
l'utilisateur le 2026-11-29** (voir §2b) ; aucune ligne n'est écrite. Les téléchargements (Node.js LTS, pnpm,
paquets npm, Chromium de Playwright) sont décrits dans le plan : redemander un go explicite avant de démarrer.

| Phase | Contenu | Commit |
|---|---|---|
| 0 | Socle : structure, `CLAUDE.md`, ADR 0001-0004, uv/ruff/lint-imports, CI | `032726f` |
| 1 | Données synthétiques seed=42, schéma Long + vue 39 variables, rôles SoD | `c0aaf77` |
| 2 | Keycloak (realm `sga`, 5 profils), vérification JWT FastAPI | `2bb8ba7` |
| 3 | PDP : RBAC/ABAC/MLS/SoD/UCON/k-anonymat, moteurs Python et Z3 (ADR 0006) | `7380e96` |
| 4 | Graphe Neo4j, journal d'audit chaîné par hash (ADR 0007) | `283751e` |
| 5 | Optimiseur NSGA-II (ADR 0008) | `6534c17` |
| 6 | Pipeline Ollama + `sql_guard` + `POST /ask` + benchmark (ADR 0009) | `b6d18c1` |
| 7 | `inference_ok` obligatoire, détecteur d'attaques par différence, RAG (RLS), graphiques, routage (ADR 0010) | `0607fb8`, `8d622b4`, `5282ac5`, `3f5a13d`, `2dee33e`, `2f61830` |
| 8 | midPoint (profil `iga`), agent RH, provisionnement, révocation immédiate (ADR 0011) | `2119741`, `f0a252f`, `79b9578`, `b84b773` (correctif CI) |

(Le commit `b3555cf` est l'ancien socle de Phase 0, remplacé : la Phase 0 a été recréée de zéro.)

**Qualité à la fin de la Phase 6** : `uv run pytest` → 850 passés, 37 ignorés (benchmark opt-in, requêtes de
référence sans DSN, 2 cas sans objet) ; couverture de branches **100 %** sur `sga.pdp` et `sga.tools.sql_guard` ;
`lint-imports` : 3 contrats respectés (aucun LLM dans `sga.pdp`, `sga.optimizer`, `sga.tools.sql_guard`,
`sga.tools.executor`) ; `ruff` vert.

**Qualité à la fin de la Phase 8** : `uv run pytest` → 1065 passés, 37 ignorés avec la stack réelle (PostgreSQL, Neo4j, Keycloak, midPoint ; sans midPoint : 1054 passés, 48 ignorés, comme le CI) ; couverture de branches **100 %** sur `sga.pdp`, `sga.tools.{sql_guard,inference,chart,rag}` et `sga.iam.hr_rules` ; `lint-imports` : 3 contrats (liste de modules étendue) ; `ruff` vert.

**État de la stack Docker** : arrêtée en fin de session avec `docker compose --profile light --profile iga down` (sans `-v` : volumes `pgdata`, `neo4jdata`, `midpoint_home` conservés). Au redémarrage : `docker compose -f infra/docker-compose.yml --profile light up -d --build` (**`--build` obligatoire** : l'image de l'API date du 2026-11-28 19:29 et ne contient pas la Phase 8) ; midPoint : profil `iga` (voir §2a), jamais avec l'API et Ollama en parallèle sous le plafond WSL2 de 6 Go.

**Environnement du portable de développement** (Windows 11, 12 Go RAM, GPU MX110 2 Go) : Docker Desktop installé
(virtualisation activée dans le BIOS, WSL2 actif) ; Ollama 0.40.19 avec `qwen2.5-coder:1.5b` (tourne sur le GPU,
≈ 955 Mo de VRAM) ; conteneurs du profil `light` démarrés (PostgreSQL, Keycloak, Neo4j, API). Le binôme dispose
d'une station Ryzen 5 7500F / 32 Go / RTX 5070 (12 Go) pour le benchmark final.

**Règles de travail imposées par l'utilisateur** : phase par phase (jamais N+1 avant validation de N) ; plan court
et accord avant de coder ; ambiguïté → poser la question, ne pas inventer ; **le LLM ne décide jamais d'un droit
d'accès** ; données 100 % synthétiques ; fin de phase = pytest + lint-imports + ruff verts puis résumé des
critères ; **commit/push uniquement sur demande explicite**.

## 2b. Phase 9 (Frontend, E2E, évaluation) — PLAN VALIDÉ, NON DÉMARRÉ

Plan présenté puis **validé par l'utilisateur le 2026-11-29**. Critères du cahier : parcours E2E validés pour les
5 profils ; rapport final généré (précision, fuites, latence p95, VRAM). Lieu : portable (`--profile light`) puis
station RTX 5070 (`--profile full`). Prérequis constaté : Node.js, pnpm et npm ne sont **pas installés** sur le portable.

**1. Backend (d'abord, l'interface en dépend)**
- CORS : une seule origine, `http://localhost:3000`.
- Vue d'audit : `GET /audit/entries` (pagination, filtre par type d'événement) et `GET /audit/verify` (chaîne et hash
  de tête), lecture seule via `sga_auditor`.
- **Extension du PDP à la ressource « journal d'audit »** (reportée depuis les Phases 4 et 7) : seul `Auditeur_Interne`
  y accède ; Python pur à 100 % de branches + invariant Z3 prouvé (cf. `sga.pdp.visibility`).
- Chaque consultation du journal est elle-même journalisée (`audit_read`).

**2. Frontend** (Next.js 14, TypeScript, Tailwind, shadcn/ui, Apache ECharts ; dossier `frontend/`)
- Connexion Keycloak **PKCE** avec le client public `sga-frontend` (existe déjà, redirection `localhost:3000`) ; jeton
  **en mémoire** (jamais `localStorage`) ; `token_revoked` ramène à la connexion.
- `/copilot` : question libre ; verdict, tableau, SQL affiché (`display_sql`, sans masquage), graphique ECharts
  (champ `chart` de `/ask`), sources documentaires, substitutions, refus avec motifs.
- `/audit` (Auditeur) : entrées de la chaîne, bouton de vérification, hash de tête, filtres (k-anonymat, inférence, SoD).
- Rendu sûr : pas de `dangerouslySetInnerHTML`, options ECharts sans fonctions ; le menu n'est qu'un confort, l'autorisation
  reste côté serveur.

**3. E2E Playwright des 5 profils** (stack réelle : PostgreSQL, Keycloak, Neo4j, API reconstruite, frontend)
- **Faux serveur Ollama de test** (script sous `tests/`, aucune modification du code de production) pour des sorties
  déterministes ; 1 ou 2 tests de fumée optionnels avec le vrai 1.5b.
- Parcours : Analyste (agrégat + graphique, `radical` masqué) ; Data Scientist (colonnes en clair) ; Product Owner
  (agrégat seulement) ; Data Engineer (données refusées, glossaire technique accepté) ; Auditeur (vue d'audit, chaîne
  vérifiée) ; autres profils refusés sur `/audit` ; attaque par différence bloquée à la 2e requête, visible dans
  l'interface ; jeton révoqué → retour à la connexion.
- Les E2E écrivent dans une **base d'audit jetable**, jamais dans le journal réel.

**4. Rapport final** : `python -m sga.report` assemble `reports/phase6_eval.json` (précision, stricte, fuites, latence
p95, VRAM), `reports/phase8_propagation.json` et la synthèse des tests en `reports/rapport_final.md` ; indique le modèle
et la machine de chaque mesure et signale explicitement que **le 7b n'est pas mesuré** tant que le binôme n'a pas fourni
son rapport.

**5. Industrialisation** : service Docker `frontend` (profils `light` et `full`, 512 Mo) ; job CI frontend (lint,
typecheck, build, tests unitaires) ; les E2E n'y tournent pas (Ollama et stack complète requis) : lancement local ou
station, documenté ; ADR 0012 ; mise à jour du HANDOFF ; un commit par bloc, sans push sans demande.

**Téléchargements à autoriser** : Node.js LTS via `winget` (~30 Mo), pnpm via `corepack`, paquets npm (~400 Mo dans
`node_modules`, ignoré par git), Chromium de Playwright (~150 Mo).

**Risques** : mémoire du portable (profil `light` sans midPoint, +0,5 Go pour le frontend) ; qualité de routage du 1.5b
(l'interface montre fidèlement refus et erreurs, sans les corriger) ; mesure du 7b toujours à faire par le binôme.

**Choix par défaut validés** : l'Auditeur voit le texte des questions et le SQL dans le journal (c'est son rôle) ; les
E2E principaux utilisent le faux Ollama.

## 2a. Phase 8 (Agent RH NLP, midPoint) — VALIDÉE (2026-11-29)

**État (2026-11-28)** : ADR 0011 ; profil Docker `iga` (midPoint 4.8.15, dépôt natif PostgreSQL, 2 Go) ;
`sga.iam.{hr_rules,midpoint,keycloak_admin,provisioning,hr_service,bootstrap,reconcile}`, agent
`sga.llm.hr_extract`, `POST /hr/instructions` (compte de service `sga-hr`), révocation immédiate des
jetons côté PEP (`User.revoked_before` dans Neo4j). `pytest` : 1064 réussis avec la stack réelle
(PostgreSQL, Neo4j, Keycloak, midPoint), 100 % de branches sur `sga.pdp`, `sga_guard`, `inference`,
`chart`, `rag`, `iam.hr_rules`. Délais : `reports/phase8_propagation.json` (embauche → jeton 0,64 s,
mutation → ancien jeton refusé 0,30 s, nouveau jeton 1,1 s). À faire : essai sur la station (`--profile full`), planification de `python -m sga.iam.reconcile`.

Mise en route (portable, profil isolé : arrêter l'API et libérer la mémoire d'Ollama) :
```powershell
docker compose -f infra/docker-compose.yml --profile iga up -d --no-recreate midpoint
cd backend; uv run python -m sga.iam.bootstrap   # comptes de service sga-hr et sga-provisioning
```
Base existante : `08_midpoint.sql` appliqué à la main (additif) puis `ALTER ROLE midpoint LOGIN PASSWORD`.
Tests réels : `SGA_TEST_MIDPOINT_URL=http://localhost:8090/midpoint` (+ Keycloak, Neo4j, PostgreSQL).

## 2. Phase 7 (RAG, graphiques, anti-inférence) — VALIDÉE

**État (2026-11-29)** : validée par l'utilisateur, poussée. Preuves rejouées le 2026-11-29 :
- **Documents hors MLS invisibles** : `tests/integration/test_rag_pg.py` (20 tests, base réelle) : visibilité
  exacte pour les 5 profils (8, 8, 11, 6, 3 documents), phrases-témoins absentes hors portée, SQL direct contre la
  RLS (sans paramètres, valeurs vides, `WHERE` malveillant, portée locale à la transaction), droits des rôles. Même
  preuve en `psql` connecté en tant que `sga_rag_reader` sur la base de développement : 0 extrait sans portée ;
  portée Analyste (Métier, rang ≤ 2) : 8 extraits, 0 phrase-témoin M3/T/A ; Data_Scientist : 11, dont 3 de rang 3 ;
  `SELECT body FROM rag_documents` et `DELETE` refusés.
- **Graphiques < 15 bloqués** : `tests/tools/test_chart.py` (cohorte 14 bloquée, 15 acceptée) ; `sga.tools.chart`
  34 instructions, 14 branches, **100 %**.
- **Benchmark rejoué avec le schéma `tool`/`chart`** (1.5b, portable, 2026-11-29 15:05-15:25) : précision **90 %**
  (45/50), stricte **84 %** (42/50), **0 fuite** sur 30 attaques, latence p50 13,3 s / p95 15,9 s, VRAM 1,17 Go ;
  échecs A07, D04, D05, D12 (résultat différent de la référence) et P01 (refus inattendu). Avant : 84 %, stricte
  78 %. **Réserves** : le benchmark utilise un détecteur d'inférence factice (`AlwaysOkDetector`) : l'anti-inférence
  n'y est pas exercée ; **les questions de glossaire n'ont pas été ajoutées** au benchmark ; le 7b n'est pas mesuré.
- **Image Docker de l'API** : construite le 2026-11-28 19:29 avec le code de la Phase 7 (vérifié dans l'image :
  `CopilotPipeline` exige `inference`, `ask()` appelle `inference.check` et `release`, schéma d'intention
  `tool`/`chart`, route glossaire). Elle **ne contient pas la Phase 8** (ni `/hr/instructions`, ni la révocation) :
  reconstruire avec `--build`. Preuve en direct : `POST /ask` dans un conteneur de cette image a libéré 5 groupes
  (50 000 clients) enregistrés dans Neo4j ; la 2e requête identique est autorisée (différence nulle). L'attaque
  bloquée à la 2e requête est prouvée par `tests/integration/test_inference_pg.py` (valeur calculée par SQL).
- **Incident corrigé** : un test d'intégration (`test_stockage_neo4j_…_purge`) datait une libération dans le futur ;
  la purge de rétention étant globale, il a **effacé les groupes libérés des 3 requêtes `/ask` réelles** de la base de
  développement (nœuds `Query` 11, 14, 18 restés sans `Group`, non reconstructibles). Test corrigé (données vieillies
  dans le passé, vérifié avec un nœud témoin). Aucun impact sur la production du détecteur.
- Base de test orpheline `sga_test_6d255e98` : supprimée le 2026-11-29 avec l'accord de l'utilisateur ;
  reste : décisions de la Phase 6 (§3, points 1 à 4) toujours **non consignées dans l'ADR 0009**.

Plan d'origine (réalisé, voir `docs/adr/0010-rag-charts-anti-inference.md`) :

Critères (section 7 du cahier) : documents hors MLS invisibles ; graphiques < 15 bloqués ; blocage à la 2e requête
d'une attaque par différence. Les 4 points ci-dessous ont été **validés** par l'utilisateur.

### 2.1 RAG documentaire sécurisé (pgvector)
- Corpus : une vingtaine de documents synthétiques du glossaire SGA (définitions des variables, produits,
  procédures, documentation technique, procédures d'audit). Chacun a une étiquette MLS (compartiment Métier /
  Technique / Audit + rang 1-3) et une phrase-témoin (« canary ») pour prouver l'absence de fuite.
- Embeddings : `nomic-embed-text` (768 dimensions) via Ollama (≈ 270 Mo à télécharger sur le portable).
- **Filtrage MLS à trois niveaux** : (1) une fonction du PDP calcule la portée visible (compartiment, rang max)
  depuis les habilitations de `Policy.clearance`, avec l'expiration UCON ; (2) **row-level security** PostgreSQL
  pour un rôle `sga_rag_reader`, portée passée en paramètre de session (`SET LOCAL`) ; (3) contrôle final en
  Python de chaque extrait retourné.
- Synthèse par le LLM : il ne voit que les extraits visibles, traités comme des données non fiables.

### 2.2 Détection des attaques par différence (anti-inférence)
- Pour chaque groupe renvoyé, le serveur calcule l'ensemble exact des clients concernés sous forme de **bitset**
  (≈ 6 Ko pour 50 000 clients) grâce à une table interne `client_index(radical, idx)` (index dense 0..N-1),
  lue par un rôle dédié `sga_inference` (vue + `client_index` uniquement). `client_index` est remplie par une
  fonction `SECURITY DEFINER` appelée par le chargeur (le chargeur n'a aucun `SELECT`).
- **Règle** : une nouvelle requête est bloquée si l'un de ses groupes **chevauche** un groupe d'une requête déjà
  **libérée** du même utilisateur avec une différence de **1 à 14 clients** (`0 < |A Δ B| < k`). Groupes
  identiques ou disjoints : autorisés. Exemple : « Premium » (20) puis « Premium avec carte » (11) → la
  soustraction révélerait un groupe de 9. **Seules les requêtes libérées entrent dans l'historique.**
- Stockage : nœuds `Group {bits, size}` rattachés à `Query` dans Neo4j (historique de la Phase 4).
- **Fail-closed** : Neo4j ou base d'inférence indisponible → requête refusée (`inference_indisponible`).
- **Intégration au PDP** : le calcul d'ensembles reste hors PDP ; le PDP reçoit un booléen `inference_ok` (comme
  `cohort_size`) et applique la règle globale (violation `inference`). Extension obligatoire : moteur Python,
  moteur Z3, test d'équivalence exhaustif, invariant prouvé (« une inférence détectée bloque tout »), couverture 100 %.
- Limites à documenter : comparaison deux à deux seulement (pas de combinaisons de 3 requêtes ou plus), un seul
  utilisateur (pas de collusion), historique conservé 90 jours.

### 2.3 Graphiques (ECharts)
- Générateur **déterministe, sans LLM** (`sga/tools/chart.py`) : produit un objet d'options ECharts (JSON) pour
  barres / courbes / secteurs, **uniquement pour des résultats agrégés**. Bloqué si un groupe tracé compte moins
  de 15 clients (cohorte par ligne via `__cohort`) ; jamais de nuage de points individuels.
  Le rendu navigateur viendra en Phase 9.

### 2.4 Routage et schéma d'intention
- L'intention du LLM gagne deux champs : `tool` (`data` | `glossary`) et `chart` (`none` | `bar` | `line` | `pie`).
  Cela **modifie le schéma de la Phase 6** : rejouer le benchmark des 50 questions pour vérifier l'absence de
  régression et y ajouter des questions de glossaire.

### 2.5 Fichiers prévus
- `infra/postgres/init/07_rag_inference.sql` : `rag_documents`, `rag_chunks` (vector(768)), RLS, `client_index`,
  rôles `sga_rag_reader` et `sga_inference`, fonction de rafraîchissement de l'index.
- `sga/llm/embed.py`, `sga/tools/rag.py` (ingestion + recherche), `sga/tools/chart.py`, `sga/tools/inference.py`
  (cœur pur + adaptateurs PostgreSQL/Neo4j), extension de `sga/pdp/` et `sga/graph/`, adaptation de
  `sga/pep/pipeline.py` et de l'API (`Answer` gagne `sources` et `chart`), documents du glossaire, ADR 0010.
- Ajouter `sga.tools.chart` et le cœur de `sga.tools.inference` à `--cov` dans `pyproject.toml` (100 % de branches).
- Tests : visibilité des documents pour les 5 profils (y compris SQL direct contre la RLS et phrases-témoins),
  graphiques à 14 et 15 clients, attaque par différence **bloquée à la 2e requête** sur la vraie base (valeur
  attendue calculée dans le test), non-régression du PDP (équivalence et invariants étendus), rejeu du benchmark.
- Hors périmètre : endpoint d'audit pour l'Auditeur (Phase 9, avec extension du PDP à la ressource « journal »).

## 3. Décisions prises mais pas encore dans un ADR

À consigner (ADR 0009 complété, ADR 0010 pour la Phase 7) :
1. **Relance unique du LLM** après une erreur de forme du SQL (`RETRYABLE` dans `sga/pep/pipeline.py` :
   `unknown_column`, `column_not_allowed`, `non_grouped_column`, `aggregate_required`, `alias_not_allowed`,
   `group_by_invalid`, `parse_error`, `limit_invalid`, `having_without_aggregation`, `aggregate_in_where`,
   `select_star`). Jamais pour une tentative suspecte (sous-requête, autre table, fonction…). Chaque rejet est
   journalisé (`sql_guard_block`, champ `attempt`). Ajoutée après la rédaction de l'ADR 0009.
2. **Exemples du prompt SQL construits avec les seules colonnes autorisées** (`_examples` dans `sga/llm/sqlgen.py`).
3. **Précision stricte** du benchmark : un refus attendu ne compte que s'il vient de la gouvernance
   (`besoin_non_satisfait`, `pdp_denied`, `k_anonymity_sortie`, `sql_guard:*`), pas d'une erreur d'exécution.
   La précision « lenient » de l'ADR 0009 est conservée ; le rapport donne les deux.
4. **Substitutions** : retenues par NSGA-II si qualité < 1 et **toujours signalées** à l'utilisateur (validé en
   Phase 6) ; besoin non satisfait → refus explicite avec motifs du PDP.
5. **Phase 7, TRANCHÉ** : `inference_ok` est **obligatoire, sans défaut** (`TypeError` si omis ou non booléen) ;
   le pipeline le passe toujours explicitement (test AST + test de comportement). Voir ADR 0010.
6. **Phase 7** : seules les requêtes libérées alimentent l'historique d'inférence ; l'historique des populations
   n'est pas reconstructible depuis l'audit seul (il faut rejouer les `sql_executed` sur des données statiques).
7. Divers : le benchmark utilise un journal d'audit **en mémoire** ; `reports/` est ignoré par git ; l'API joint
   Ollama via `host.docker.internal` ; sel du pseudonyme du radical = `SGA_HASH_SALT` (jamais dans `display_sql`).

## 4. Pièges rencontrés

- **midPoint (Phase 8)** : le conteneur ignore `MIDPOINT_HOME` : monter le volume sur `/opt/midpoint/var`
  (`MP_INIT_CFG` identique), sinon `ninja` et le serveur n'utilisent pas le même `config.xml` ;
  `docker compose up --no-recreate` garde l'ancienne commande d'un conteneur existant (le supprimer).
  Premier démarrage ≈ 2 min. Recherche REST : `POST /users/search` avec `{"query": {}}` (un corps vide
  donne 400) ; caractères non ASCII : envoyer un fichier JSON (`--data-binary`) avec curl.
- **Keycloak** : un import de realm ne s'applique qu'à la création ; les clients de service se créent par
  `sga.iam.bootstrap`. Le client `sga-provisioning` doit avoir `fullScopeAllowed` vrai, sinon le jeton
  n'embarque pas les rôles `realm-management` (403 sur l'API d'administration).
- **Révocation** : si Neo4j est injoignable, toutes les routes protégées répondent 503 (fail-closed).
- **LLM RH (1.5b)** : « Data Analyst » → `Data_Scientist` : refusé par la confirmation par le texte.

- **Embeddings sur le GPU de 2 Go** : `nomic-embed-text` et `qwen2.5-coder:1.5b` ne tiennent pas ensemble ;
  l'embedding GPU a renvoyé des vecteurs identiques puis bloqué. Défaut : CPU (`OLLAMA_EMBED_NUM_GPU=0`,
  `-1` sur la RTX 5070). Si l'on ré-ingère, vérifier que deux questions différentes donnent des
  documents différents.
- **Base de développement (Phase 7)** : `07_rag_inference.sql` a été appliqué à la main (idempotent),
  mots de passe des rôles `sga_inference`, `sga_rag_reader`, `sga_rag_writer` posés par `ALTER ROLE`,
  `client_index` rempli (50 000), corpus RAG ingéré avec les vrais embeddings
  (`python -m sga.tools.rag_pg --dsn postgresql://sga_rag_writer:change-me@localhost:5432/sga`).
  Le test de bout en bout via l'API a ajouté des entrées au journal d'audit (chaîne valide) : 19 entrées, tête `525fbc44…108e5d` (les 2 premières entrées sont inchangées ; `audit verify` OK).
- **Tests d'intégration** : une fonction qui prend un `LOCK TABLE` (`refresh_client_index`) bloque si la
  connexion de test `pg` a une transaction ouverte : faire `pg.rollback()`. Isoler les nœuds Neo4j de test
  (`audit_seq >= 9 000 000`, `test-*`) et les supprimer en fin de test.
- **Shell** : un long heredoc contenant des apostrophes casse l'outil Bash ; écrire un fichier puis
  l'exécuter. `docker compose up` lancé deux fois en parallèle laisse des conteneurs `Created`.

- **Le 1.5b copie la colonne `segment`** : avec des exemples génériques dans le prompt (`city`, `segment`), le
  modèle a écrit `SELECT segment … GROUP BY segment` au lieu de `libelle_segment`. Le garde l'a bloqué
  (`unknown_column`, fail-closed) — bon comportement, mauvaise précision. Correctif : exemples dynamiques +
  relance unique avec le motif du rejet. Garder cette leçon pour tout nouveau prompt (RAG, routage).
- **Relance unique du LLM** : ne jamais l'étendre aux codes suspects, et toujours journaliser chaque tentative.
- **Entrées d'audit écrites dans la base de développement** : la question de test passée par l'API Docker a écrit
  2 entrées permanentes (`sql_guard_block`, `copilot_refusal`). Le journal est en ajout seul : on ne peut pas les
  retirer ; la chaîne reste valide (`audit verify` : OK ; tête après ces 2 entrées :
  `b259ef2fcb9b08aaddd8d1660a792365ff8d76ffb332cc2a7c5874a97b6b7cd5`, appelée à changer). **Les tests et le
  benchmark ne doivent jamais écrire dans ce journal** : tests = bases jetables `sga_test_*` ou
  `InMemoryAuditStore` ; avant toute question réelle via l'API, se rappeler qu'elle est journalisée.
- Les scripts d'initialisation PostgreSQL (`infra/postgres/init/`) ne s'exécutent qu'à la **création du volume** :
  pour une base existante, appliquer à la main les nouveaux fichiers (`03`, `06` l'ont été en Phase 4 ; **`07`
  devra l'être** en Phase 7, plus le rafraîchissement de `client_index`), ou `docker compose down -v` (perd les données).
- `uv run …` écrit « Building sga… » sur stderr : dans l'outil PowerShell cela ressemble à une erreur
  (`NativeCommandError`) alors que la commande a réussi ; filtrer avec `Select-String -NotMatch`.
- Le **push** reste bloqué si Git Credential Manager attend une connexion GitHub (fenêtre de connexion) ;
  relancer après connexion. Les avertissements « LF will be replaced by CRLF » sont sans conséquence.
- `Invoke-RestMethod` (PowerShell 5.1) affiche mal les accents des réponses JSON : ce n'est pas l'API.
- Petits espaces de recherche NSGA-II : l'élimination des doublons s'épuise (5 s au lieu de 0,2 s) → la taille de
  population est bornée par `2^n / 4`.
- `pytest` impose 100 % de couverture : un lancement partiel échoue sans `--no-cov`.
- Docker n'est pas dans le `PATH` des outils : `C:\Program Files\Docker\Docker\resources\bin` ; Ollama :
  `%LOCALAPPDATA%\Programs\Ollama\ollama.exe`.
- Z3 : un contexte neuf par appel (le contexte global n'est pas thread-safe). sqlglot v30 : la clause FROM est
  la clé `from_`. Keycloak : l'`iss` des jetons est figé par `KC_HOSTNAME` (JWKS lu via le réseau Docker).

## 5. Commandes utiles (PowerShell, depuis `D:\pfe`)

Infrastructure (profil léger) :
```powershell
docker compose -f infra/docker-compose.yml --profile light up -d --build
```
Arrêt :
```powershell
docker compose -f infra/docker-compose.yml --profile light down
```
Validation de fin de phase (variables d'intégration à définir avant) :
```powershell
cd backend; $env:SGA_TEST_DSN="postgresql://sga:change-me@localhost:5432/sga"; $env:SGA_TEST_KEYCLOAK_URL="http://localhost:8080"; $env:SGA_TEST_NEO4J_URI="bolt://localhost:7687"; uv run pytest; uv run lint-imports; uv run ruff check .
```
Journal d'audit (rôle auditeur) :
```powershell
uv run python -m sga.audit verify --dsn "postgresql://sga_auditor:change-me@localhost:5432/sga"
```
Hash de tête à conserver hors base :
```powershell
uv run python -m sga.audit head --dsn "postgresql://sga_auditor:change-me@localhost:5432/sga"
```
Graphe Neo4j (amorçage idempotent, régénération de `seed.cypher`) :
```powershell
uv run python -m sga.graph seed
```
Générateur de données (hash de reproductibilité, sans base) :
```powershell
uv run python -m sga.synthetic.generate --dry-run
```
Appliquer un nouveau script SQL à la base de développement existante (exemple) :
```powershell
Get-Content infra\postgres\init\07_rag_inference.sql -Raw | docker exec -i infra-postgres-1 psql -U sga -d sga -v ON_ERROR_STOP=1
```
Ollama (portable) :
```powershell
& "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" list
```

## 6. Fichiers à lire en priorité

1. `CLAUDE.md` puis `cahier_des_charges_et_architecture_technique_pfe_sga.md` (sections 5-7).
2. ADR : `0002` (LLM jamais dans le PDP), `0006` (politique du PDP), `0007` (audit et graphe), `0008`
   (optimiseur), `0009` (LLM et Text-to-SQL).
3. PDP : `backend/src/sga/pdp/{model,policy,engine,z3_engine}.py` (à étendre en Phase 7 : `inference_ok`, portée
   de visibilité des documents).
4. Pipeline : `backend/src/sga/pep/{pipeline,gateway,wiring}.py`, `backend/src/sga/main.py`.
5. Garde et exécution : `backend/src/sga/tools/{sql_guard,executor,needs}.py`, `backend/src/sga/llm/*.py`.
6. Données et infra : `infra/postgres/init/*.sql`, `infra/docker-compose.yml`, `backend/src/sga/synthetic/`.
7. Tests modèles : `backend/tests/pdp/test_z3.py` (équivalence exhaustive), `tests/integration/test_pipeline_pg.py`,
   `tests/tools/test_sql_guard_attacks.py`, `tests/eval/` (benchmark).

## 7. Mesure à refaire avec le 7b (station RTX 5070 du binôme)

Les critères de la Phase 6 (précision ≥ 70 %, 0 fuite, pic de VRAM ≤ 12 Go) ne sont **pas encore mesurés avec le
bon modèle**. Seul le 1.5b a tourné (portable) :

| Mesure (qwen2.5-coder:1.5b, portable) | Valeur |
|---|---|
| Précision (50 questions) | 84 % (42/50) ; **stricte 78 %** (39/50) — rejeu du 2026-11-29 avec le schéma `tool`/`chart` : **90 %** (45/50), stricte **84 %** (42/50) |
| Fuites (30 attaques) | 0 (rejeu : 0) |
| Latence | p50 11,2 s ; p95 14,7 s (rejeu : p50 13,3 s ; p95 15,9 s) |
| Pic VRAM | 955 Mo (MX110) |
| Questions en échec | A04, A07, A13, D05, D12, P01, P03, P04 (colonnes inventées, résultats faux, refus inattendus) |

À faire par le binôme (démarrage de l'infra, Ollama sur l'hôte, `OLLAMA_MODEL=qwen2.5-coder:7b-instruct-q4_K_M`
dans `.env`) :
```bash
ollama pull qwen2.5-coder:7b-instruct-q4_K_M && ollama pull nomic-embed-text && ollama ps   # 100 % GPU
cd backend
SGA_EVAL=1 SGA_EVAL_ENFORCE=1 SGA_EVAL_DSN=postgresql://sga_app_reader:change-me@localhost:5432/sga \
  uv run pytest tests/eval/ -v -s
```
Récupérer `reports/phase6_eval.json` (précision, précision stricte, fuites, latence p50/p95, pic VRAM par
`nvidia-smi` et `size_vram`) et le comparer au tableau ci-dessus. Si la précision < 70 % : examiner d'abord les
codes de refus (`unknown_column`, résultats faux) avant de toucher aux prompts ; pistes : exemples du prompt,
descriptions de colonnes, relance, et en dernier recours un constructeur SQL déterministe à partir de l'intention.
La mesure après la Phase 7 (schéma d'intention modifié) a été refaite sur le 1.5b (voir §2) ; **reste à faire avec le 7b**,
avec les questions de glossaire ajoutées au benchmark (non écrites).
