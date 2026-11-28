# CLAUDE.md — Copilot Business Sécurisé (PFE Société Générale Algérie)

Source de vérité : `cahier_des_charges_et_architecture_technique_pfe_sga.md` (à relire en cas de doute).

## Règles non négociables
1. **Le LLM ne décide JAMAIS des droits d'accès.** Aucun import LLM dans `sga.pdp` (ni `sga.optimizer`) ; vérifié par `lint-imports` (`backend/.importlinter`). Ne jamais affaiblir ces contrats.
2. **Données 100 % synthétiques**, génération déterministe `seed=42`. Aucune donnée réelle, aucune sortie réseau de données.
3. **Phase par phase (0 à 9, section 7 du cahier).** Ne jamais commencer la phase N+1 sans validation explicite de la phase N. Avant de coder une phase : présenter un plan court (fichiers, choix, tests) et attendre l'accord.
4. **Ambiguïté → poser la question**, ne pas inventer.
5. Noms de colonnes SQL en `snake_case`, conformes au dictionnaire des 39 variables (section 5). `dim_clients` = 27 variables fixes, `fact_flux_mensuels` = format long (12 mois), `v_clients_39_vars` = vue pivot T1 (39 colonnes).
6. k-anonymat : k = 15.

## Fin de chaque phase (obligatoire, tout au vert)
```
cd backend && uv run pytest && uv run lint-imports && uv run ruff check .
```
Puis résumer ce qui a été fait et comment les critères de validation de la section 7 sont satisfaits. Vérifier aussi `infra/keycloak/realm-sga.json`, `infra/neo4j/seed/`, `infra/postgres/init/`.

## Stack
FastAPI (Python 3.11+, géré par `uv`), PostgreSQL 16 + pgvector, Neo4j 5, Keycloak (OIDC) + midPoint, Z3, pymoo (NSGA-II), sqlglot, Ollama (Qwen2.5-Coder, nomic-embed-text), Next.js 14 + Tailwind + shadcn/ui + ECharts, Playwright.

## Contraintes matérielles
- Portable Windows : 12 Go RAM, GPU 2 Go → modèle `qwen2.5-coder:1.5b`, Docker plafonné à 6 Go (`.wslconfig`), profils compose ciblés (`light`).
- Station binôme RTX 5070 (12 Go VRAM) : benchmark Phase 6 (`7b` Q4_K_M, `num_ctx=4096`), profil `full` (midPoint). Les tests lourds sont marqués `@pytest.mark.eval`.

## Les 5 profils
`Analyste_Marketing`, `Data_Scientist`, `Product_Owner`, `Data_Engineer`, `Auditeur_Interne` (détails section 6).

## Structure
```
backend/src/sga/{pdp,pep,optimizer,graph,audit,llm,tools,synthetic,iam}
backend/tests/   docs/adr/   infra/   frontend/ (Phase 9)
```

## Conventions
Ruff (ligne 100), docstrings et messages en français, commits `feat(phase-X): ...`. Ne jamais commiter `.env`. Pas de push sans accord de l'utilisateur.
