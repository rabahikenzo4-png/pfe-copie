# ADR 0010 — RAG sécurisé, graphiques et anti-inférence (Phase 7)

**Statut :** accepté (Phase 7) ; partiellement remplacé par les ADR 0013, 0015, 0016, 0018 (refonte). Le détecteur, le RAG et `sql_guard` décrits ici sont supprimés depuis P6.8 ; seul le code pur de la règle `0 < |A Δ B| < k` subsiste (`sga.securite.groupes`). Cette version consigne les décisions déjà appliquées dans le code
(`inference_ok`, détecteur d'inférence, RAG, graphiques, routage).

## Décision 1 — `inference_ok` : obligatoire, jamais de valeur par défaut

Le PDP reçoit le verdict du détecteur d'attaques par différence sous forme d'un booléen
`DecisionRequest.inference_ok` (le calcul des ensembles de clients reste hors PDP, comme `cohort_size`).

- **Le champ n'a aucune valeur par défaut.** Une valeur par défaut à `True` aurait été fail-open : un
  appelant qui oublie le paramètre contournerait silencieusement l'anti-inférence. Désormais, l'omettre
  lève un `TypeError` à la construction.
- **Seuls `True` et `False` sont acceptés** (`TypeError` sinon) : `None`, `0`, `1`, `""` sont refusés
  plutôt que interprétés. `False` signifie « inférence détectée **ou** détecteur indisponible ».
- **Règle globale du PDP** : `inference_ok = False` ajoute la violation `inference` et refuse toutes les
  colonnes, comme `ucon` et `k_anonymity`. Implémentée dans le moteur Python et dans Z3 ; le test
  d'équivalence exhaustif couvre désormais `inference_ok` (360 contextes) et `verify_invariants` prouve
  `inference_bloque_tout` (9 invariants).
- **Audit** : `inference_ok` figure dans le champ `request` de chaque entrée `pdp_decision`.
- **Appelants** (tous explicites) :
  - le pipeline (`sga.pep.pipeline`) obtient la valeur du verdict du détecteur (`InferenceDetector.check`, voir Décision 2) ;
    la sonde de refus pour besoins non satisfaits utilise `True` (provisoire, comme la cohorte) ;
  - l'optimiseur utilise `True` : sonde optimiste, l'inférence dépendant du résultat réel (groupes exacts)
    que seul le serveur connaît ; la décision finale reste celle du PDP via la passerelle.
- **Garanties testées** (`tests/test_inference_explicit.py`) : omission → `TypeError` ; valeur non
  booléenne → `TypeError` ; un test AST impose que chaque `DecisionRequest(...)` de `src/` passe
  `inference_ok` ; le pipeline transmet toujours un booléen explicite au PDP et applique un verdict `False` (code `inference_bloquee`)
  (aucune exécution). Le helper de test `req(...)` garde `inference_ok=True` par
  commodité : ce défaut n'existe que dans les tests.


## Décision 2 — Détecteur d'attaques par différence (`sga.tools.inference`)

- **Règle** : une requête est bloquée si l'un de ses groupes A et un groupe B d'une requête déjà
  **libérée** du même utilisateur vérifient `0 < |A Δ B| < k` (k = 15). Groupes identiques ou
  disjoints : autorisés. Exemple testé : « Premium » (20) puis « Premium avec carte » (11) → la
  soustraction révélerait 9 clients. Seules les requêtes libérées entrent dans l'historique ; une
  requête refusée n'y entre jamais (`release` lève sur un verdict non `ok`).
- **Représentation** : un groupe est un ensemble exact de clients, en **bitset** (entier Python, bit i =
  client de rang `client_index.idx`). Prune exacte par taille (`|A Δ B| ≥ ||A| − |B||`).
- **Génération des groupes** : `GuardedSql.groups_sql`, produit par `sql_guard` (jamais par le LLM) à
  partir du même WHERE / GROUP BY / HAVING que la requête validée, sur la vue jointe 1-1 à
  `client_index`. Requête non agrégée : un seul groupe (clients filtrés). ORDER BY et LIMIT sont
  ignorés (sur-ensemble prudent : au pire un faux blocage, jamais un faux passage).
- **PostgreSQL** : `07_rag_inference.sql` (idempotent) crée `client_index(radical, idx)`, la fonction
  `refresh_client_index()` (SECURITY DEFINER, `EXECUTE` seulement pour `sga_loader`, qui n'a aucun
  `SELECT`) et le rôle `sga_inference` (vue + `client_index` uniquement, rien sur `dim_clients`,
  `fact_flux_mensuels` ni `audit_log`). Les rangs déjà attribués ne changent jamais : les bitsets
  stockés restent valides. Le rôle est créé dès `03_roles.sql` (05 s'exécute avant 07). Le chargeur
  appelle `refresh_client_index()` après chaque chargement.
- **Neo4j** : `(:User)-[:ISSUED]->(:Query {audit_seq})-[:RELEASED]->(:Group {ord, bits, size,
  released_at})`. Rétention 90 jours (purge à chaque écriture). Contrairement à l'historique des
  décisions, ces nœuds ne sont **pas reconstructibles depuis le journal d'audit seul** (il faudrait
  rejouer les `sql_executed` sur des données statiques).
- **Fail-closed** : toute erreur de PostgreSQL ou de Neo4j pendant `check` donne `ok=False`,
  raison `unavailable`, code de réponse `inference_indisponible`. Si l'enregistrement de l'historique
  échoue après exécution, **aucune donnée n'est retournée** (code `inference_indisponible`).
- **Pipeline** : le détecteur est un argument **obligatoire** de `CopilotPipeline` (plus de point
  d'insertion provisoire ni de `True` implicite). Codes : `inference_bloquee` (différence),
  `inference_indisponible`. Événement d'audit `inference_block` (raison, `diff`, entrée en conflit,
  jamais de bitset). Le marqueur `xfail` provisoire est remplacé par
  `test_le_cablage_de_production_construit_le_vrai_detecteur`.

### Limites
Comparaison deux à deux seulement (pas de combinaisons de 3 requêtes ou plus) ; un seul utilisateur à
la fois (pas de collusion) ; fenêtre de 90 jours ; pas de verrou entre `check` et `release` (deux
requêtes simultanées du même utilisateur peuvent se croiser) ; jeux de données statiques supposés
(l'index et les bitsets n'ont de sens que pour une population stable).

### Vérification
Cœur à 100 % de branches (`--cov=sga.tools.inference`) ; tests d'intégration sur PostgreSQL et Neo4j
réels (`tests/integration/test_inference_pg.py`) : groupes exacts comparés à une requête indépendante,
droits des rôles, attaque bloquée à la **2e requête** avec `|A Δ B|` égal à la valeur calculée par SQL,
rétention, pannes de PostgreSQL et de Neo4j.


## Décision 3 — RAG documentaire sécurisé (pgvector, row-level security)

- **Corpus** : 20 documents synthétiques (`sga.tools.rag_corpus`), étiquetés par compartiment
  (Métier / Technique / Audit) et rang (1-3), chacun avec une phrase-témoin `CANARY-…`. Découpage en
  extraits d'au plus 500 caractères (`chunk_text`), vecteurs `vector(768)` dans `rag_chunks`
  (compartiment et rang dénormalisés sur chaque extrait). Ingestion idempotente :
  `python -m sga.tools.rag_pg --dsn <sga_rag_writer>`. Pas d'index ANN : corpus minuscule, balayage
  exact (un index HNSW filtré par RLS perdrait des résultats).
- **Filtrage MLS à trois niveaux**, chacun suffisant à lui seul pour un contre-test :
  1. **PDP** : `sga.pdp.document_scope(identity, now, policy)` → `DocScope(compartiment, rang max)`
     depuis `Policy.clearance` (pas depuis le jeton) ; `None` si accès expiré (UCON, borne incluse),
     direction non autorisée (ABAC) ou séparation des tâches (SoD). Sans portée : ni embedding ni
     requête SQL (`documents_non_autorises`). Portées : Analyste et Product Owner (Métier, 2), Data
     Scientist (Métier, 3), Data Engineer (Technique, 3), Auditeur (Audit, 3) → 8, 8, 11, 6 et 3
     documents visibles. Fonction pure sans LLM, dans le périmètre des 100 % de branches de `sga.pdp`.
  2. **Row-level security** : `rag_chunks` en `ENABLE` + `FORCE ROW LEVEL SECURITY`, politique
     `SELECT` pour `sga_rag_reader` sur `compartment = sga.rag_compartment` et
     `rank <= sga.rag_max_rank` (paramètres de session posés par `set_config(..., true)`, locaux à la
     transaction). Paramètres absents ou vides → **aucune ligne** (fail-closed). `sga_rag_reader` n'a
     aucun droit sur `rag_documents` ni d'écriture ; aucun autre rôle (`sga_app_reader`,
     `sga_inference`, Data Engineer, Auditeur) ne lit ces tables.
  3. **Contrôle final en Python** (`ensure_visible`) : tout extrait hors portée retourné par le
     stockage lève `RagLeak` ; le LLM ne reçoit rien, l'événement `rag_leak_blocked` est journalisé et
     la réponse est refusée (`rag_fuite_bloquee`).
