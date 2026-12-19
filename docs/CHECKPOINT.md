# CHECKPOINT : reprise de la refonte au milieu de P6 (P6.7 faite, reprendre à P6.8)

> **Écrit le 2026-12-19**, pendant la phase P6 (P6.1 à P6.7 commitées, arbre de travail propre, branche `refonte/p6-semantique`). **Lire d'abord la section 0.** À lire en premier dans une nouvelle session, avec
> `CLAUDE.md`, puis `docs/PLAN_REFONTE_V2.md` (plan détaillé de chaque phase) et les ADR 0012 à 0021.
> Ce fichier dit **où en est le projet, comment le faire tourner, ce qu'il faut savoir avant de coder**,
> et par où reprendre. Il ne remplace pas le plan : il le complète avec l'état réel.

## 0. P6 en cours : où on en est et comment reprendre

### Décisions prises avec l'utilisateur (2026-12-18), à ne pas rediscuter
1. **Le compilateur lit les tables `core.*` et `ref.*` avec de vraies jointures** (option B), pas la vue `copilot.client_360`.
   Neo4j fournit les chemins (`shortestPath` sur `JOINT_AVEC`). Conséquence à faire en P6.4 : donner à `sga_app_reader` **et**
   à `sga_inference` le `SELECT` sur `core.client`, `core.client_produit`, `core.client_score`, `core.mouvement_mensuel` et `ref.*`
   (**jamais** `core.client_identite`, le radical), et modifier l'ADR 0014. La vue `client_360` reste pour les tableaux de bord de P9.
   Les 12 mois de `core.mouvement_mensuel` sont exposés (le groupe FLUX gouverne l'accès), alors que le catalogue n'en décrit que 3.
2. **Reportés après P6** : les exports MKT (`/mkt/*`, questions 7 et 12 ouvertes), `/mes-questions`, et la recherche documentaire
   (le RAG dépend de l'ancien PDP ; P8 le recâble). D'ici là, `outil=document` répond `document_indisponible`.
3. **Un commit par sous-étape** (P6.1 à P6.8) sur la branche `refonte/p6-semantique`, chacun avec la suite verte ; fusion dans `main`
   à la fin, avec l'accord de l'utilisateur. Les commits se terminent par la ligne `Co-Authored-By` du modèle en cours (Sonnet 5.5 depuis P6.2).

### État de la branche `refonte/p6-semantique`
- **P6.1 commitée (`c35335c`)** : `semantic/modele.yaml`, contrat `semantic/modele.schema.json` (+ exemple, `test_contrats.py`, README
  des contrats), chargeur `sga.semantique.modele` (100 % de branches), contrat import-linter `sga.semantique` et `sga.securite` sans LLM,
  `--cov=sga.semantique` ajouté dans `pyproject.toml`.
- **P6.2 commitée (`8136af8`)** : graphe généré (`sga.graph.semantique`), 12 tests d'intégration + lignes pures.
- **P6.3 commitée (`c3fe258`)** : `sga.semantique.{contexte,validation}` (100 % de branches), `sga.llm.traduction` (prompt n° 1 : `decrire`, `traduire`),
  fixtures `tests/fixtures/llm/traduction.json`, test d'équivalence contexte pur / Neo4j (5 familles). Exemple corrigé : `tri.champ` = clé du résultat
  (`taux_detention_epargne`). Le prompt ne cite aucun nom du modèle hors contexte visible.
- **P6.4 commitée (`d3058b9`)** : `sga.semantique.compilateur` (`compiler(requete_validee, modele, k, modes=, chemin=)` -> `Compilation` : `sql`, `params`
  nommés `%(pN)s`, `colonnes` (axes, indicateurs, `n`), `groupes_sql`, `masques_sql`, `relations`), 100 % de branches ; `14_lecture_semantique.sql`
  (SELECT sur `core.*` hors `client_identite` et `ref.*` pour `sga_app_reader` et `sga_inference`) ; ADR 0014 modifié ;
  `tests/integration/test_compilateur_pg.py` (résultats comparés à la vue `client_360`, dernier calcul, masques) ; `scripts/essai_compilateur.py`.
  **Écarts au plan, à connaître pour P6.5 et P6.6** :
  - « dernier calcul » s'écrit `NOT EXISTS (... date_calcul > ...)` : le SQL compilé ne contient **aucun** MIN ni MAX ; le contrôle P6.5 peut donc refuser
    MIN et MAX sans exception (le plan prévoyait `MAX(date_calcul)`). Il devra en revanche accepter ce `NOT EXISTS` (sous-requête sur la même table de scores).
  - Les paramètres sont **liés** : `psycopg` exécute `sql` avec `params` ; `SourceGroupesPg.groups` et `SqlExecutor` n'acceptent pas encore de paramètres
    (`conn.execute(sql)`) : à étendre en P6.6. Un dict avec des clés inutilisées est accepté (les trois textes partagent `params`).
  - `masques_sql` est une sous-requête (`SELECT COUNT(*) FROM (... HAVING ... < k)`) : le contrôle P6.5 doit prévoir ce cas ou la lancer hors contrôle.
  - `LEFT JOIN` partout : un client sans mouvement forme un groupe `mois = NULL` si l'axe `mois` est demandé (aucun cas dans le jeu synthétique).
  - Les rôles `sga_app_reader` et `sga_inference` voient les quasi-identifiants exacts de `core.client` ; la restriction est faite par PDP, validation et compilateur.
  - Une base déjà créée n'a pas le script 14 : `Get-Content infra\postgres\init\14_lecture_semantique.sql | docker exec -i sga-v2-postgres-1 psql -U sga -d sga` (ou `down -v`).
- **P6.5 commitée (`3d86c8d`)** : `sga.semantique.controle` : `controler(compilation, modele, k, max_lignes=1000)` lève `ControleRefuse(code, detail)`.
  Il **relit** le SQL compilé avec sqlglot, indépendamment du compilateur, sur les trois textes. Il impose : une seule instruction SELECT sans commentaire ;
  liste blanche de nœuds ; **aucun MIN ni MAX** ; relations déclarées dans le modèle (+ `securite.client_index` dans `groupes_sql` seulement), jamais `core.client_identite` ;
  jointures déclarées (`LEFT JOIN` sur la clé du modèle, restrictions sur les colonnes déclarées, `NOT EXISTS` du dernier calcul de la forme exacte du compilateur) ;
  valeurs uniquement par paramètres liés, littéraux limités à ceux du modèle ; `HAVING COUNT(DISTINCT c.id_client) >= k` avec **exactement le k de la politique**
  (`< k` pour `masques_sql`) ; limite liée de 1 à `max_lignes` ; aucune colonne non agrégée hors du `GROUP BY` ; colonnes du résultat = `Compilation.colonnes`.
  100 % de branches (69 tests, dont tout le modèle compilé puis contrôlé). Codes : `sql_invalide`, `commentaire`, `instructions_multiples`, `extremum_interdit`,
  `noeud_interdit`, `parametre_invalide`, `parametre_inconnu`, `litteral_interdit`, `groupement_invalide`, `relation_non_declaree`, `alias_invalide`, `alias_inconnu`,
  `radical_interdit`, `colonne_non_qualifiee`, `jointure_non_declaree`, `structure_invalide`, `seuil_absent`, `seuil_invalide`, `limite_invalide`.
  **Écart au plan** : l'ancien `sql_guard` (SQL écrit par le LLM sur la vue des 39 variables) n'a PAS été étendu : il est supprimé en P6.8. Le contrôle du SQL compilé
  est un module neuf, sans dépendance sur l'ancien. `scripts/essai_compilateur.py --attaque max|identite|seuil|jointure` montre un refus.
- **P6.6 commitée** : `sga.pep.copilote.*` (voir « Réalisé en P6.6 » dans `docs/PLAN_REFONTE_V2.md`). `/ask` est sur `current_principal` et le nouveau PDP ;
  `get_copilote` (`pep/copilote/wiring.py`) assemble modèle, `Moteur`, `GrapheSemantique`, LLM, audit PostgreSQL, `GardeInference` (`SGA_INFERENCE_DSN`) et `LecteurPg`.
  Événements d'audit : `copilote_requete`, `copilote_resultat`, `copilote_refus`, `copilote_inference`. Réponses : `docs/contrats/api.md` section 4.
  `scripts/essai_ask.py DIR "Combien de clients par segment ?"` joue le pipeline complet sur la pile Docker (LLM `mock` par défaut, `--llm local` pour Ollama).
  **Piège rencontré** : la base Docker créée avant P4 n'avait pas le schéma `securite` (script 13) : l'anti-inférence répondait `indisponible`. Réparé à la main :
  `Get-Content infra\postgres\init\13_securite.sql | docker exec -i sga-v2-postgres-1 psql -U sga -d sga` puis `SELECT securite.rafraichir_client_index();`.
  **L'image Docker de l'API est périmée** (ancien code) : `docker compose -p sga-v2 --env-file ..\.env --profile light up -d --build api` avant d'appeler `/ask` par HTTP ;
  `LLM_MODE=mock` n'est pas disponible dans l'image (fixtures hors de l'image), donc `local` ou `remote`.
- **P6.7 commitée** : benchmark réécrit (voir « Réalisé en P6.7 » dans le plan). `tests/fixtures/llm/{benchmark,attaques}.json` = source unique (questions, requêtes
  sémantiques attendues, oracles SQL, motifs et codes attendus) et fixtures du mode `mock`. Commande : section 3 ; avec la vraie base :
  `SGA_EVAL_ADMIN_DSN=postgresql://sga:<mdp>@127.0.0.1:5432/sga` (sinon base jetable de 300 clients). `SGA_EVAL=1` : LLM réel. Rapport : `reports/phase6_eval.json`.
- **Prochaine étape : P6.8, plan VALIDÉ par l'utilisateur (2026-12-19), RAG ancien SUPPRIMÉ (décision prise, ne pas rediscuter), aucun code encore écrit.**
  Dernier commit : `9a4def3`, arbre propre. Un seul commit pour P6.8, sans fusion dans `main` ni push. Chaque étape ci-dessous doit laisser la suite verte avant la suivante.
  1. **Code pur d'inférence déplacé** : de `tools/inference.py` vers un nouveau `securite/groupes.py` : `Group`, `StoredGroup`, `Conflict`, `InferenceVerdict`, `to_bitset`, `make_group`,
     `find_conflict`, `OK`/`DIFFERENCE`/`UNAVAILABLE`, `DEFAULT_RETENTION`, et le protocole `GroupSource` (dont `groups(groups_sql, params=None)` désormais). Ne pas reprendre `InferenceDetector`
     ni `ReleaseHistory` (ancien détecteur). Importeurs à corriger : `securite/{admission,historique_pg}.py`, `pep/copilote/copilote.py` (`DIFFERENCE`), `tests/copilote/conftest.py`,
     `tests/securite/test_admission.py`, `tests/integration/test_securite_pg.py`. Migrer les tests purs de `tests/tools/test_inference.py` (bitset, `find_conflict`, frontière de k) vers `tests/securite/test_groupes.py`.
     Couverture : remplacer `--cov=sga.tools.inference` par `--cov=sga.securite.groupes` dans `pyproject.toml`.
  2. **Pipeline, RAG, outils, `/me`** : supprimer `pep/{pipeline,gateway,wiring}.py`, `llm/{sqlgen,intent,glossary}.py`, `tools/{sql_guard,needs,executor,inference,inference_pg,rag,rag_pg,rag_corpus}.py`
     (garder `tools/chart.py`, utilisé par `pep/copilote/sortie.py`), la route `/me`, `current_identity`, `get_verifier`, `get_revocations`, `_check_revocation` dans `pep/entry.py` (garder `current_principal` et `jeton_de`).
     Garder `llm/embed.py` et `build_embedder` (P8 les réutilise), le réglage `rag_dsn` et les rôles `sga_rag_*`. `outil=document` reste refusé (`document_indisponible`).
  3. **Ancien PDP** : supprimer `pdp/{engine,model,policy,visibility,z3_engine}.py` ; réécrire `pdp/__init__.py` (plus d'export de l'ancien) ; `pdp/acces/*` reste intact.
  4. **`iam/`** : supprimer `iam/models.py` (`Role`, `Mls`, `Identity`) ; réduire `iam/jwt.py` à ce qu'utilise `auth/` : `AuthError`, `AuthUnavailable`, `OidcSettings`, `JwtVerifier.verify_claims`,
     `_parse_valid_until` (retirer `Identity`, `verify`, `_identity`, `_issued_at` s'il n'est plus utilisé). Importeurs : `auth/{cles,controle,wiring}.py`. Réécrire `tests/test_jwt.py` sur la partie conservée.
  5. **Graphe** : supprimer `graph/{seed,catalog,history,inference_store}.py` et `infra/neo4j/seed/seed.cypher` ; `graph/__main__.py` ne charge plus que le graphe sémantique
     (`semantique.amorcer` avec modèle et matrice) ; le service compose `graph-seed` (`python -m sga.graph seed`) doit continuer à marcher. `graph/semantique.py` n'importe rien d'ancien (vérifié).
  6. **Optimiseur** : supprimer `optimizer/*` et `tests/optimizer/` ; P7 le réécrit sur `modele.yaml` et `pdp.acces` (`pymoo` reste dans les dépendances).
  7. **SQL et chargeur** : supprimer `infra/postgres/init/{01_schema,02_view,04_ref_colonnes,07_rag_inference}.sql` ; créer `00_extensions.sql` (`vector`, `pgcrypto` : pris dans 01, indispensables à `core`, HMAC, et P8) ;
     alléger `03_roles.sql` (garder la création des rôles, `GRANT USAGE ON SCHEMA public`, le schéma `eng`, retirer tout droit sur `dim_clients`, `fact_flux_mensuels`, `v_clients_39_vars`, `ref_colonnes`, `v_qualite_donnees`) ;
     garder `05_passwords.sh`, `06_audit.sql`, `09` à `14`. `sga.synthetic.generate` : retirer `load` (ancien schéma) et l'étape « ancien » de `main` (`python -m sga.synthetic.generate --seed 42 --n 50000` ne charge plus que `load_normalise`) ;
     retirer `sga.synthetic.ddl.ref_colonnes_sql` s'il n'a plus d'usage (vérifier `synthetic/columns.py`, encore utilisé par `policy/catalogue.py`, `semantique/modele.py`, `pdp/acces/*`, `graph/semantique.py` : à garder).
     Mettre à jour `SQL_FILES` dans `backend/tests/integration/conftest.py` (fabrique de bases de test : c'est la vérification des scripts d'init) et `tests/test_ddl_files.py` (garder ce qui concerne 06, 09 à 11).
  8. **Tests à supprimer ou adapter, un par un** (ne supprimer aucun test qui couvre du code conservé) : `tests/pdp/{helpers,test_edges,test_matrix,test_visibility,test_z3}.py` (garder `tests/pdp/acces/`),
     `tests/optimizer/`, `tests/tools/{helpers,test_inference,test_rag_core,test_sql_guard,test_sql_guard_attacks}.py` (garder `test_chart.py`), `tests/audit/test_gateway.py`, `tests/graph/test_seed_unit.py`,
     `tests/integration/{test_inference_pg,test_neo4j,test_pipeline_pg,test_rag_pg}.py`, `tests/{stubs,test_inference_explicit,test_rag_pipeline}.py`, `tests/llm/{test_llm,test_embed_glossary}.py` (garder ce qui couvre `embed.py`, le client Ollama, le mock),
     et à examiner : `tests/integration/{test_audit_pg,test_pseudonyme_pg,test_securite_pg}.py`, `tests/test_jwt.py`, `tests/test_smoke.py`, `tests/test_architecture.py`, `tests/test_synthetic.py`.
     `tests/copilote/conftest.py` importe `make_group` : à corriger à l'étape 1.
  9. **Configuration et documents** : `pyproject.toml` (liste `--cov`, retirer `sga.tools.sql_guard|inference|rag` et les per-file-ignores d'anciens fichiers), `.importlinter` (le contrat `tools-securite-sans-llm` cite `sga.tools.{sql_guard,executor,inference,chart,rag}` : ne garder que `chart`),
     `CLAUDE.md` (structure, règle 7 `extremum_not_allowed` : le terme appartient à l'ancien garde, la règle reste vraie par `extremum_interdit` du contrôle), ce checkpoint (section 2 devient « fait »), `docs/PLAN_REFONTE_V2.md` (« Réalisé en P6.8 »), mention dans les ADR concernés (0010 anti-inférence, 0009 benchmark) qu'ils sont remplacés.
  10. **Critères de fin** : plus aucune référence à `v_clients_39_vars`, `dim_clients`, `ref_colonnes`, `fact_flux_mensuels`, `Role`, `Mls` dans `backend/src`, `backend/tests`, `infra` (`grep -rn`; les documents d'historique sont exemptés) ;
     suite complète verte avec PostgreSQL et Neo4j, `ruff`, `lint-imports`, couverture 100 % ; `pytest tests/eval` passe (50 sur 50, 0 fuite) ; un seul commit.
  **Limites à dire à l'utilisateur à la fin** : le RAG n'existe plus jusqu'à P8 ; `/me` disparaît (le contrat prévoit `/moi`) ; sa base Docker locale garde ses anciennes tables (inoffensives), seule `down -v` les retire :
  ne PAS lancer `down -v` sans son accord (il perdrait aussi `securite`, appliqué à la main en P6.6, et les comptes) ; l'image Docker de l'API est périmée (`up -d --build api`).
- Dernière suite complète (fin de P6.6, avec PostgreSQL et Neo4j) : la suite complète passe (voir le dernier commit), couverture 100 % ; `ruff` et `lint-imports` (4 contrats) verts.
  `tests/integration/test_iam_pg.py::test_connexion_revocation_et_journal_sur_postgresql` a échoué une fois dans la suite complète mais passe seul : instable, à surveiller.

### Pour reprendre (nouvelle session) : P6.8
1. Lire ce fichier, `CLAUDE.md`, la partie P6 de `docs/PLAN_REFONTE_V2.md` (P6.8) et `docs/contrats/api.md`. `git status` doit être propre sur `refonte/p6-semantique`.
2. Pile : `docker ps` ; si arrêtée, section 3 (`docker compose -p sga-v2 ... up -d`). La base `sga` du conteneur a déjà le script 14 (droits de lecture) ; une base neuve le joue seule.
   Vérification rapide : `cd backend ; uv run --no-sync python scripts/essai_compilateur.py DIR` (résultat de 5 segments) et `... DIR --attaque max` (refus `extremum_interdit`).
3. P6.8 : le plan est déjà validé (voir « Prochaine étape » ci-dessus) : l'exécuter sans le redemander. Commencer par l'étape 1.
4. Tests : commande avec bases en section 3 (variables `SGA_TEST_DSN`, `SGA_TEST_NEO4J_URI`, `SGA_NEO4J_PASSWORD`), `uv run --no-sync` partout (OneDrive verrouille `.venv`).
5. Règle de l'utilisateur : finir chaque sous-étape testable par les commandes pour la lancer et la tester sur son PC. Il décide avant toute fusion dans `main` ; ne rien pousser.

### Conception retenue (déjà dans le code, à suivre pour la suite)
- **`modele.yaml`** : chaque *champ* a une table, une expression (`{t}` = alias de sa table), un type, une forme (`exacte` ou
  `generalisee`) et ses **colonnes du catalogue** (`catalogue:` nom, `{groupe}`, `{groupe, produit}` ou `{mesure}`) : **le PDP décide sur
  ces colonnes**. Les champs paramétrés (`par: produit`) restreignent une table 1-N à une ligne par client (`restriction` : produit, modèle
  de score, `dernier: date_calcul`). Indicateurs = formules relues (`{champ}`, `{id_client}`), jamais de MIN ni MAX.
- **Contexte visible** (`calculer_contexte`) : un élément est visible si le PDP accorderait ses colonnes dans une requête agrégée
  (sonde `Moteur.decider`, `taille_groupe = k`) et qu'aucune n'est en `GENERALISE` sous forme exacte. Neo4j donne d'abord les candidats
  (`PEUT_VOIR`) ; le calcul pur sert d'oracle (test d'équivalence écrit en P6.3, `tests/integration/test_graphe_semantique.py`). `nb_clients` (aucune colonne) n'est visible que si un axe l'est.
- **Validation** (`valider`) : schéma JSON, puis tout connu **et** visible ; seule substitution : l'équivalence `age -> tranche_age`
  (signalée dans `equivalences`). **Règle de grain** : une seule table 1-N non restreinte (les mouvements) par requête, et alors pas
  d'indicateur « par client » (moyenne d'un champ du client) ; `COUNT(DISTINCT id_client)` reste juste. Sans aucune colonne du catalogue
  (ex. « combien de clients au total ? »), refus `axe_requis` : **limite assumée**, le PDP refuse une demande sans colonne.
- **Ordre prévu du pipeline (P6.6)** : entrée -> contexte (Neo4j) -> LLM n° 1 (`system` = contexte, `user` = question seule, contrat
  du mode `mock`) -> validation -> PDP sur `colonnes_catalogue()` (`agrege=True`, `inference_ok=True`, `taille_groupe=k` garanti par le
  `HAVING`) -> compilation avec les modes accordés -> contrôle du SQL -> audit « requête » (donne l'`audit_seq`) ->
  `GardeInference.admettre` (motif `inference`) -> exécution (pool, lecture seule) -> contrôle de sortie (n >= k par ligne,
  `groupes_masques` par une seconde requête) -> graphique (`tools/chart.py`) -> audit final. Pas de LLM n° 2 pour les données
  (phrase déterministe). Réponse au format de `docs/contrats/api.md` (`statut`, `colonnes`, `lignes`, `mode_llm`…).
- **Compilateur (P6.4)** : `FROM core.client` (racine), jointures `LEFT JOIN` des tables restreintes avec la restriction dans le `ON`
  (valeurs en paramètres liés), `GROUP BY` des dimensions, `COUNT(DISTINCT c.id_client) AS n`, `HAVING >= k`, tri, limite ; il produit
  aussi le `groups_sql` de l'anti-inférence (`array_agg` des `securite.client_index.idx`). Le contrôle (P6.5) refuse tout ce qui n'est pas
  déclaré, et MIN/MAX sauf `MAX(date_calcul)` (dernier calcul de score).
- **Motifs de refus** : la correspondance PDP -> contrat reste à écrire (`portee` -> `abac`, etc.). `finalite` n'est pas dans la liste du
  contrat : l'ajouter à `api.md` avec le code.

### Pour reprendre
1. Lancer la pile (section 3).
2. P6.4 à P6.8 selon le plan (`docs/PLAN_REFONTE_V2.md`) et la conception ci-dessus. P6.8 supprime tout l'ancien (section 2).

## 1. État en un coup d'œil

| Phase | Contenu | État | Commit |
|---|---|---|---|
| Avant refonte | Phases 0 à 8 du cahier, correctifs de l'étape 0 | instantané | `f928b48` |
| **P0** | Suppression de midPoint, Keycloak, parcours RH ; contrats figés ; socle Docker | fait | `f9ace01` |
| **P1** | Catalogue, schémas `ref`/`core`, générateur au format long, vue `copilot.client_360` | fait | `4b814a3` |
| **P2** | Matrice d'accès, PDP par famille (`sga.pdp.acces`), SoD, preuves Z3 | fait | `046b322` |
| **P3** | Authentification interne, comptes `iam.*`, chargeur, API AUD | fait | `aae1354` |
| **P4** | Anti-inférence transactionnelle, pool de connexions, limite sur `/ask` | fait | `971c198` |
| **P5** | Client LLM mock/local/remote, embeddings | fait | `65779a1` |
| **P6** | Couche sémantique et nouveau pipeline | **en cours** sur `refonte/p6-semantique` (voir section 0) | P6.1 : `c35335c` ; P6.6 : voir `git log` |
| P7 | Optimiseur NSGA-II de la matrice | à faire | |
| P8 | RAG recâblé | à faire | |
| P9 | Frontend par famille | à faire | |
| P10 | Mesures et rapport | à faire | |

- **Dépôt** : `C:\Users\amelr\OneDrive\Desktop\projet\pfe-copie`. Branche `main` = P5 incluse ; travail en cours sur `refonte/p6-semantique`.
  Les branches `refonte/p0-...` à `refonte/p3-...` existent encore (supprimables).
  **Rien n'a été poussé sur GitHub** (`origin` = `rabahikenzo4-png/pfe-copie`). Ne pousser que sur demande explicite.
- **Identité Git locale** au dépôt : `rabahikenzo4-png` et son e-mail `noreply` GitHub. Commit racine sans passé :
  l'ancien historique n'existe pas.
- **Documents de décision** (copie en dehors du dépôt dans `..\projet\`, la copie du dépôt fait foi) :
  `docs/RAPPORT_EXPERT_REFONTE_2.md` (décisions, v2), `docs/PLAN_REFONTE_V2.md` (phases et dépendances),
  `docs/contrats/` (formats figés), `docs/adr/` (0012 à 0021).
- **Dernière vérification** (fin de P4) : 1678 tests passent avec PostgreSQL et Neo4j (37 ignorés),
  couverture de branches 100 % sur les modules purs (dont `sga.securite.*`), `lint-imports` (3 contrats) et `ruff` verts.

## 2. Ce que la refonte a changé (à ne pas redécouvrir)

1. **Abandon de l'objectif 3 du cahier** (NLP vers IGA, midPoint, Keycloak) : validé. Plus de famille ADM.
2. **5 familles** : DIR, MKT, PRD, DAT, AUD. Un compte = un poste = une famille. Le produit (PRD) vient du poste.
3. **Coexistence ancien / nouveau** (principe constant) : chaque phase construit le nouveau **à côté** de l'ancien,
   et **P6 bascule** le pipeline puis supprime l'ancien. Donc, encore en place et à supprimer en P6 :
   - schéma public `dim_clients`, `fact_flux_mensuels`, `v_clients_39_vars`, `ref_colonnes`, `client_index`
     (scripts `01` à `08`, hors `09` à `12`) ;
   - ancien PDP par rôle (`sga/pdp/{engine,model,policy,visibility,z3_engine}.py`), `sga.iam.models` (`Role`, `Mls`, `Identity`),
     `sga.iam.jwt.JwtVerifier._identity`, `pep/entry.current_identity`, routes `/me` et `/ask` ;
   - `pep/{pipeline,gateway,wiring}.py`, `tools/{sql_guard,needs,executor,inference,inference_pg,rag*}.py`, `llm/{sqlgen,intent,glossary}.py`,
     `optimizer/*`, `graph/{seed,catalog,history,inference_store}.py`, `infra/neo4j/seed/seed.cypher`.
   - Le critère « plus aucune référence aux 39 variables » est donc **reporté à la fin de P6**.
4. **Le LLM n'écrira plus de SQL** (P6) : il produit un JSON (`semantic/requete.schema.json`), le code compile le SQL.
5. **Développement sur le portable** (i7-1065G7, 12 Go, MX110 inutilisable), **LLM sur la station du binôme** (RTX 5070) via Tailscale
   (P5, P10). Les embeddings restent sur le CPU du portable.

## 3. Reprendre : démarrage de l'environnement

### Outils (Windows, PowerShell ou Git Bash)
- `uv` pour Python (backend). `Docker Desktop` (à lancer : `C:\Program Files\Docker\Docker\Docker Desktop.exe`, attendre `docker info`).
- `.wslconfig` recommandé (non créé par Claude) : `memory=5GB`, `processors=4`, `swap=2GB`, puis `wsl --shutdown`.

### Pièges déjà rencontrés (gagnez du temps)
- **OneDrive verrouille `backend/.venv`** : `uv sync` échoue parfois (`Access is denied`). Relancer, ou utiliser `uv run --no-sync ...`.
- **`localhost` bloque sous Windows** (IPv6 `::1`, non publié par Docker) : toujours `127.0.0.1` dans les DSN.
- **Fins de ligne** : `.sh` et `.sql` doivent rester en **LF** (`.gitattributes`), sinon l'initialisation PostgreSQL échoue
  (`required file not found`). Le shell Windows réécrit en CRLF à l'édition : vérifier avec `file`.
- **Projet Docker Compose nommé `sga-v2`** (`-p sga-v2`), volumes neufs. Les anciens volumes `infra_*` datent de novembre et gardent d'anciens mots de passe.
- **PyJWT vérifie `iat` et `exp` sur l'heure réelle** : dans les tests, l'horloge simulée doit rester dans le passé (voir `tests/auth/conftest.py`).
- **Pas de backslash dans une expression de f-string** (le projet vise Python 3.11).
- **FastAPI récent** : `app.routes` ne liste pas les routes incluses ; utiliser `app.openapi()["paths"]`.
- **Un test qui recharge `sga.main` (`importlib.reload`) casse les autres tests** : ne pas le faire.
- La console Windows déforme les accents : c'est l'affichage, pas les fichiers.

### Lancer la pile
```powershell
cd backend
uv run --no-sync python -m sga.settings init        # écrit ..\.env et ..\secrets\jwt-rs256.pem (refuse d'écraser)
cd ..\infra
docker compose -p sga-v2 --env-file ..\.env --profile light up -d --build
```
Services : PostgreSQL, Neo4j, API (port 8000), plus `seed` (charge 50 000 clients, ancien et nouveau schéma) et `graph-seed`
qui se terminent seuls. Premiers comptes, avec `SGA_AUTH_DSN` et `SGA_AUDIT_WRITER_DSN` dans l'environnement du shell
(valeurs de `.env`, hôte `127.0.0.1`) :
```powershell
cd backend
uv run --no-sync python -m sga.iam charger
"Un-mot-de-passe-de-demo-solide!" | uv run --no-sync python -m sga.iam mot-de-passe s.haddad --depuis-stdin
```
Comptes (tous fictifs) : `policy/utilisateurs.yaml`. En `SGA_ENV=dev` (valeur du `.env` généré), `/auth/demo/profils` ouvre une session sans mot de passe.
Arrêter : `docker compose -p sga-v2 --env-file ..\.env --profile light stop`. Repartir de zéro : `down -v`.

### Lancer les tests
```powershell
cd backend
uv run --no-sync pytest -q                     # sans base : environ 2 min 30, 1512 réussis, 151 ignorés
uv run --no-sync lint-imports ; uv run --no-sync ruff check .
```
Avec PostgreSQL et Neo4j (pile lancée), en bash :
```bash
PGPW=$(grep '^POSTGRES_PASSWORD=' ../.env | cut -d= -f2-); NEOPW=$(grep '^SGA_NEO4J_PASSWORD=' ../.env | cut -d= -f2-)
SGA_TEST_DSN="postgresql://sga:${PGPW}@127.0.0.1:5432/postgres" SGA_TEST_NEO4J_URI=bolt://127.0.0.1:7687 \
SGA_NEO4J_PASSWORD="$NEOPW" uv run --no-sync pytest -q       # environ 4 min, 1640 réussis
```
`pytest` impose **100 % de branches** sur `sga.pdp`, `sga.tools.sql_guard|inference|chart|rag`, les modules purs de `sga.auth`,
`sga.iam.chargeur` et `sga.iam.cli` (liste dans `backend/pyproject.toml`, `addopts`). Un fichier PostgreSQL ou de câblage
n'y figure pas : il est couvert par la suite d'intégration. **Tout nouveau module pur doit être ajouté à cette liste.**

## 4. Règles de travail suivies (à continuer)

- **Une branche par phase** : `refonte/pN-nom`, créée depuis `main`. Fin de phase : tests, `lint-imports`, `ruff` verts, ADR et plan à jour,
  **un commit**, puis **demander l'accord avant de fusionner** (avance rapide dans `main`). Ne pas pousser.
- **Contrats figés** (`docs/contrats/README.md`) : modifier un schéma impose de mettre à jour schéma, exemple et `tests/test_contrats.py`
  dans le même commit. Contrats actuels : catalogue, matrice (+ `plafond_export`), comptes, jeton, requête sémantique, routes d'API.
- **Fail-closed partout** : une information inconnue refuse. Les paramètres de sûreté n'ont pas de valeur par défaut permissive.
- **Le LLM ne décide jamais** : aucun import LLM dans `sga.pdp` (test AST et import-linter).
- **Aucun secret par défaut** ; `.env` et `secrets/` hors Git ; mots de passe jamais dans un fichier ni en argument.
- **Honnêteté des tests** : ne pas écrire de test qui ne peut pas échouer (une preuve Z3 vide a déjà été corrigée en P2).
- Les commits se terminent par `Co-Authored-By: Claude <modèle> <noreply@anthropic.com>`.
- L'utilisateur parle **français** ; il veut les **écarts au plan** et les **limites** dits explicitement, et décide avant toute fusion.

## 5. P4 : ce qui a été fait, et par où reprendre (P5 ou P6)

**Fait en P4** (voir le plan, « Réalisé en P4 », et l'ADR 0016) : `13_securite.sql`, `sga.securite.{admission,historique_pg,garde_ask,file_attente}`,
`sga.connexions` (pool par DSN : `StockagePg`, `PgAuditStore.append`, `PgPassageStore.search`), limite de 10 questions par minute et par `sub`
sur `/ask` (429), file LLM bornée (503 `file_saturee`). `load_normalise` appelle `securite.rafraichir_client_index()`.

**À savoir pour P6** :
- Le nouveau détecteur n'est **branché nulle part** : P6 doit appeler `GardeInference.admettre(sub, groups_sql, audit_seq, now)` **avant**
  de rendre les données, avec `SourceGroupesPg` et `HistoriquePg` (DSN `SGA_INFERENCE_DSN`), et refuser si le verdict n'est pas `ok`.
  `groups_sql` doit renvoyer une ligne par groupe : le tableau des rangs `securite.client_index.idx` (joindre `copilot.client_360` par `id_client`).
  L'`audit_seq` doit exister avant l'admission : P6 fixe l'ordre (entrée d'audit « requête admise » puis exécution).
- `graph/inference_store.py` et `tools/inference*.py` restent pour l'ancien pipeline ; `sga.securite.admission` importe encore `sga.tools.inference`
  (types, `find_conflict`) : **déplacer ce code pur** dans `sga.securite` quand `tools/inference.py` sera supprimé.
- Aucun planificateur n'appelle `GardeInference.purger` (90 jours) : à brancher (tâche de démarrage ou commande).
- La limite de débit et la file sont **en mémoire d'un seul processus** : lancer l'API avec un seul worker uvicorn, sinon les limites se multiplient.
- Tests d'intégration : `make_db` ferme les pools (`sga.connexions.fermer_tout`) avant de supprimer la base ; tout nouveau test PostgreSQL doit en faire autant.
- `uv sync` sous OneDrive : `UV_LINK_MODE=copy uv sync`, à relancer jusqu'à réussite.

## 5 bis. P5 : ce qui a été fait

`sga.llm.{client,mock,factory,wiring}`, réglages `LLM_MODE` (`local` par défaut ; `mock` seulement en `dev` et `test`), `OLLAMA_BASE_URL` (remplace `OLLAMA_HOST`),
`EMBED_MODE`, `EMBED_MODEL` (remplace `OLLAMA_EMBED_MODEL`) ; délai de connexion 5 s séparé du délai de génération ; `rag_chunks.embed_model` ;
`llm_mode` dans chaque entrée d'audit ; `GET /etat-llm` ; `POST /ask` en `503 llm_indisponible`. Voir le plan, « Réalisé en P5 ».

**À savoir pour P6** :
- Contrat du mode `mock` : le message `user` envoyé à `LlmClient.chat` doit être **la question seule** (le contexte va dans `system`) ; la fixture est
  trouvée par la question normalisée. P6 réécrit le benchmark de 50 questions : ses réponses attendues serviront de fixtures (`tests/fixtures/llm/*.json`,
  `{"question", "requete"}`, validées par `requete.schema.json`). Aujourd'hui il n'y a que les 3 exemples de `semantic/exemples`.
- `AuditAvecContexte` enveloppe le magasin d'audit : toute nouvelle entrée porte `llm_mode`. Ne pas écrire de champ `llm_mode` soi-même (erreur).
- Le mode `mock` n'est pas prévu dans Docker (fixtures hors de l'image) ; le garde-fou refuse `mock` hors `dev` et `test`.
- **Non vérifié** : `remote`. Tailscale est déconnecté sur le portable ; le binôme doit encore confirmer Ollama et le pilote à jour, `tailscale serve` du port
  11434, le partage de la machine et l'ACL (rapport v2, 15.3). Avec `LLM_MODE=remote` et `OLLAMA_BASE_URL=http://<station>:11434`, tester `GET /etat-llm`.
- Un index RAG ingéré avant P5 est marqué `inconnu` : la recherche le refuse tant que `python -m sga.tools.rag_pg` n'a pas ré-ingéré le corpus.
- `sga.settings init` tirait parfois un secret refusé par son propre validateur (fragment « todo », « secret »…) : corrigé (`token()` retire ces tirages).

## 6. Les phases suivantes (résumé, détail dans le plan)

- **P5 — Client LLM** (FAIT, voir 5 bis ; résumé de départ conservé) : `MockLlmClient` (fixtures `backend/tests/fixtures/llm/*.json`), `OllamaClient` avec `OLLAMA_BASE_URL`
  (remplace `OLLAMA_HOST`) et délais séparés (5 s de connexion), `LLM_MODE` (mock, local, remote), refus de démarrer en `mock` hors dev et test,
  `EMBED_MODE`, `embed_model` stocké avec chaque vecteur, mode LLM écrit dans l'audit. `llm/client.py` définit déjà un `Protocol LlmClient`.
  **Prérequis à vérifier avec le binôme** (jamais confirmé) : Ollama et pilote à jour sur la station, `tailscale serve` du port 11434,
  machine partagée (*Share*), ACL, `OLLAMA_MAX_LOADED_MODELS=1` (voir rapport v2, partie 15.3).
- **P6 — Couche sémantique et pipeline** (chemin critique, 2 semaines) : dépend de P1, P2, P5 (et P3, P4 pour l'intégration finale).
  `semantic/modele.yaml` (**le fichier n'existe pas encore**), graphe Neo4j généré (`python -m sga.graph seed` à réécrire), validation du JSON,
  compilateur SQL (jointures par `shortestPath`, `COUNT(DISTINCT id_client)`, `HAVING >= 15`), `sql_guard` étendu, `pipeline.ask` découpé en
  étapes, benchmark de 50 questions réécrit (sert aussi de fixtures au mode `mock`). **Basculer** `/ask` sur `current_principal` et `sga.pdp.acces.Moteur`,
  puis supprimer l'ancien (liste en section 2). Ajouter `/mes-acces`. Point d'attention : `sga_app_reader` lit la vue avec les quasi-identifiants exacts
  (ADR 0014) ; une vue par famille est possible si on veut une défense au niveau de la base.
- **P7 — Optimiseur** : dépend de P2 et de `modele.yaml` (P6.1). Utiliser `sga.pdp.acces.matrice.verifier_matrice` et
  `z3_preuves.prouver_invariants` pour écarter les matrices candidates (déjà écrits pour cela). Corpus de 20 à 30 questions par famille à rédiger avec l'encadrante.
- **P8 — RAG** : corpus synthétique de 30 à 40 documents étiquetés par famille et rang (rédaction possible dès maintenant, indépendante), RLS sur `familles`,
  recherche hybride, embeddings `nomic-embed-text` sur CPU.
- **P9 — Frontend** (`frontend/`, rien d'écrit) : Next.js 14 ; socle (connexion, sélecteur de démo) possible dès maintenant sur `docs/contrats/api.md`.
  Ordre : DIR, MKT, AUD, PRD, DAT. Cookies `HttpOnly`, jamais de `localStorage`. Les routes AUD de comptes et de revue existent déjà (P3).
- **P10 — Mesures** : benchmark des modèles sur la station via Tailscale, temps réseau mesuré à part, versions du pilote et d'Ollama notées.

## 7. Questions encore ouvertes pour l'encadrante

Réglées : 1 (abandon de l'objectif 3), 3, 4, 5 (dictionnaire des données). **Ouvertes** (rapport v2, partie 14) :
2 (regroupement en 5 familles), **6** (liste nominative pour le chef de produit : supposé non), **7** (contenu de l'export MKT, plafond 5000, double validation S2),
**8** (NSGA-II hors ligne au lieu de la sélection en 2 s : écart au cahier), **9** (Z3 à l'exécution ou seulement en CI : choix actuel, CI seulement),
**10** (région commerciale), **11** (démonstration avec le LLM distant), **12** (un ciblage MKT peut-il filtrer sur une colonne « agrégat seul » ?
la matrice actuelle dit non, ce qui bloque l'exemple « non-détenteurs d'épargne » du rapport ; l'autoriser demande `export: true` sur `PRODUITS` pour MKT).

## 8. Limites connues et dettes assumées

- Authentification : limite de débit par IP en mémoire d'un seul processus ; pas de détection de rejeu
  d'un jeton de rafraîchissement ; pas de changement de mot de passe en libre-service ; une révocation par AUD **bloque** le compte
  (seule `python -m sga.iam reactiver` le rouvre).
- PDP : le contexte « heure et canal » du rapport n'est pas implémenté (aucun besoin défini) ; la SoD S3 (choisir et fusionner une matrice) et S4 (créer un compte)
  sont des règles de revue de code, pas du code ; `GENERALISE` n'abaisse pas le rang MLS.
- Données : 12 mois de flux en base, 3 exposés au Copilot (le dictionnaire n'en décrit que 3) ; `top_client_actif` et `top_csm` sont fournis par la source
  (aucune règle de calcul connue) ; la wilaya du client diffère de celle de l'agence pour environ 10 % des clients (jeu fictif).
- Le montage Docker du `seed` charge **les deux schémas** (ancien et nouveau) jusqu'à P6.

## 9. Mémoire de l'assistant

La mémoire de projet de l'assistant (`C:\Users\amelr\.claude\projects\C--Users-amelr-OneDrive-Desktop-projet\memory\`) contient un résumé à jour de ces décisions,
mais **ce fichier et le dépôt font foi**. En cas de doute : `git log`, `docs/PLAN_REFONTE_V2.md`, puis la suite de tests.
