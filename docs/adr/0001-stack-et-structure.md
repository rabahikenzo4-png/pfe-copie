# ADR-0001 — Stack et structure du dépôt

**Statut :** accepté (Phase 0)

- Monorepo : `backend/` (FastAPI, géré par `uv`, Python 3.12, compatible ≥ 3.11), `frontend/` (Next.js 14, Phase 9), `infra/` (Docker Compose, Keycloak, Neo4j, PostgreSQL), `docs/`.
- Le paquet Python `sga` est en layout `src/` ; un sous-paquet par responsabilité (`pdp`, `pep`, `optimizer`, `graph`, `audit`, `llm`, `tools`, `synthetic`, `iam`).
- Outillage : `pytest` (+cov), `ruff`, `import-linter`, CI GitHub Actions.
- Deux environnements : portable (dev, modèle 1.5b) et station RTX 5070 (benchmark 7b, profil `full`).
