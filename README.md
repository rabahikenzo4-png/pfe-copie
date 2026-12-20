# Copilot Business Sécurisé — PFE Société Générale Algérie

Copilot décisionnel Zero-Trust pour le siège : on pose une question en français, des règles fixes vérifient les
droits, et la réponse arrive chiffrée ou le refus est expliqué. Le LLM **ne décide jamais des droits** et
**n'écrit pas de SQL** : il traduit la question en une requête structurée, que le code contrôle puis compile.

Données **100 % synthétiques** (graine 42) : aucune donnée client réelle.

## État du projet

| Phase | Contenu | État |
|---|---|---|
| P0 à P3 | Socle, données, matrice d'accès prouvée par Z3, authentification JWT | fait |
| P4 à P6 | Anti-inférence, client LLM, couche sémantique Neo4j | fait |
| P7 et P8 | Optimiseur NSGA-II de la matrice, RAG sécurisé | fait |
| P9 | Frontend par famille et tests de bout en bout | fait |
| P10 | [Mesures](docs/MESURES.md) sur le portable ; modèle sur la station et rapport | **en cours** |

## Installer sur un nouveau PC (Windows 10 ou 11)

Toutes les commandes sont en PowerShell. Comptez 16 Go de disque libre et 8 Go de RAM au minimum (12 Go conseillés).

### Étape 1 — Installer les outils (une seule fois)

```powershell
winget install --id Git.Git -e
```
```powershell
winget install --id astral-sh.uv -e
```
```powershell
winget install --id OpenJS.NodeJS.LTS -e
```
```powershell
winget install --id Docker.DockerDesktop -e
```
```powershell
winget install --id Ollama.Ollama -e
```

Redémarrez le PC, puis **ouvrez Docker Desktop** et attendez qu'il affiche « Engine running ».
Python n'est pas à installer : `uv` télécharge la bonne version (3.12) tout seul.

Sur un PC de 12 Go ou moins, limitez la mémoire de Docker : créez le fichier `%UserProfile%\.wslconfig`
avec ce contenu, puis redémarrez le PC.

```ini
[wsl2]
memory=5GB
processors=4
swap=2GB
```

### Étape 2 — Récupérer le projet

Choisissez un dossier **hors de OneDrive** (OneDrive verrouille les fichiers de Python).

```powershell
git clone https://github.com/rabahikenzo4-png/pfe-copie.git C:\dev\pfe-copie
```
```powershell
cd C:\dev\pfe-copie
```

### Étape 3 — Installer les dépendances Python et générer les secrets

```powershell
cd backend
```
```powershell
uv sync
```
```powershell
uv run python -m sga.settings init
```

Cette dernière commande crée `.env` (mots de passe aléatoires) et `secrets\jwt-rs256.pem`. Ces deux fichiers
ne sont **jamais** dans Git : chaque PC a les siens. Ne les copiez pas d'un PC à l'autre.

### Étape 4 — Télécharger les modèles

```powershell
ollama pull nomic-embed-text
```
```powershell
ollama pull qwen2.5-coder:1.5b
```

### Étape 5 — Démarrer les bases et les remplir

```powershell
cd ..\infra
```
```powershell
docker compose -p sga-v2 --env-file ..\.env --profile light up -d --build postgres neo4j seed graph-seed
```
La première fois, cela prend plusieurs minutes (téléchargement des images, 50 000 clients synthétiques).
Attendez la fin du remplissage :

```powershell
docker wait sga-v2-seed-1 sga-v2-graph-seed-1
```
Résultat attendu : deux lignes `0`.

### Étape 6 — Créer les comptes et indexer les documents

```powershell
cd ..\backend
```
```powershell
uv run python scripts/installer.py
```
Résultat attendu : 17 comptes créés, 40 documents ajoutés, « Installation terminée ».

La page « Front de Pareto » de l'audit lit un résultat calculé hors ligne. Pour le produire (une fois, depuis `backend`) :

```powershell
uv run python -m sga.optimiseur front
```

### Étape 7 — Lancer l'application (deux terminaux, depuis `C:\dev\pfe-copie`)

Terminal 1, l'API :

```powershell
uv run --directory backend python scripts/dev_api.py --mock
```

Terminal 2, l'interface :

```powershell
npm --prefix frontend install
```
```powershell
npm --prefix frontend run dev
```

Ouvrez **<http://localhost:3000>** (et non `127.0.0.1`, sinon la connexion échoue).

### Étape 8 — Vérifier que tout marche

