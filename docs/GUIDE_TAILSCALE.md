# Guide : utiliser le modèle de la station par Tailscale

> **Pas encore essayé avec la station** (indisponible à la rédaction, 2026-12-20). Les commandes viennent de la
> documentation de Tailscale et du code d'Ollama. Cochez chaque vérification au premier essai.

## Le principe

```
Portable (tout le projet)                          Station du binôme (le modèle seul)
PostgreSQL, Neo4j, API, interface  ── Tailscale ──►  Ollama sur 127.0.0.1:11434
embeddings (nomic-embed-text)        port 11434      (RTX 5070)
```

- Seules les questions et les réponses du modèle passent par Tailscale (tunnel chiffré). Les données restent sur le
  portable.
- Ollama n'a **aucun mot de passe** : qui atteint le port peut aussi télécharger ou supprimer des modèles. D'où les
  trois règles : jamais `OLLAMA_HOST=0.0.0.0`, jamais `tailscale funnel` (accès public), une règle qui limite au port
  11434.
- Chacun garde **son propre compte** Tailscale : le binôme partage sa station avec vous (décision ADR 0021).

---

## A. Sur la station (le binôme, une seule fois)

### A1. Installer

Mettre à jour le pilote NVIDIA, puis :

```powershell
winget install --id Tailscale.Tailscale -e
```
```powershell
winget install --id Ollama.Ollama -e
```

Ouvrir Tailscale (icône près de l'horloge) et se connecter. Mettre Ollama à jour s'il était déjà installé.

### A2. Télécharger les modèles à comparer

```powershell
ollama pull qwen2.5-coder:7b-instruct-q8_0
```
```powershell
ollama pull qwen2.5-coder:14b
```
```powershell
ollama pull qwen3:14b
```

Vérifier que le modèle tourne sur la carte graphique :

```powershell
ollama run qwen2.5-coder:14b "Réponds OK"
```
```powershell
ollama ps
```
- [ ] La colonne `PROCESSOR` indique `100% GPU`.

### A3. Publier Ollama sur Tailscale seulement

```powershell
tailscale serve --bg --tcp=11434 tcp://127.0.0.1:11434
```
```powershell
tailscale serve status
```
- [ ] Le port 11434 apparaît dans la liste.

La publication reste active après un redémarrage. Pour l'arrêter :

```powershell
tailscale serve --tcp=11434 tcp://127.0.0.1:11434 off
```

### A4. Relever l'adresse de la station

```powershell
tailscale ip -4
```
Notez l'adresse `100.x.y.z`. Elle ne va **pas** dans Git.

### A5. Limiter au port 11434

À faire **avant** de partager la machine. Dans la [console Tailscale](https://console.tailscale.com), ouvrir
**Access controls**. La règle par défaut autorise tout à tout le monde, invités compris : la remplacer par ces deux
règles (en mettant l'adresse de A4). S'il reste une section `acls` qui autorise tout, la vider (`"acls": []`).

```json
"grants": [
  { "src": ["autogroup:member"], "dst": ["autogroup:self"], "ip": ["*"] },
  { "src": ["autogroup:shared"], "dst": ["100.x.y.z"],      "ip": ["tcp:11434"] }
]
```

La première garde l'accès du binôme à ses propres machines. La seconde ne donne aux invités que le port d'Ollama.
Si le binôme a déjà d'autres règles (machines étiquetées, serveurs), les relire avant de remplacer.

### A6. Partager la station

Console → **Machines** → menu de la station → **Share** → saisir l'e-mail du compte Tailscale du portable, ou copier
le lien d'invitation. Le lien s'utilise une fois et expire après 30 jours ; ne le publiez pas.

---

## B. Sur le portable (vous, une seule fois)

1. Tailscale est déjà installé sur ce portable. Sur un autre PC : `winget install --id Tailscale.Tailscale -e`.
2. Ouvrir Tailscale, se connecter avec **votre** compte, puis ouvrir le lien d'invitation et accepter.
3. Vérifier :

```powershell
tailscale status
```
- [ ] La station apparaît. Notez son adresse `100.x.y.z` **telle qu'affichée ici**.

```powershell
curl.exe http://100.x.y.z:11434/api/tags
```
- [ ] La liste des modèles de la station s'affiche.

**Utilisez l'adresse `100.x.y.z`, pas le nom `…ts.net`** : Ollama refuse ce nom (erreur 403). L'adresse doit être la
même que celle relevée en A4 ; si elle diffère chez vous, voir « En cas de panne ».

4. Dans le fichier `.env`, à la racine du projet :

```ini
LLM_MODE=remote
OLLAMA_BASE_URL=http://100.x.y.z:11434
OLLAMA_MODEL=qwen2.5-coder:14b
```

Ne changez pas `EMBED_BASE_URL` : les embeddings restent sur le portable, et le RAG marche station éteinte.

---

## C. Au quotidien

**Binôme** : allumer la station, fermer les jeux (ils occupent la mémoire de la carte), vérifier que Tailscale et
Ollama sont lancés, et désactiver la mise en veille pendant la séance.

**Vous**, depuis le dossier du projet (sans `--mock`) :

```powershell
docker start sga-v2-postgres-1 sga-v2-neo4j-1
```
```powershell
uv run --no-sync --directory backend python scripts/dev_api.py
```
```powershell
npm --prefix frontend run dev
```

- [ ] En haut de l'application : « Moteur : Distant ».

**Revenir au portable seul** : dans `.env`, mettre `LLM_MODE=local`, `OLLAMA_BASE_URL=http://127.0.0.1:11434` et
`OLLAMA_MODEL=qwen2.5-coder:1.5b`, puis relancer l'API.

### Lancer le benchmark sur la station

Docker démarré, avec `SGA_TEST_DSN`, `SGA_TEST_NEO4J_URI`, `SGA_NEO4J_PASSWORD` définis comme dans le README
(section Tests), et les trois lignes `LLM_MODE`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL` définies dans le terminal :

```powershell
$env:SGA_EVAL="1"
```
```powershell
uv run --directory backend pytest tests/eval -q --no-cov
```

Le résultat est dans `reports/phase6_eval.json` : le copier sous un autre nom avant l'essai suivant. Trois passes par
modèle (voir [`MESURES.md`](MESURES.md)).

---

## En cas de panne

| Symptôme | Cause probable et solution |
|---|---|
| « Moteur : indisponible » ou `503 llm_indisponible` | Station éteinte ou en veille, Tailscale déconnecté d'un des deux côtés |
| `curl` ne répond pas | `tailscale ping 100.x.y.z` ; sur la station, `tailscale serve status` ; vérifier la règle A5 |
| `403` | Vous utilisez le nom `…ts.net`, ou votre adresse pour la station diffère de la sienne. Utiliser l'adresse de A4 ; si elle diffère, le binôme doit ajouter la station à son propre tailnet autrement (à régler ensemble, sans jamais passer à `0.0.0.0`) |
| `tailscale ping` affiche `via DERP` | Connexion par un relais (fréquent sur un réseau d'école) : plus lent, mais fonctionne |
| `model not found` | Le nom dans `OLLAMA_MODEL` doit être exactement celui de `ollama list` sur la station |
| Réponses très lentes | `ollama ps` sur la station : si ce n'est pas `100% GPU`, fermer les programmes lourds |

Le service de coordination de Tailscale est dans le cloud (le trafic reste chiffré de bout en bout, les données sont
synthétiques). L'alternative auto-hébergée est Headscale.
