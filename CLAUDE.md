# CLAUDE.md — Copilot Business Sécurisé (PFE Société Générale Algérie)

Référence : `cahier_des_charges_et_architecture_technique_pfe_sga.md` (source de vérité).

## Règles non négociables
1. **Le LLM ne décide JAMAIS des droits d'accès.** Aucun import LLM (`sga.llm`, ollama, openai,
   anthropic, langchain, …) dans `sga.pdp`. Vérifié par `lint-imports` et `tests/test_architecture.py`.
2. **Données 100 % synthétiques**, `seed=42`. Aucune donnée client réelle, rien ne sort de l'infra locale.
3. **Stack imposé** : FastAPI (Python 3.11+), PostgreSQL 16 + pgvector, Neo4j 5, Keycloak + midPoint,
   pymoo (NSGA-II) + Z3, Ollama, Next.js 14 + ECharts. Ne pas en changer sans ADR.
4. **Colonnes en `snake_case`**, conformes au dictionnaire des 39 variables (section 5 du cahier).
   En cas d'ambiguïté : poser la question, ne pas inventer.
5. **k-anonymat : k = 15.**
6. **Aucun secret par défaut.** `sga.settings` refuse de démarrer sans secret valide ; `.env` hors Git
   (`uv run python -m sga.settings init`). Pseudonyme du radical = HMAC-SHA256 (`SGA_PSEUDO_HMAC_KEY`).
7. **MIN/MAX interdits sur les colonnes « agrégat seul »** (`extremum_not_allowed`).

## Méthode de travail
- **Refonte en cours (décision du 2026-12-11)** : suivre `docs/RAPPORT_EXPERT_REFONTE.md`, partie 13 (étapes 0 à 8) ; les ADR 0012 à 0020
  sont des projets à faire valider par l'encadrante. Ne pas commencer l'étape N+1 avant validation de l'étape N. L'étape 0 ne se saute jamais.
- Anciennes phases du cahier : 0 à 8 livrées ; la phase 9 (frontend) devient l'étape 7 de la refonte.
- Avant de coder une phase : plan court (fichiers, choix techniques, tests) et accord de l'utilisateur.
- Fin de phase : `cd backend && uv run pytest && uv run lint-imports && uv run ruff check .` tout vert,
  puis résumé des critères de validation satisfaits.
- Ne pas commit/push sans demande explicite.

## Environnement
- Portable dev : Windows, 12 Go RAM, GPU 2 Go (modèles `qwen2.5-coder:1.5b` / `llama3.2:1b`, CPU possible).
- Station du binôme : RTX 5070 12 Go — benchmark Phase 6 et `--profile full`.
- Docker : profils ciblés (`light`, `full`), mémoire WSL2 plafonnée à 6 Go.

## Structure
```
backend/src/sga/{pdp,pep,llm,iam,graph,optimizer,tools,audit,synthetic}/
backend/tests/          frontend/          infra/{postgres/init,neo4j/seed,keycloak}/
docs/adr/               .github/workflows/ci.yml
```

## Commandes
- Tests / archi / lint : `cd backend; uv run pytest; uv run lint-imports; uv run ruff check .`
- `pytest` impose 100 % de couverture de branches sur `sga.pdp` et `sga.tools.sql_guard` ; ajouter
  `--no-cov` pour un lancement partiel.
- Benchmark Phase 6 (Ollama requis, opt-in) : `SGA_EVAL=1 SGA_EVAL_DSN=<DSN sga_app_reader> uv run pytest tests/eval/ -v -s` ;
  `SGA_EVAL_ENFORCE=1` impose précision ≥ 70 % et VRAM ≤ 12 Go (station RTX 5070, modèle 7b). Rapport : `reports/`.
- Tests d'intégration : `SGA_TEST_DSN` (PostgreSQL) et `SGA_TEST_KEYCLOAK_URL` (Keycloak), sinon ignorés.
  Keycloak de test : `docker compose -f docker-compose.yml -f docker-compose.test.yml` (realm `realm-sga-test.json`).
- Secrets : `cd backend; uv run python -m sga.settings init` (écrit `../.env`) puis `docker compose --env-file ../.env ...`.
