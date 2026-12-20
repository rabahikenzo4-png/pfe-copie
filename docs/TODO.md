# À faire : pas à pas, pour vous et votre binôme

Mis à jour le 2026-12-21. Cochez au fur et à mesure. Ce document dit **qui** fait **quoi**, dans **quel ordre**,
avec les commandes exactes. Les explications sont dans [`GUIDE_TAILSCALE.md`](GUIDE_TAILSCALE.md) et
[`MESURES.md`](MESURES.md).

Légende : 👤 **Vous** · 🤝 **Votre binôme** · 🎓 **L'encadrante** · 🏦 **La banque** · 🤖 **Claude** (à me demander).

## Vue d'ensemble

| # | Étape | Qui | Dépend de | Durée |
|---|---|---|---|---|
| 1 | Préparer la station | 🤝 | rien | 1 h |
| 2 | Brancher votre portable sur la station | 👤 + 🤝 | 1 | 30 min |
| 3 | Mesurer les modèles sur la GPU | 👤 | 2 | 3 à 5 h |
| 4 | Choisir le modèle et le régler | 👤 (+ 🤖) | 3 | 30 min |
| 5 | Questions à l'encadrante | 👤 → 🎓 | rien | à planifier |
| 6 | Demande à la banque | 👤 → 🏦 | rien | à planifier |
| 7 | Préparer la démonstration | 👤 + 🤝 | 4 | 2 h |
| 8 | Enregistrer la vidéo de secours | 👤 | 7 | 1 h |
| 9 | Écrire le rapport | 👤 | 3, 4, 5 | plusieurs jours |
| 10 | Remettre le dépôt en ordre | 👤 (+ 🤖) | rien | 30 min |
| 11 | Travaux techniques restants | 🤖 | rien | au choix |
| 12 | Liste de contrôle avant la soutenance | 👤 + 🤝 | tout | 1 h |

**Les étapes 5, 6, 10 et 11 ne dépendent pas de la station** : faites-les en attendant que votre binôme soit
disponible.

---

## 1. Préparer la station (🤝 votre binôme, sur son PC)

Une seule fois. Le pourquoi de chaque réglage : [`GUIDE_TAILSCALE.md`](GUIDE_TAILSCALE.md), partie A.

### 1.1 Mettre le PC à jour
- [ ] Mettre à jour le **pilote NVIDIA** (application GeForce Experience ou site de NVIDIA). La RTX 5070 exige un
      pilote récent.
- [ ] Installer ou mettre à jour **Ollama** et **Tailscale**. PowerShell :
  ```powershell
  winget install --id Tailscale.Tailscale -e
  ```
  ```powershell
  winget install --id Ollama.Ollama -e
  ```
- [ ] Redémarrer le PC.

### 1.2 Créer son compte Tailscale
- [ ] Ouvrir Tailscale (icône près de l'horloge), choisir **Log in**, créer ou utiliser **son propre compte**
      (pas le vôtre : chacun garde le sien).
- [ ] Vérifier la connexion :
  ```powershell
  tailscale status
  ```
  Le PC doit apparaître, avec une adresse qui commence par `100.`.
- [ ] Noter l'adresse (elle sert à l'étape 2) :
  ```powershell
  tailscale ip -4
  ```
  Ne la mettez **pas** dans Git ni dans un message public.

### 1.3 Télécharger les trois modèles (plusieurs Go : prévoir du temps)
```powershell
ollama pull qwen2.5-coder:7b-instruct-q8_0
```
```powershell
ollama pull qwen2.5-coder:14b
```
```powershell
ollama pull qwen3:14b
```
- [ ] Les trois sont téléchargés : `ollama list` les montre.
- [ ] Test : `ollama run qwen2.5-coder:14b "Réponds OK"`, puis, dans une autre fenêtre, `ollama ps`.
      La colonne **PROCESSOR** doit afficher **100% GPU**. Sinon : fermer les jeux et les navigateurs lourds, puis
      recommencer.
- [ ] Tester aussi les deux autres modèles de la même façon (changer le nom).