- **Synthèse** : le LLM ne voit que des extraits visibles (`<extract source="…">`), traités comme des
  données non fiables (balise de fermeture neutralisée). Chaque recherche écrit un événement d'audit
  `rag_search` (identifiants des documents consultés, jamais leur contenu). Réponse : `sources` (id et
  titre) ; code `aucun_document` si rien n'est visible et pertinent.
- **Embeddings** : `nomic-embed-text` via Ollama (`sga.llm.embed`), préfixes de tâche
  `search_document:` / `search_query:`. **CPU par défaut** (`OLLAMA_EMBED_NUM_GPU=0`) : sur le
  portable (GPU de 2 Go), le modèle de langage et le modèle d'embedding ne tiennent pas ensemble en
  VRAM et l'embedding GPU renvoyait des vecteurs identiques ou bloquait (constaté : tous les
  documents ressortaient pour toute question). `-1` laisse Ollama choisir (station RTX 5070). Des
  vecteurs tous identiques pour des textes différents sont désormais refusés (`LlmError`).
- **Vérification** : `tests/integration/test_rag_pg.py` (base réelle) : visibilité exacte des 5 profils
  par la recherche complète, phrases-témoins absentes hors portée, SQL direct contre la RLS (sans
  paramètres, valeurs vides, clause `WHERE` malveillante, portée locale à la transaction), droits des
  rôles, pipeline complet avec LLM scripté. Test de bout en bout manuel : Analyste sans accès aux
  documents de rang 3, Data Scientist avec.

