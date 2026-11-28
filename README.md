# Copilot Business Sécurisé — PFE Société Générale Algérie

Copilot décisionnel Zero-Trust (PDP/PEP, Z3, NSGA-II, Neo4j, Keycloak, midPoint, Text-to-SQL sécurisé).
Données 100 % synthétiques (seed=42). Spécification : `cahier_des_charges_et_architecture_technique_pfe_sga.md`.

Dépôt (privé) : <https://github.com/rabahikenzo4-png/pfe.git> — branche `main`.

## Développement (backend)
```powershell
cd backend
uv sync
uv run pytest; uv run lint-imports; uv run ruff check .
```
Les tests d'intégration s'activent avec `SGA_TEST_DSN`, `SGA_TEST_KEYCLOAK_URL` et `SGA_TEST_NEO4J_URI`
(voir `CLAUDE.md`) ; sans ces variables ils sont ignorés.

## Guide de déploiement pour le binôme (station RTX 5070)
Prérequis : Git, Docker Desktop (WSL2), [uv](https://docs.astral.sh/uv/), [Ollama](https://ollama.com/)
avec un pilote NVIDIA à jour.

```bash
# 1. Récupérer le code validé
git clone https://github.com/rabahikenzo4-png/pfe.git
cd pfe
git pull origin main
cp .env.example .env          # valeurs de développement : à adapter hors développement

# 2. Charger les modèles locaux (Ollama tourne sur l'hôte, pas dans Docker)
ollama pull qwen2.5-coder:7b-instruct-q4_K_M
ollama pull nomic-embed-text
ollama ps                     # vérifier l'exécution 100 % GPU
# dans .env : OLLAMA_MODEL=qwen2.5-coder:7b-instruct-q4_K_M

# 3. Démarrer l'infrastructure (PostgreSQL, Keycloak, Neo4j, API) et charger les données
docker compose -f infra/docker-compose.yml --profile full up -d --build
#   -> `seed` charge 50 000 clients / 600 000 lignes (seed=42), `graph-seed` amorce Neo4j

# 4. Tests, puis benchmark de la Phase 6 (précision >= 70 %, 0 fuite, VRAM <= 12 Go)
cd backend
uv sync
SGA_TEST_DSN=postgresql://sga:change-me@localhost:5432/sga \
SGA_TEST_KEYCLOAK_URL=http://localhost:8080 SGA_TEST_NEO4J_URI=bolt://localhost:7687 uv run pytest
SGA_EVAL=1 SGA_EVAL_ENFORCE=1 \
SGA_EVAL_DSN=postgresql://sga_app_reader:change-me@localhost:5432/sga \
uv run pytest tests/eval/ -v -s        # rapport : reports/phase6_eval.json

# 5. Tests End-to-End du frontend (Phase 9)
cd ../frontend && pnpm install && pnpm e2e
```
Sous PowerShell, définir les variables avec `$env:NOM="valeur"` avant la commande.
Le journal d'audit est en ajout seul : `uv run python -m sga.audit verify` vérifie sa chaîne de hash.

## Phases
Voir section 7 du cahier des charges (Phases 0 à 6 livrées ; ADR dans `docs/adr/`).
