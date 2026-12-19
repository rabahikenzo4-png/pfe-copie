# Copilot Business Sécurisé — PFE Société Générale Algérie

Copilot décisionnel Zero-Trust pour le siège (département Retail et Marketing) : PDP/PEP déterministes, Text-to-SQL gouverné,
k-anonymat, anti-inférence, journal d'audit chaîné, authentification JWT interne, Neo4j, RAG sécurisé.
Données **100 % synthétiques** (graine 42), rien ne sort de l'infrastructure locale.

- Spécification : [`cahier_des_charges_et_architecture_technique_pfe_sga.md`](cahier_des_charges_et_architecture_technique_pfe_sga.md)
- **Refonte v2 en cours** : décisions dans [`docs/RAPPORT_EXPERT_REFONTE_2.md`](docs/RAPPORT_EXPERT_REFONTE_2.md),
  plan détaillé dans [`docs/PLAN_REFONTE_V2.md`](docs/PLAN_REFONTE_V2.md) (phases P0 à P10)
- Contrats figés (formats YAML, jeton, requête sémantique, API) : [`docs/contrats/`](docs/contrats/)
- Décisions d'architecture : [`docs/adr/`](docs/adr/) (0001 à 0011 : existant ; 0012 à 0021 : refonte)
- Règles de travail : [`CLAUDE.md`](CLAUDE.md)

## État d'avancement

| Étape | Contenu | État |
|---|---|---|
| Existant | Phases 0 à 8 du cahier (PDP Z3, sql_guard, audit, RAG, anti-inférence) | livré, en cours de refonte |
| Étape 0 v1 | Correctifs de sécurité rapides (D1, D3, D4, D6) | fait |
| **P0** | Suppression de midPoint, Keycloak et du parcours RH ; contrats figés ; socle Docker allégé | **fait** |
| **P1** | Catalogue des données, schémas `ref` et `core`, générateur au format long, vue matérialisée `copilot.client_360` | **fait** (l'ancien schéma coexiste jusqu'à P6) |
| **P2** | Matrice d'accès (`policy/matrice.yaml`), PDP par famille (`sga.pdp.acces`), SoD, 15 invariants prouvés par Z3 | **fait** (l'ancien PDP coexiste jusqu'à P6) |
| **P3** | Authentification interne : jetons RS256, comptes `iam.*`, chargeur YAML, connexion durcie, révocation, API AUD des comptes | **fait** (`/ask` reste sur l'ancien pipeline jusqu'à P6) |
| P4 à P10 | Anti-inférence, client LLM, couche sémantique, optimiseur, RAG, frontend, mesures | à faire |

Premiers comptes : `python -m sga.iam charger` (projette `policy/utilisateurs.yaml`), puis
`python -m sga.iam mot-de-passe <login>` ; ou, en développement seulement (`SGA_ENV=dev`), le sélecteur de profils
`/auth/demo/profils`. Voir l'ADR 0019.

## Démarrage

Prérequis : Git, [uv](https://docs.astral.sh/uv/), Docker Desktop (WSL2), [Ollama](https://ollama.com/) sur l'hôte.

`%UserProfile%\.wslconfig` conseillé sur le portable (12 Go de RAM) :

```ini
[wsl2]
memory=5GB
processors=4
swap=2GB
```

```powershell
# 1. Générer les secrets (aucune valeur par défaut n'existe : l'API refuse de démarrer sans)
cd backend
uv sync
uv run python -m sga.settings init            # écrit ..\.env (jamais commité, refuse d'écraser)
uv run python -m sga.settings check           # valide la configuration (charger d'abord .env dans l'environnement)

# 2. Infrastructure (ports publiés sur 127.0.0.1 uniquement)
cd ..\infra
docker compose --env-file ..\.env --profile light up -d --build     # PostgreSQL, Neo4j, API

# 3. Modèles locaux
ollama pull qwen2.5-coder:1.5b ; ollama pull nomic-embed-text
```

Le LLM de production tourne sur la station du binôme (RTX 5070), jointe par Tailscale : seul Ollama y est
installé, jamais exposé avec `OLLAMA_HOST=0.0.0.0`. Voir l'ADR 0021 et la partie 15 du rapport v2.

## Tests

```powershell
cd backend
uv run pytest; uv run lint-imports; uv run ruff check .
```

`pytest` impose 100 % de couverture de branches sur `sga.pdp`, `sga.securite.*`, `sga.semantique` et les modules purs listés dans `pyproject.toml`.
Les tests d'intégration (PostgreSQL, Neo4j) s'activent avec `SGA_TEST_DSN` et `SGA_TEST_NEO4J_URI` ;
sans elles ils sont ignorés.

Benchmark de la phase 6 (Ollama requis, opt-in) : `SGA_EVAL=1 SGA_EVAL_ENFORCE=1 SGA_EVAL_DSN=<DSN sga_app_reader> uv run pytest tests/eval/ -v -s`.

## Audit

Le journal d'audit est en ajout seul : `uv run python -m sga.audit verify` vérifie sa chaîne de hash.

## Frontend

Next.js 14 + ECharts, phase P9 de la refonte (non commencé). Voir `frontend/README.md`.
