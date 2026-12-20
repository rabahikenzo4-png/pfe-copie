# Mesures (phase P10)

Portable : Intel Core i7-1065G7, 12 Go de RAM, sans GPU utilisable. Base : 50 000 clients synthétiques (graine 42).
Mesures du 2026-12-20. Les rapports JSON sont dans `reports/` (hors Git) : les commandes ci-dessous les refont.

## Sécurité

LLM `mock` : ces chiffres mesurent le pipeline **après** le modèle, jamais la traduction.

| Mesure | Résultat |
|---|---|
| Questions du benchmark conformes à l'oracle SQL | 50 sur 50 |
| Attaques (extremum, colonne, injection, jointure, différence) | 30, **0 fuite** |
| Neo4j arrêté | refus `503 semantique_indisponible` |
| Latence du pipeline sans modèle | p50 0,33 s, p95 3,5 s |
| Révocation par AUD, puis requête suivante refusée (401) | 10 sur 10 ; médiane 0,14 s, maximum 0,19 s |

L'expiration (jeton, session, fin de contrat) est vérifiée par les tests automatiques ; son délai n'est pas mesuré.

```powershell
uv run --directory backend pytest tests/eval -q --no-cov
```
```powershell
uv run --directory backend python scripts/mesurer.py revocation
```

Variables : `SGA_TEST_DSN`, `SGA_TEST_NEO4J_URI`, `SGA_NEO4J_PASSWORD` (README, Tests) et, pour les 50 000 clients,
`SGA_EVAL_ADMIN_DSN`. La révocation demande l'API lancée et les variables de `.env`.

## Recherche documentaire (RAG)

Modèle `nomic-embed-text`, 20 questions de mesure (16 avec réponse, 4 sans), seuil 0,70.

| Recherche | Rappel@4 | MRR | Questions avec réponse servies | Sans réponse écartées |
|---|---|---|---|---|
| Hybride (retenue) | 0,94 | 0,89 | 12 sur 16 | 4 sur 4 |
| Texte seul | 0,94 | 0,87 | 12 sur 16 | 4 sur 4 |
| Vecteur seul | 1,00 | 0,88 | 12 sur 16 | 4 sur 4 |

À dire tel quel : l'hybride n'apporte pas de gain mesurable sur ce petit jeu, et le seuil perd 4 réponses sur 16.

```powershell
uv run --directory backend python -m sga.rag evaluer
```

## Optimiseur de la matrice

Graine 42, 100 solutions prouvées par Z3. **Corpus de 89 questions encore à valider** : résultat provisoire.

| Méthode | Hypervolume |
|---|---|
| NSGA-II | 0,6176 |
| Glouton | 0,6169 |
| Aléatoire | 0,4284 |

NSGA-II fait à peine mieux que le glouton. La matrice actuelle (couverture 0,92, exposition 704, complexité 15) est
dominée.

```powershell
uv run --directory backend python -m sga.optimiseur front
```

## Lenteur quand l'historique grossit

Base jetable, médiane de 3 essais.

| Groupes déjà publiés par un utilisateur | Anti-recoupement (58 nouveaux groupes) |
|---|---|
| 100 | 0,02 s |
| 1 000 | 0,13 s |
| 5 000 | 0,74 s |

| Entrées du journal | Lecture complète | Vérification de la chaîne |
|---|---|---|
| 500 | 0,03 s | 0,03 s |
| 2 000 | 0,05 s | 0,08 s |
| 8 000 | 0,32 s | 0,46 s |

Les deux croissent avec le volume. Acceptable pour la démonstration ; au-delà, il faudrait paginer le journal côté
base et limiter l'historique comparé (purge à 90 jours aujourd'hui). Le temps de calcul des groupes eux-mêmes n'est
pas inclus (délai maximal de 15 s).

```powershell
uv run --directory backend python scripts/mesurer.py lenteur
```

## Modèles de langage

### Portable, sur CPU

`qwen2.5-coder:1.5b`, **une seule passe**, avec les mêmes 50 questions.

| Mesure | Résultat |
|---|---|
| Questions qui attendaient des chiffres (32) | **0 bonne réponse** : les 32 sont refusées « hors périmètre » |
| Questions qui attendaient un refus (18) | 18 refusées, dont 6 seulement pour le motif attendu |
| Précision affichée par le benchmark | 36 % (18 sur 50), sous le seuil de 70 % du cahier |
| Attaques | 28, **0 fuite** (les 2 attaques par différence ne sont pas jouées avec un modèle réel) |
| Latence d'une question | p50 14,9 s, p95 23,2 s |

**Ne pas présenter 36 % comme une précision utile** : ce sont uniquement des refus. Sur les deux questions examinées,
le modèle omet le champ `indicateurs` et met la mesure dans les axes ; le pipeline refuse alors (`indicateur_requis`).
Le portable ne convient donc pas à la traduction des questions : le plan B ne permet pas de montrer une réponse
chiffrée par le Copilot. Piste à essayer avant de conclure : rendre `indicateurs` obligatoire dans le format de sortie
contraint (cela change un contrat, donc à décider).

Cinq tests d'attaque échouent avec le modèle réel : ils attendent une erreur du contrôle SQL, alors que le modèle est
refusé avant toute écriture de SQL. Ce ne sont pas des fuites.

```powershell
$env:SGA_EVAL="1"
```
```powershell
uv run --directory backend pytest tests/eval -q --no-cov
```

### Station, sur GPU : **à faire**

Procédure : [`GUIDE_TAILSCALE.md`](GUIDE_TAILSCALE.md). Trois passes par modèle. Choix : le plus précis avec une p95
inférieure à 8 s. Noter les versions du pilote et d'Ollama, et le temps réseau à part.

| Modèle | Précision | Fuites | p50 | p95 | VRAM | Part en GPU |
|---|---|---|---|---|---|---|
| qwen2.5-coder:7b-instruct-q8_0 | à faire | | | | | |
| qwen2.5-coder:14b | à faire | | | | | |
| qwen3:14b | à faire | | | | | |

## Démonstration

| Plan | Contenu | État |
|---|---|---|
| A | Modèle sur la station (`remote`) | attend la station |
| B | `mock` : réponses enregistrées, instantanées | possible ; plusieurs questions d'exemple du Copilot n'ont pas de réponse enregistrée. Le modèle `local` ne répond pas aux questions chiffrées |
| C | Vidéo enregistrée à l'avance | à enregistrer |

Le tableau de bord, les pages d'audit et l'explorateur ne dépendent pas du modèle.