## Décision 4 — Graphiques ECharts déterministes (`sga.tools.chart`)

- Pas de LLM : `build_chart(kind, columns, rows, cohorts, k, aggregated)` produit un objet d'options
  ECharts (JSON) pour barres, courbes ou secteurs ; 1re colonne = libellés, colonnes numériques =
  séries. Le rendu navigateur viendra en Phase 9.
- **Bloqué** (`ChartBlocked`, code stable) si : résultat non agrégé (jamais de points individuels),
  cohorte d'une ligne manquante ou < 15, nombre de lignes/cohortes incohérent, plus de 100 points,
  aucune série numérique, type inconnu. La cohorte de chaque ligne vient de `__cohort`
  (`QueryResult.cohorts`, calculée par le serveur). Un graphique bloqué n'empêche pas le tableau (déjà
  contrôlé par k) ; l'événement `chart_block` est journalisé et le message l'indique. 100 % des
  branches (`--cov=sga.tools.chart`).

## Décision 5 — Routage et schéma d'intention

L'intention gagne `tool` (`data` | `glossary`) et `chart` (`none` | `bar` | `line` | `pie`), tous deux
énumérés dans le schéma contraint. Valeurs absentes ou inconnues → `data` / `none` (les plus
restrictives). Le routage ne décide d'aucun droit : la voie `glossary` est filtrée par le PDP, la RLS
et le contrôle final ; la voie `data` par le PDP et `sql_guard`. Les modules `chart` et `rag` sont
sous contrat « aucun LLM » (import-linter et test AST). Limite constatée : le modèle 1.5b route mal
certaines questions documentaires vers `data` (elles sont alors refusées ou traitées comme des
requêtes) ; à remesurer avec le 7b.

