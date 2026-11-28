# Copilot Business Sécurisé — PFE Société Générale Algérie

Copilot décisionnel Zero-Trust (PDP/PEP, Z3, NSGA-II, Neo4j, Keycloak, midPoint, Text-to-SQL sécurisé).
Données 100 % synthétiques (seed=42). Spécification : `cahier_des_charges_et_architecture_technique_pfe_sga.md`.

## Démarrage (backend)
```powershell
cd backend
uv sync
uv run pytest; uv run lint-imports; uv run ruff check .
```

## Phases
Voir section 7 du cahier des charges. Phase 0 : socle (dépôt, CLAUDE.md, ADR, outillage, CI).