1. Sur la page de connexion, « Mode démonstration » : choisissez **Direction et Pilotage**, puis **Nadia Amrani**.
2. Ouvrez le **Copilot** (en haut à droite) et demandez : `Combien de clients par segment ?`
3. Vous devez voir cinq segments (Mass Market ≈ 25 070 clients) et un graphique.

## Les trois modes du LLM

| Mode | Lancer l'API | Usage |
|---|---|---|
| `mock` | `... scripts/dev_api.py --mock` | Réponses enregistrées, instantanées, **seulement** pour les questions de `backend/tests/fixtures/llm/` |
| `local` | `... scripts/dev_api.py` | Ollama du PC ; le petit modèle est lent et refuse parfois des questions simples |
| `remote` | `LLM_MODE=remote` et `OLLAMA_BASE_URL=http://<station>:11434` dans `.env` | Modèle d'une station avec GPU, jointe par Tailscale ([guide](docs/GUIDE_TAILSCALE.md)) |

N'exposez jamais Ollama avec `OLLAMA_HOST=0.0.0.0`.

## Les fois suivantes

Ouvrez Docker Desktop, puis :

```powershell
docker start sga-v2-postgres-1 sga-v2-neo4j-1
```

Ensuite, les deux terminaux de l'étape 7 (sans `npm install`). Pour arrêter : `Ctrl+C` dans chaque terminal, puis

```powershell
docker stop sga-v2-postgres-1 sga-v2-neo4j-1
```

## En cas de problème

| Message ou symptôme | Solution |
|---|---|
| `Cannot connect to the Docker daemon` | Ouvrir Docker Desktop et attendre « Engine running » |
| `port is already allocated` (5432, 7474, 7687, 8000, 3000) | Arrêter le programme qui occupe le port (souvent un PostgreSQL déjà installé) |
| `Access is denied` pendant `uv sync` | Sortir le projet de OneDrive, ou relancer la commande |
| `.env existe déjà : rien n'est écrasé` | Normal si l'étape 3 a déjà été faite |
| Mot de passe PostgreSQL ou Neo4j refusé après avoir régénéré `.env` | Les anciennes bases gardent les anciens mots de passe. Les effacer (données synthétiques, recréées à l'étape 5) : `docker compose -p sga-v2 --env-file ..\.env --profile light down -v` depuis `infra` |
| `ollama` introuvable ou échec à l'étape 6 | Lancer l'application Ollama, puis refaire l'étape 4 |
| Retour permanent à la page de connexion | Utiliser `http://localhost:3000` |

## Comptes

Les 17 comptes viennent de [`policy/utilisateurs.yaml`](policy/utilisateurs.yaml). Le mode démonstration
(`SGA_ENV=dev`) permet de choisir un profil sans mot de passe. Pour définir un mot de passe (depuis `backend`) :

```powershell
uv run --env-file ..\.env python -m sga.iam mot-de-passe n.amrani
```

## Tests

Depuis `backend` :

```powershell
uv run pytest; uv run lint-imports; uv run ruff check .
```

Sans bases, les tests d'intégration sont ignorés. Pour les inclure, définir `SGA_TEST_DSN`
(`postgresql://sga:<POSTGRES_PASSWORD>@127.0.0.1:5432/postgres`), `SGA_TEST_NEO4J_URI`
(`bolt://127.0.0.1:7687`) et `SGA_NEO4J_PASSWORD`, avec les valeurs de `.env`. La suite complète dure environ 9 minutes.

Vérifier la chaîne du journal d'audit :

```powershell
uv run --env-file ..\.env python -m sga.audit verify
```

## Documentation

- Par où commencer : [`docs/README.md`](docs/README.md)
- Station du binôme par Tailscale : [`docs/GUIDE_TAILSCALE.md`](docs/GUIDE_TAILSCALE.md) ; chiffres : [`docs/MESURES.md`](docs/MESURES.md)
- Spécification : [`docs/cahier_des_charges_et_architecture_technique_pfe_sga.md`](docs/cahier_des_charges_et_architecture_technique_pfe_sga.md)
- Décisions de la refonte : [`docs/RAPPORT_EXPERT_REFONTE_2.md`](docs/RAPPORT_EXPERT_REFONTE_2.md) et [`docs/adr/`](docs/adr/)
- Plan par phases : [`docs/PLAN_REFONTE_V2.md`](docs/PLAN_REFONTE_V2.md) ; état détaillé : [`docs/CHECKPOINT.md`](docs/CHECKPOINT.md)
- Contrats (formats, jeton, API) : [`docs/contrats/`](docs/contrats/)