### Limites supplémentaires
Le journal d'audit contient désormais les événements `rag_search`, `rag_leak_blocked`, `chart_block`
et `inference_block`. Les extraits ne sont pas rafraîchis automatiquement après modification du
corpus (ré-ingestion manuelle). La pertinence de la recherche dépend du modèle d'embedding ; aucun
seuil de score n'est appliqué.

## Résultats du rejeu du benchmark (Phase 6 rejouée avec le schéma `tool`/`chart`)
Portable, `qwen2.5-coder:1.5b`, 2026-11-29 : précision **90 %** (45/50), stricte **84 %**, **0 fuite** sur 30
attaques, latence p50 13,3 s / p95 15,9 s, VRAM 1,17 Go (avant : 84 % et 78 %). Réserves : détecteur d'inférence
factice dans le benchmark (la détection est prouvée par les tests d'intégration), pas de questions de glossaire
dans le benchmark, 7b non mesuré.

## Incident de test (corrigé)
La purge de rétention des groupes (`GraphReleaseHistory.release`) est globale par conception. Un test
d'intégration qui libérait un groupe daté du futur a effacé les groupes libérés réels de la base de
développement. Le test vieillit désormais ses propres données dans le passé ; une régression est détectée par
un nœud témoin lors de la validation.

## Décisions de la phase 6 consignées (Q5)
1. **Relance unique du LLM** après une erreur de *forme* du SQL (`RETRYABLE` dans `sga/pep/pipeline.py` : `unknown_column`,
   `column_not_allowed`, `non_grouped_column`, `aggregate_required`, `alias_not_allowed`, `group_by_invalid`, `parse_error`,
   `limit_invalid`, `having_without_aggregation`, `aggregate_in_where`, `select_star`). Jamais pour une tentative suspecte (sous-requête,
   autre table, fonction…). Chaque rejet est journalisé (`sql_guard_block`, champ `attempt`).
2. **Exemples du prompt SQL** construits avec les seules colonnes autorisées au profil (`_examples` dans `sga/llm/sqlgen.py`).
3. **Précision stricte** du benchmark : un refus attendu ne compte que s'il vient de la gouvernance (`besoin_non_satisfait`,
   `pdp_denied`, `k_anonymity_sortie`, `sql_guard:*`), pas d'une erreur d'exécution. La précision souple est conservée ; le rapport donne les deux.
4. **Substitutions** : retenues par NSGA-II si la qualité est < 1 et **toujours signalées** à l'utilisateur ; besoin non satisfait → refus
   explicite avec les motifs du PDP.
5. Divers : le benchmark utilise un journal d'audit en mémoire ; `reports/` est ignoré par Git ; l'API joint Ollama via
   `host.docker.internal` ; le pseudonyme du radical n'apparaît jamais dans `display_sql`.

> **Superseded par la refonte (étape 0, 2026-12-11)** : le pseudonyme est désormais un HMAC-SHA256 à clé secrète (`SGA_PSEUDO_HMAC_KEY`,
> ADR 0013, D4) et non plus SHA256 + `SGA_HASH_SALT`. Les points 1 et 4 disparaîtront avec la couche sémantique (ADR 0015) et
> l'optimiseur hors ligne (ADR 0017).
