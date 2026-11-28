# Copilot Business Sécurisé — PFE Société Générale Algérie

Copilot décisionnel Zero-Trust (PDP/PEP, Z3, NSGA-II, Neo4j, Keycloak, midPoint, Text-to-SQL sécurisé). Données 100 % synthétiques (`seed=42`).

Spécification : `cahier_des_charges_et_architecture_technique_pfe_sga.md`. Règles de travail : `CLAUDE.md`. Décisions : `docs/adr/`.

## Démarrage (backend)
```powershell
cd backend
uv sync
uv run pytest; uv run lint-imports; uv run ruff check .
```

## Phases
0 Socle · 1 Données · 2 Keycloak · 3 PDP · 4 Neo4j/Audit · 5 NSGA-II · 6 LLM/Text-to-SQL · 7 RAG/Charts · 8 Agent RH/midPoint · 9 Frontend/E2E.
