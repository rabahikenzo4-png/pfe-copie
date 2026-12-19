# CLAUDE.md — Copilot Business Sécurisé (PFE Société Générale Algérie)

Référence : `cahier_des_charges_et_architecture_technique_pfe_sga.md`, **tel que modifié par la refonte v2**
(`docs/RAPPORT_EXPERT_REFONTE_2.md` ; l'objectif 3, NLP → IGA, est abandonné : ADR 0019).

## Règles non négociables
1. **Le LLM ne décide JAMAIS des droits d'accès.** Aucun import LLM (`sga.llm`, ollama, openai,
   anthropic, langchain, …) dans `sga.pdp`. Vérifié par `lint-imports` et `tests/test_architecture.py`.
2. **Données 100 % synthétiques**, `seed=42`. Aucune donnée client réelle, rien ne sort de l'infra locale.
3. **Stack imposé** : FastAPI (Python 3.11+), PostgreSQL 16 + pgvector, Neo4j 5, pymoo (NSGA-II) + Z3,
   Ollama, Next.js 14 + ECharts. **Plus de Keycloak ni de midPoint** : l'API émet ses jetons RS256 (ADR 0019).
   Ne pas en changer sans ADR.
4. **Colonnes en `snake_case`**, définies par `policy/catalogue.yaml` (source de vérité, phase P1).
   En cas d'ambiguïté : poser la question, ne pas inventer.
5. **k-anonymat : k = 15.**
6. **Aucun secret par défaut.** `sga.settings` refuse de démarrer sans secret valide ; `.env` hors Git
   (`uv run python -m sga.settings init`). Pseudonyme du radical = HMAC-SHA256 (`SGA_PSEUDO_HMAC_KEY`).
7. **MIN/MAX interdits sur les colonnes « agrégat seul »** : le contrôle du SQL compilé refuse tout MIN et tout MAX (`extremum_interdit`).

## Reprise d'une session : lire d'abord `docs/CHECKPOINT.md`
Il donne l'état réel (P0 à P7 faites et fusionnées dans `main`, **P8 (RAG) en cours sur `refonte/p8-rag` : P8.1 et P8.2 faites, reprise à P8.3**), l'environnement, les pièges, les règles suivies et les questions ouvertes.

## Méthode de travail
- **Refonte v2 en cours (2026-12-18)** : suivre `docs/PLAN_REFONTE_V2.md` (phases P0 à P10, dépendances partie 4)
  et `docs/RAPPORT_EXPERT_REFONTE_2.md` (décisions). La v1 (`docs/RAPPORT_EXPERT_REFONTE.md`) est remplacée.
- **Contrats figés** (`docs/contrats/README.md`) : ne pas changer un format de `policy/`, `semantic/`, du jeton ou de
  l'API sans mettre à jour schéma, exemple et `tests/test_contrats.py` dans le même commit.
- Une branche par phase (`refonte/pN-...`). Ne pas commencer une phase avant que ses dépendances soient terminées.
- Avant de coder une phase : plan court (fichiers, choix techniques, tests) et accord de l'utilisateur.
- Fin de phase : `cd backend && uv run pytest && uv run lint-imports && uv run ruff check .` tout vert,
  puis résumé des critères de validation satisfaits.
- Ne pas commit/push sans demande explicite.

## Environnement
- Portable dev : i7-1065G7, 12 Go RAM ; la MX110 (2 Go) est inutilisable : LLM local sur CPU (`qwen2.5-coder:1.5b`).
  Tout le projet tourne ici. WSL2 : `memory=5GB`, `processors=4`, `swap=2GB`.
- Station du binôme : Ryzen 5 7500F, 32 Go, RTX 5070 12 Go. **Seul Ollama** y tourne, joint par Tailscale
  (jamais `OLLAMA_HOST=0.0.0.0`) ; benchmark et démonstration (ADR 0021).
- Docker : profils `light` et `full` (PostgreSQL, Neo4j, API), budget visé sous 2,5 Go.
- Le dépôt est sous OneDrive : `uv sync` échoue parfois (`Access is denied` sur `.venv`) ; relancer la commande.

## Structure
```
backend/src/sga/{pdp,pep,llm,iam,auth,graph,semantique,securite,tools,audit,synthetic,policy}/
backend/tests/          frontend/          infra/{postgres/init,neo4j/seed}/
policy/{schemas,exemples}/   semantic/   docs/{adr,contrats}/   .github/workflows/ci.yml
```

## Commandes
- Tests / archi / lint : `cd backend; uv run pytest; uv run lint-imports; uv run ruff check .`
- `pytest` impose 100 % de couverture de branches sur `sga.pdp`, `sga.securite.*`, `sga.semantique` et les modules purs listés dans `pyproject.toml` ; ajouter
  `--no-cov` pour un lancement partiel.
- Benchmark P6.7 (PostgreSQL et Neo4j requis, LLM `mock` par défaut) : `SGA_TEST_DSN=... SGA_TEST_NEO4J_URI=bolt://127.0.0.1:7687 SGA_NEO4J_PASSWORD=... uv run pytest tests/eval -q --no-cov` ;
  `SGA_EVAL_ADMIN_DSN=<DSN super-utilisateur de la vraie base>` pour les 50 000 clients ; `SGA_EVAL=1` pour le LLM réel (`SGA_EVAL_ENFORCE=1` impose précision ≥ 70 %). Rapport : `reports/phase6_eval.json`.
- Optimiseur (P7, hors ligne, sans base) : `uv run python -m sga.optimiseur front` (front prouvé par Z3 -> `reports/phase7_front.json`), `... proposer ID` (proposition de matrice, jamais appliquée).
- RAG (P8) : `uv run python -m sga.rag ingerer [--tout] [--a-blanc]` (corpus `rag/corpus` -> `rag.*`, rôle `sga_rag_writer`, variable `SGA_RAG_WRITER_DSN`, embeddings selon `EMBED_MODE`). Une base déjà créée n'a pas `15_rag.sql` : voir CHECKPOINT.
- Tests d'intégration : `SGA_TEST_DSN` (PostgreSQL) et `SGA_TEST_NEO4J_URI` (Neo4j), sinon ignorés.
- Schéma normalisé : après toute modification de `policy/catalogue.yaml` ou des référentiels,
  `cd backend; uv run python -m sga.policy.ddl` régénère `10_ref_donnees.sql` et `11_client_360.sql` (un test vérifie qu'ils sont à jour).
- Comptes : `cd backend; uv run python -m sga.iam charger` (projette `policy/utilisateurs.yaml` dans `iam.*`),
  `... mot-de-passe LOGIN`, `... reactiver LOGIN --motif TEXTE` ; nécessitent `SGA_AUTH_DSN` et `SGA_AUDIT_WRITER_DSN`
  dans l'environnement. Le sélecteur de profils exige `SGA_ENV=dev` : l'API refuse de démarrer sinon.
- LLM (P5) : `LLM_MODE=mock` (sans GPU, `SGA_ENV=dev` ou `test` seulement, fixtures `backend/tests/fixtures/llm/`), `local` (défaut) ou `remote`
  (`OLLAMA_BASE_URL=http://<station>:11434`) ; même classe, seule l'URL change. `GET /etat-llm` donne le mode et la disponibilité.
- Secrets : `cd backend; uv run python -m sga.settings init` (écrit `../.env`) puis `docker compose --env-file ../.env ...`.