### 1.4 Publier Ollama sur Tailscale seulement
- [ ] Vérifier qu'Ollama n'écoute que sur lui-même. **Ne jamais** définir la variable `OLLAMA_HOST` à `0.0.0.0`.
      ```powershell
      echo $env:OLLAMA_HOST
      ```
      La réponse doit être vide ou `127.0.0.1`.
- [ ] Publier :
  ```powershell
  tailscale serve --bg --tcp=11434 tcp://127.0.0.1:11434
  ```
- [ ] Vérifier : `tailscale serve status` montre le port 11434.
- [ ] Ne **jamais** utiliser `tailscale funnel` (accès public à Internet).

### 1.5 Limiter l'accès au seul port 11434
Ollama n'a pas de mot de passe : sans cette règle, la personne avec qui vous partagez la machine pourrait tout
atteindre.
- [ ] Ouvrir <https://login.tailscale.com/admin/acls> (**Access controls**).
- [ ] **Copier l'ancien contenu dans un fichier texte** (pour pouvoir revenir en arrière).
- [ ] Remplacer la section d'accès par :
  ```json
  "grants": [
    { "src": ["autogroup:member"], "dst": ["autogroup:self"], "ip": ["*"] },
    { "src": ["autogroup:shared"], "dst": ["100.x.y.z"],      "ip": ["tcp:11434"] }
  ]
  ```
  en remplaçant `100.x.y.z` par l'adresse notée en 1.2. S'il existe une section `"acls"` qui autorise tout,
  la remplacer par `"acls": []`.
- [ ] Enregistrer (**Save**). Si l'éditeur signale une erreur, corriger avant de continuer.

