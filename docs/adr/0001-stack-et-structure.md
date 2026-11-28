# ADR 0001 — Stack et structure du dépôt

**Statut :** accepté (Phase 0)

## Contexte
Le cahier des charges (sections 4 et 7) impose le stack et un découpage en phases.

## Décision
- Monorepo : `backend/` (Python ≥ 3.11, FastAPI, géré par `uv`), `frontend/` (Next.js 14, pnpm), `infra/` (Docker, Keycloak, Neo4j, Postgres), `docs/adr/`.
- Package `sga` en layout `src/`, un sous-package par responsabilité : `pdp`, `pep`, `llm`, `iam`, `graph`, `optimizer`, `tools`, `audit`, `synthetic`.
- Outillage : `ruff` (lint), `pytest`, `import-linter` (contrats d'architecture), CI GitHub Actions.

## Conséquences
Les frontières entre modules sont vérifiées automatiquement ; tout changement de stack requiert un nouvel ADR.
