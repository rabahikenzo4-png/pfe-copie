# Copilot Business Sécurisé — PFE Société Générale Algérie

Copilot décisionnel Zero-Trust pour le siège (département Retail et Marketing) : PDP/PEP déterministes, Text-to-SQL gouverné,
k-anonymat, anti-inférence, journal d'audit chaîné, Keycloak + midPoint, Neo4j, RAG sécurisé.
Données **100 % synthétiques** (graine 42), rien ne sort de l'infrastructure locale.

- Spécification : [`cahier_des_charges_et_architecture_technique_pfe_sga.md`](cahier_des_charges_et_architecture_technique_pfe_sga.md)
- **Plan de refonte en cours** : [`docs/RAPPORT_EXPERT_REFONTE.md`](docs/RAPPORT_EXPERT_REFONTE.md) (étapes 0 à 8, partie 13)
- Décisions d'architecture : [`docs/adr/`](docs/adr/) (ADR 0001 à 0011 : existant ; 0012 à 0020 : refonte, à valider)
- Règles de travail : [`CLAUDE.md`](CLAUDE.md)

## État d'avancement

| Étape | Contenu | État |
|---|---|---|
| Existant | Phases 0 à 8 du cahier (PDP Z3, sql_guard, audit, RAG, anti-inférence, midPoint, agent RH) | livré, en cours de refonte |
| 0 | Cadrage (ADR 0012 à 0020) et correctifs de sécurité rapides (D1, D3, D4, D6, D7) | **correctifs faits ; ADR en attente de validation de l'encadrante** |
| 1 à 8 | Données, politique, couche sémantique, IAM, optimiseur, RAG, frontend, mesures | à faire |

## Démarrage

Prérequis : Git, [uv](https://docs.astral.sh/uv/), Docker Desktop (WSL2), [Ollama](https://ollama.com/) sur l'hôte.

```powershell
# 1. Générer les secrets (aucune valeur par défaut n'existe : l'API refuse de démarrer sans)
cd backend
uv sync
uv run python -m sga.settings init            # écrit ..\.env (jamais commité, refuse d'écraser)
uv run python -m sga.settings check           # valide la configuration (charger d'abord .env dans l'environnement)

# 2. Infrastructure (ports publiés sur 127.0.0.1 uniquement)
cd ..\infra
docker compose --env-file ..\.env --profile light up -d --build     # ou --profile full sur la station

# 3. Modèles locaux
ollama pull qwen2.5-coder:1.5b ; ollama pull nomic-embed-text
```

Le profil `full` (station du binôme, RTX 5070) ajoute midPoint et le modèle 7b ; voir `CLAUDE.md` et la partie 15 du plan de refonte.

## Tests

```powershell
cd backend
uv run pytest; uv run lint-imports; uv run ruff check .
```

`pytest` impose 100 % de couverture de branches sur `sga.pdp` et `sga.tools.sql_guard`.
Les tests d'intégration (PostgreSQL, Keycloak, Neo4j) s'activent avec `SGA_TEST_DSN`, `SGA_TEST_KEYCLOAK_URL` et
`SGA_TEST_NEO4J_URI` ; sans elles ils sont ignorés. Ils exigent le **realm de test** :

```powershell
cd infra
docker compose --env-file ..\.env -f docker-compose.yml -f docker-compose.test.yml --profile light up -d keycloak neo4j
```

`docker-compose.test.yml` n'est destiné qu'à la CI et aux tests : le realm livré n'a ni client à mot de passe direct ni `sslRequired: none`.

Benchmark de la phase 6 (Ollama requis, opt-in) : `SGA_EVAL=1 SGA_EVAL_ENFORCE=1 SGA_EVAL_DSN=<DSN sga_app_reader> uv run pytest tests/eval/ -v -s`.

## Audit

Le journal d'audit est en ajout seul : `uv run python -m sga.audit verify` vérifie sa chaîne de hash.

## Frontend

Next.js 14 + ECharts, étape 7 de la refonte (non commencé). Voir `frontend/README.md`.