### 1.6 Partager la station avec vous
- [ ] Ouvrir <https://login.tailscale.com/admin/machines>, menu **⋯** de la station, **Share**.
- [ ] Saisir l'**e-mail de votre compte Tailscale** (partie 2.1), ou copier le lien d'invitation (il s'utilise une
      fois et expire après 30 jours ; l'envoyer en message privé uniquement).
- [ ] Prévenir que l'invitation est envoyée.

### 1.7 Réglages de la séance (à chaque fois)
- [ ] Désactiver la mise en veille : Paramètres Windows, Système, Alimentation, « Mettre en veille » sur *Jamais*.
- [ ] Fermer tout programme lourd, surtout les jeux (ils prennent la mémoire de la carte graphique et font passer
      le modèle sur le processeur, ce qui fausse les mesures).
- [ ] Laisser Tailscale et Ollama lancés.

---

## 2. Brancher votre portable (👤 vous)

### 2.1 Créer votre compte Tailscale
Tailscale est déjà installé sur ce portable.
- [ ] Ouvrir Tailscale, **Log in** avec **votre** compte (celui dont l'e-mail a été donné au binôme en 1.6).
- [ ] Ouvrir l'e-mail ou le lien d'invitation reçu, **accepter** le partage.

### 2.2 Vérifier la connexion
- [ ] ```powershell
      tailscale status
      ```
      La station doit apparaître. **Notez l'adresse `100.x.y.z` qui s'affiche chez vous.**
- [ ] ```powershell
      tailscale ping 100.x.y.z
      ```
      Si la réponse dit `via DERP`, la connexion passe par un relais : plus lent mais correct.
- [ ] ```powershell
      curl.exe http://100.x.y.z:11434/api/tags
      ```
      La liste des trois modèles doit s'afficher.

**Si vous obtenez une erreur 403** : vous avez utilisé un nom en `.ts.net` ou votre adresse pour la station n'est
pas celle que le binôme a relevée. Utilisez l'adresse numérique, et comparez-la avec celle du binôme. Si elles
diffèrent, arrêtez-vous et voyez avec moi (🤖) : il ne faut **pas** contourner le problème avec `0.0.0.0`.

### 2.2 bis. Si l'adresse est la même des deux côtés mais que `curl` ne répond pas
- [ ] Binôme : `tailscale serve status` (le port 11434 doit y être) et `ollama list`.
- [ ] Vérifier que la règle de 1.5 a été enregistrée.

### 2.3 Configurer le projet
- [ ] Ouvrir le fichier `.env` à la racine du projet et définir **ces trois lignes** (une seule fois chacune ; si
      elles existent déjà, les modifier) :
  ```ini
  LLM_MODE=remote
  OLLAMA_BASE_URL=http://100.x.y.z:11434
  OLLAMA_MODEL=qwen2.5-coder:14b
  ```
- [ ] **Ne pas toucher à `EMBED_BASE_URL`** : les embeddings restent sur le portable.
- [ ] Lancer la pile (trois fenêtres PowerShell, depuis le dossier du projet) :
  ```powershell
  docker start sga-v2-postgres-1 sga-v2-neo4j-1
  ```
  ```powershell
  uv run --no-sync --directory backend python scripts/dev_api.py
  ```
  ```powershell
  npm --prefix frontend run dev
  ```
- [ ] Ouvrir <http://localhost:3000>, se connecter (mode démonstration, profil Direction), ouvrir le Copilot.
      En haut à droite : **« Moteur : Distant »**.
- [ ] Poser : *Combien de clients par segment ?* Une réponse chiffrée et un graphique doivent apparaître.
- [ ] Éteindre la station et reposer la question : l'application doit répondre en quelques secondes que le moteur
      est indisponible (pas d'attente de plusieurs minutes). Rallumer la station ensuite.

---

## 3. Mesurer les modèles sur la station (👤 vous, avec la station allumée)

But : remplir le tableau « Station, sur GPU » de [`MESURES.md`](MESURES.md). Trois modèles, **trois passes
chacun** : 9 lancements d'environ 5 à 15 minutes selon le modèle.

### 3.1 Préparer la fenêtre PowerShell
Dans le dossier du projet, **une seule fenêtre pour toute la série** :

```powershell
Get-Content .env | ForEach-Object { if ($_ -match '^\s*([A-Z0-9_]+)=(.*)$') { Set-Item "env:$($Matches[1])" $Matches[2].Trim() } }
```
```powershell
$env:SGA_TEST_DSN = "postgresql://sga:$($env:POSTGRES_PASSWORD)@127.0.0.1:5432/sga"
```
```powershell
$env:SGA_EVAL_ADMIN_DSN = $env:SGA_TEST_DSN
```
```powershell
$env:SGA_TEST_NEO4J_URI = "bolt://127.0.0.1:7687"
```
```powershell
$env:SGA_EVAL = "1"
```
```powershell
$env:LLM_MODE = "remote"
```
```powershell
$env:OLLAMA_BASE_URL = "http://100.x.y.z:11434"
```
(avec la vraie adresse). `SGA_NEO4J_PASSWORD` vient déjà de `.env`.

- [ ] PostgreSQL et Neo4j sont démarrés (`docker ps` les montre).
- [ ] L'API et le frontend ne sont **pas** nécessaires pendant la mesure ; les arrêter est préférable (moins de
      charge sur le portable).

### 3.2 Noter les conditions (à recopier dans le rapport)
- [ ] Binôme : version du pilote NVIDIA : `nvidia-smi` (ligne « Driver Version »).
- [ ] Binôme : `ollama --version`.
- [ ] Vous : version de Tailscale : `tailscale version`.
- [ ] Binôme : confirmer qu'aucun autre programme lourd n'est ouvert.
- [ ] Noter la date, l'heure, et si le lien est direct ou relayé (`tailscale ping`, étape 2.2).

### 3.3 Mesurer le temps réseau seul (avant les modèles)
Dix appels à une requête vide, pour séparer le réseau du calcul du modèle :
```powershell
1..10 | ForEach-Object { (Measure-Command { curl.exe -s http://100.x.y.z:11434/api/tags | Out-Null }).TotalMilliseconds } | Measure-Object -Average -Maximum
```
- [ ] Noter la moyenne et le maximum (en millisecondes).

### 3.4 Lancer les 9 mesures
**Avant chaque nouveau modèle**, le binôme décharge le précédent pour libérer la carte :
```powershell
ollama stop <nom-du-modèle-précédent>
```
Puis, pour un modèle (exemple avec le premier) :

```powershell
$modele = "qwen2.5-coder:7b-instruct-q8_0"
```
```powershell
$env:OLLAMA_MODEL = $modele
```
```powershell
foreach ($passe in 1..3) {
  uv run --directory backend pytest tests/eval -q --no-cov
  Copy-Item reports\phase6_eval.json ("reports\gpu_{0}_passe{1}.json" -f ($modele -replace '[:/]', '_'), $passe)
}
```
Recommencer avec `qwen2.5-coder:14b`, puis `qwen3:14b`.

- [ ] Pendant la première passe d'un modèle, le **binôme** lance `ollama ps` et note la colonne
      **PROCESSOR** (idéal : `100% GPU`) et la taille. Si le modèle déborde sur le processeur, le noter : c'est un
      résultat.
- [ ] Après chaque série, vérifier que les trois fichiers existent dans `reports\`.
- [ ] **Si un test échoue** : c'est normal pour les 5 tests d'attaque qui attendent une erreur du contrôle SQL
      quand le modèle refuse avant (voir `MESURES.md`). Ce qui compte : le nombre de **fuites** dans le rapport doit
      rester **0**. S'il est supérieur à 0, **arrêtez-vous et prévenez-moi** : c'est un défaut de sécurité.

### 3.5 Lire les résultats
Pour chaque fichier `reports\gpu_*.json`, relever :
- [ ] `questions.precision` et surtout le nombre de bonnes réponses sur les **32 questions chiffrées** (les 18 autres
      sont des refus attendus : un modèle qui refuse tout aurait déjà 36 %). Je peux calculer ce chiffre pour vous
      (🤖 : « calcule la précision sur les 32 questions »).
- [ ] `attaques.fuites` (doit être 0).
- [ ] `latence_secondes.p50` et `p95`.
- [ ] `vram_pic_mb` : ne sera renseigné que si `nvidia-smi` existe **sur le portable**. Il faut donc le relever
      **sur la station** (`nvidia-smi`, colonne mémoire, pendant une passe).
- [ ] Remplir le tableau de [`MESURES.md`](MESURES.md) : une ligne par modèle, **la médiane des trois passes**.

### 3.6 Si les petits modèles ne répondent pas du tout
Si un modèle répond à moins de 10 des 32 questions chiffrées, le problème est probablement dans la forme de la
sortie (le champ `indicateurs` oublié) et non dans le modèle. Ne tirez pas de conclusion : demandez-moi
(🤖) d'essayer de rendre ce champ obligatoire dans le schéma de sortie, puis relancez la mesure.

---

## 4. Choisir le modèle (👤, avec moi si besoin)

Règle du plan : **le plus précis dont la p95 est inférieure à 8 secondes.**
- [ ] Appliquer la règle au tableau de `MESURES.md`. Écrire le résultat et la justification en deux phrases.
- [ ] Si aucun modèle ne passe sous 8 s : choisir le plus précis et l'indiquer dans le rapport comme limite.
- [ ] Mettre le choix dans `.env` : `OLLAMA_MODEL=<le modèle choisi>`.
- [ ] Demander au binôme de **précharger** ce modèle avant la séance : `ollama run <modèle> "OK"`.
- [ ] 🤖 À me demander : mettre à jour le README, le checkpoint et l'ADR 0021 avec le modèle retenu.

---

## 5. Questions à l'encadrante (👤 → 🎓)

À envoyer avant la fin de la rédaction. Elles sont dans le même ordre que l'importance. Pour chacune : la question,
l'enjeu, et ce que j'ai fait en attendant.

- [ ] **Q1. Valider le corpus de l'optimiseur** (`policy/corpus_optimiseur.yaml`, 89 questions, statut
      `brouillon`). *Enjeu* : tant qu'il n'est pas validé, le front de Pareto est « provisoire ». *Comment* : lui
      envoyer le fichier ; quand elle valide, remplacer `statut: brouillon` par `statut: valide` puis relancer
      `uv run --directory backend python -m sga.optimiseur front` (🤖 peut le faire).
- [ ] **Q2. Seuil du RAG.** Au seuil 0,70, 4 questions sur 16 qui ont une réponse dans les documents ne reçoivent
      aucun extrait. *Choix* : garder 0,70 (sûr, mais perd des réponses) ou baisser (plus de réponses, plus de
      risque d'extrait peu pertinent).
- [ ] **Q3. Critères d'export du Marketing** : wilaya, tranche d'âge et scores sont permis ; « sans épargne » est
      impossible. Est-ce acceptable ? Le fichier exporté contient le radical en clair : est-ce acceptable ?
- [ ] **Q4. Fichier d'export réservé à son auteur** et seuil de 15 clients : confirmer.
- [ ] **Q5. Études et Data** : l'explorateur est **agrégé seulement** (pas de lignes pseudonymisées) et sans la
      wilaya. Confirmer.
- [ ] **Q6. Flux mensuels** : l'application expose 12 mois, le dictionnaire de données en décrit 3. Lequel est
      juste ?
- [ ] **Q7. Modèles de langage** : le petit modèle local ne répond à aucune question chiffrée ; la démonstration
      dépend donc de la station. Faut-il prévoir un deuxième plan matériel ?

---

## 6. Demande à la banque (👤 → 🏦, ou via l'encadrante)

- [ ] **Photo de la façade du siège** (`frontend/public/facade-siege.jpg`) : demander l'autorisation écrite de
      l'utiliser. Sans autorisation, elle reste **hors de Git** (le dépôt est **public**).
- [ ] **Logo officiel** : l'interface utilise un emblème stylisé, pas le logo officiel. Demander si l'ajout est
      permis.
- [ ] Une fois l'accord reçu : me le dire (🤖). Je préparerai le commit de la photo.

---

## 7. Préparer la démonstration (👤 + 🤝)

Trois plans, du meilleur au plus sûr (détail : rapport v2, partie 15.8).

### 7.1 Plan A : modèle sur la station
**La veille** :
- [ ] 🤝 Station mise à jour, redémarrée, Tailscale et Ollama lancés, mise en veille désactivée.
- [ ] 👤 Refaire la liste de l'étape 2.3. Poser les 6 questions du scénario (7.4).
- [ ] 👤 Brancher le portable sur secteur ; fermer les programmes inutiles ; désactiver les mises à jour Windows
      automatiques pour ce jour-là.

**Le jour J, 30 minutes avant** :
- [ ] 🤝 `ollama run <modèle> "OK"` pour précharger ; `ollama ps` : `100% GPU`.
- [ ] 👤 Docker démarré, API et frontend lancés, « Moteur : Distant ».
- [ ] Les deux : ne rien d'autre n'utilise la station.

### 7.2 Plan B : portable seul
- [ ] Mode `mock` (réponses enregistrées, instantanées) :
  ```powershell
  uv run --no-sync --directory backend python scripts/dev_api.py --mock
  ```
- [ ] **Limite connue** : seules les questions des fichiers `backend/tests/fixtures/llm/` ont une réponse. Les
      exemples proposés dans le Copilot n'en ont pas tous. 🤖 À me demander : ajouter les réponses manquantes
      (étape 11.1).
- [ ] Le mode `local` (petit modèle) **ne répond pas aux questions chiffrées** : ne pas l'utiliser en démonstration.

### 7.3 Plan C : la vidéo (étape 8)

### 7.4 Scénario de démonstration (5 à 7 minutes)
Une question par famille, puis un refus et une révocation. **Chaque question doit avoir été testée la veille.**

| Ordre | Profil (mode démonstration) | À montrer |
|---|---|---|
| 1 | Direction : Nadia Amrani | Tableau de bord, carte par wilaya ; Copilot : « Combien de clients par segment ? » |
| 2 | Marketing : Mehdi Cherif | Constructeur de segments, demande d'export ; Copilot : une question chiffrée |
| 3 | Produits : Karim Benali (Épargne) | « Mon produit », ventes croisées ; **refus** : « Quelle est l'appétence moyenne pour le crédit moto ? », puis « Pourquoi ce refus ? » |
| 4 | Études : Tarek Slimani | Explorateur agrégé ; indiquer l'absence de bouton d'export |
| 5 | Audit : Sarah Haddad | Journal et vérification de la chaîne, **révocation** d'un compte, refus à la requête suivante |

- [ ] Répéter le scénario deux fois en entier, en chronométrant.
- [ ] Préparer la phrase d'ouverture : « Le LLM ne décide jamais des droits : des règles fixes vérifient chaque
      demande, et chaque action est journalisée. »
- [ ] Prévoir les réponses aux questions probables : pourquoi pas de SQL généré par le LLM ; que se passe-t-il si
      la station tombe ; comment le seuil de 15 clients est garanti ; pourquoi NSGA-II fait à peine mieux que le
      glouton (réponse honnête dans `MESURES.md`).

---

## 8. Enregistrer la vidéo de secours (👤)

- [ ] Outil : **Win + G** (Xbox Game Bar, intégré à Windows) ou OBS Studio.
- [ ] Résolution 1920×1080, micro vérifié, notifications Windows désactivées (mode « Ne pas déranger »).
- [ ] Fermer les onglets personnels ; utiliser uniquement `http://localhost:3000`.
- [ ] Filmer le scénario 7.4 **en mode station** si possible (Plan A), sinon en `mock`, et **le dire** dans la vidéo.
- [ ] Durée visée : 5 à 7 minutes. Visionner en entier.
- [ ] Copier la vidéo à **trois endroits** : le PC, une clé USB, un espace en ligne personnel (pas dans Git).

---

## 9. Écrire le rapport (👤)

Toutes les mesures sont dans [`MESURES.md`](MESURES.md). Plan proposé, avec la source de chaque partie :

| Partie | Contenu | Source |
|---|---|---|
| 1 | Contexte et objectifs (objectif 3 abandonné, validé par l'encadrante) | cahier, ADR 0019 |
| 2 | Architecture : familles, matrice, couche sémantique, authentification | rapport v2, ADR 0012 à 0021 |
| 3 | Sécurité : zéro confiance, anti-inférence, k-anonymat, journal chaîné | ADR 0013, 0016 ; `MESURES.md` |
| 4 | Optimisation de la matrice (NSGA-II, Z3) | ADR 0017 ; `MESURES.md` |
| 5 | RAG sécurisé | ADR 0018 ; `MESURES.md` |
| 6 | Interface par famille | `DESIGN.md`, `PLAN_P9_FRONTEND.md` |
| 7 | Évaluation : tableaux de `MESURES.md` | `MESURES.md` |
| 8 | Limites et perspectives | ci-dessous |

**À écrire honnêtement** (ce sont des résultats, pas des échecs) :
- [ ] Sur le corpus de test, NSGA-II (0,6176) fait à peine mieux que le glouton (0,6169), mais bien mieux que le
      hasard (0,4284).
- [ ] La recherche hybride n'apporte pas de gain mesurable sur 20 questions ; le seuil écarte 4 réponses sur 16.
- [ ] Le petit modèle local : 0 réponse chiffrée sur 32 ; d'où l'intérêt de la station.
- [ ] Le corpus de l'optimiseur est un brouillon tant que l'encadrante ne l'a pas validé.
- [ ] Les données sont synthétiques : les performances et la qualité des scores ne se transposent pas telles quelles.
- [ ] Limites de passage à l'échelle : journal relu en entier, historique anti-recoupement qui grossit.
- [ ] Les tests de bout en bout (Playwright) tournent en mode `mock`.

Pour chaque chiffre du rapport, **recopier la commande de `MESURES.md`** dans une annexe : le jury peut la refaire.

---

## 10. Remettre le dépôt en ordre (👤, avec moi pour les commandes sensibles)

État au 2026-12-21 : les branches `refonte/p9-frontend` et `refonte/p10-mesures` sont sur GitHub. **`main` sur
GitHub contient encore l'ancien projet** (historique sans lien avec le vôtre) ; `main` en local ne contient que P0
à P8.

- [ ] **Décider** : remplacer le `main` de GitHub par le projet actuel ? Ce geste écrase l'ancien historique visible.
      La précaution : garder l'ancien sur une branche `ancienne-version`. Dites-moi « oui, remplace main » et je
      le fais en trois commandes (🤖) :
      1. conserver l'ancien : créer la branche `ancienne-version` à partir de `origin/main` et la pousser ;
      2. fusionner `refonte/p10-mesures` dans `main` local (avance rapide) ;
      3. pousser `main` avec `--force-with-lease`.
- [ ] Vérifier sur GitHub que le dépôt **ne contient** : aucun fichier `.env`, aucune clé (`secrets/`), aucune photo,
      aucune adresse Tailscale. (Je peux le contrôler : « vérifie qu'aucun secret n'est dans Git ».)
- [ ] Vérifier que le **README** est lisible depuis la page GitHub et que l'installation fonctionne sur un PC
      neuf (déjà vérifiée le 2026-12-20 ; à refaire si les dépendances changent).
- [ ] Étiqueter la version rendue : « version-soutenance » (🤖 : `git tag`).
- [ ] Faire une **copie complète hors ligne** (clé USB) le dernier jour : dossier du projet **sans** `.env`, avec
      la base exportée si possible.

---

## 11. Travaux techniques restants (🤖 : à me demander, un par un)

Du plus utile au moins utile pour la soutenance.

- [ ] **11.1. Réponses enregistrées pour les exemples du Copilot.** Plusieurs boutons d'exemple (« Que veut dire… »,
      « Combien de clients par wilaya ? », ceux des Produits) n'ont pas de réponse en mode `mock`. Résultat : une
      démonstration sans la station sans message d'échec.
- [ ] **11.2. Rendre `indicateurs` obligatoire** dans le schéma de sortie du modèle. À décider : cela change un
      contrat figé (`semantic/requete.schema.json`), donc un schéma, un exemple et un test à mettre à jour ensemble.
      Gain possible : le petit modèle répond à des questions simples. À mesurer avant de conclure.
- [ ] **11.3. `npm audit`** : 2 vulnérabilités (1 élevée, 1 critique) signalées dans le frontend. À examiner :
      certaines corrections demandent de changer de version de Next.js.
- [ ] **11.4. Tests de bout en bout dans la CI** (GitHub Actions) : demande PostgreSQL, Neo4j et un navigateur
      dans le job. Non indispensable pour la soutenance.
- [ ] **11.5. ADR 0020** à mettre à jour (le frontend n'utilise ni Tailwind ni shadcn/ui).
- [ ] **11.6. Page « choix de matrice »** (`/aud/optimiseur/choix`) : proposée dans le plan, non faite.
- [ ] **11.7. Mesure du délai de calcul des groupes** de l'anti-recoupement (15 s au maximum) sur la vraie base.
- [ ] **11.8. Reprendre `CLAUDE.md`** : sa phrase « prochaine phase P9 » est périmée.

---

## 12. Liste de contrôle avant la soutenance (👤 + 🤝)

**Une semaine avant**
- [ ] Étapes 3 et 4 terminées, tableau de `MESURES.md` complet.
- [ ] Réponses de l'encadrante (étape 5) reçues et intégrées.
- [ ] Rapport relu par une personne extérieure au projet.
- [ ] Vidéo enregistrée et copiée à trois endroits.

**La veille**
- [ ] Scénario 7.4 joué deux fois sans erreur, en mode station puis en mode `mock`.
- [ ] Station, portable, chargeurs, câbles, adaptateur vidéo dans le sac.
- [ ] Mises à jour Windows reportées sur les deux PC.
- [ ] Le binôme sait qui allume quoi, dans quel ordre, et ce qu'on fait si la station ne répond pas.

**Le jour J**
- [ ] Station : allumée, branchée, veille désactivée, modèle préchargé, `ollama ps` en `100% GPU`.
- [ ] Portable : secteur, Docker démarré, API et frontend lancés, « Moteur : Distant ».
- [ ] Mode démonstration actif (`SGA_ENV=dev`).
- [ ] Un onglet de secours sur la vidéo.
- [ ] **Si la station ne répond pas dans les 2 minutes** : basculer sans discuter sur le Plan B (`mock`), puis le
      Plan C si besoin. Le tableau de bord, les pages d'audit et l'explorateur n'ont pas besoin du modèle.

---

## Ordre conseillé pour les prochains jours

1. **Aujourd'hui** : envoyer les questions de l'étape 5 et la demande de l'étape 6 ; décider de l'étape 10 ;
   demander l'étape 11.1 à Claude.
2. **Dès que le binôme est disponible** : étapes 1 et 2 (environ 1 h 30 à deux), puis étape 3 (une demi-journée, vous
   seul avec la station allumée).
3. **Ensuite** : étapes 4, 7 et 8, puis rédaction du rapport (étape 9).
4. **La dernière semaine** : étape 12.
