# CHECKPOINT : refonte, P0 à P8 dans `main` (local), P9 en cours (P9.0 à P9.3 poussées, P9.4 et P9.5 commitées, non poussées)

> À lire en premier dans une nouvelle session : le bloc « REPRISE : après P10 partielle » ci-dessous, puis `CLAUDE.md`, puis
> `docs/PLAN_REFONTE_V2.md` et les ADR 0012 à 0021. Les blocs plus bas sont l'historique.

## REPRISE : après P10 partielle (lire en premier), mis à jour le 2026-12-20

- Git : P9.6 commitée (`fa16ede`) sur `refonte/p9-frontend`. P10 (mesures, réorganisation de `docs/`, guide Tailscale,
  `docs/TODO.md`) commitée sur `refonte/p10-mesures`. **Les deux branches sont poussées** sur `origin` (dépôt public).
  **2026-12-21 : `main` fusionné (avance rapide) et poussé : `origin/main` = P0 à P10 partielle.** L'ancien projet est
  conservé sur la branche GitHub `ancienne-version` (ancien `main`, `8338631`).
- **À faire ensuite : lire `docs/TODO.md`** (étapes détaillées pour l'utilisateur et le binôme).
- Fait : [`MESURES.md`](MESURES.md), `backend/scripts/mesurer.py`, [`GUIDE_TAILSCALE.md`](GUIDE_TAILSCALE.md)
  (**jamais essayé avec la station**), [`README.md`](README.md) de `docs/`, documents dépassés dans `docs/archive/`,
  cahier des charges déplacé dans `docs/`.
- Constat : le modèle local `qwen2.5-coder:1.5b` ne répond à aucune des 32 questions chiffrées (il omet `indicateurs`).
  Piste, à décider : le rendre obligatoire dans le schéma de sortie (contrat).
- Vérifié : suite backend hors `tests/eval` verte avec bases, couverture 100 %, `ruff`, `lint-imports` ; benchmark
  `mock` 50/50 et 0 fuite. `tsc` et Playwright non relancés (frontend non modifié depuis `fa16ede`).
- Reste : benchmark sur la station (3 passes), vidéo de démonstration, rapport ; fixtures des questions d'exemple du
  Copilot ; `npm audit`.

## REPRISE : P10 (historique), mis à jour le 2026-12-20

**P9.6 faite, NON commitée** (accord à demander) sur `refonte/p9-frontend` (HEAD `416ee8b`, toujours non poussé).
- Formats `jj/mm/aaaa`, état « aucun résultat », fenêtres en `<dialog>` natif (focus gardé puis rendu), graphiques du
  Copilot décrits, `prefers-reduced-motion`, gris `--sga-subtle` assombri (contraste AA).
- Playwright : `npm --prefix frontend run e2e` (8 tests verts, Edge, mode `mock`, PostgreSQL et Neo4j démarrés). Il
  réutilise les serveurs déjà lancés. Le compte `o.djebbar` reçoit un mot de passe aléatoire, est révoqué puis réactivé.
  Non branché à la CI.
- `tsc` vert. `next build` non relancé (serveur `dev` en cours). Backend non modifié, tests backend non relancés.
- Contraste mesuré sur les pages principales, sans les états au survol ni la page de connexion.

**Reste** : en mode `mock`, plusieurs questions d'exemple du Copilot n'ont pas de fixture (« Que veut dire… », « Combien
de clients par wilaya ? », celles de PRD et une de DAT) ; `npm audit` signale des vulnérabilités (non corrigées) ;
puis P10. Ne pas supprimer `frontend/.next` pendant que `npm run dev` tourne.

## REPRISE : P9.6 (historique), mis à jour le 2026-12-20 au soir

Ce bloc suffit pour reprendre ; les suivants sont l'historique.

**Git**
- Branche `refonte/p9-frontend`, HEAD `416ee8b` (P9.4 et P9.5), **1 commit non poussé** : `origin` (dépôt **public**)
  s'arrête à `0354210` (P9.3). `main` local = P0 à P8. Ce fichier est modifié et non commité depuis `416ee8b`.
- Ne rien commiter ni pousser sans demande. `frontend/public/facade-siege.jpg` : **jamais dans Git** sans autorisation de la
  banque (`git add -A -- . ':!frontend/public/facade-siege.jpg'`).
- `origin/main` contient encore l'ancien projet : remplacement **pas décidé**.

**Fait en P9**
- Socle, DIR (`/tableau-de-bord`, `/carte`), AUD (`/audit/{journal,refus,comptes,revue,exports,front}`), PRD (`/produit`),
  DAT (`/etudes`), MKT (`/segments`, `/retention`, `/campagnes`).
- P9.5 côté serveur : `pep/mkt.py`, `pep/mkt_depot.py`, `semantique/export.py`, `16_mkt.sql`, rôle `sga_mkt`
  (contrat : `docs/contrats/api.md`, partie 5).

**Vérifié** : 1 338 tests verts, 0 échec, 213 ignorés sans base ; couverture 100 % sur les modules concernés ; intégration
PostgreSQL verte (159, Neo4j non lancé) ; `ruff`, `lint-imports`, `tsc`, `next build` verts ; parcours navigateur en `mock`.
Non vérifié : connexion par mot de passe, expiration du jeton, LLM `remote`, Playwright.

**Lancer** (depuis `pfe-copie`)
- `docker start sga-v2-postgres-1 sga-v2-neo4j-1`
- `uv run --no-sync --directory backend python scripts/dev_api.py --mock` (**redémarrer** une API lancée avant P9.5)
- `npm --prefix frontend run dev`, puis `http://localhost:3000`

**Pièges**
- Après un `next build`, **supprimer `frontend/.next`** avant `npm run dev` (OneDrive : `EINVAL readlink`, le serveur
  s'arrête). Jamais de build pendant que `dev` tourne (page sans style).
- Base antérieure à P9.5 : ajouter `SGA_MKT_PASSWORD` et `SGA_MKT_DSN` à `.env` (le compose les exige), appliquer
  `16_mkt.sql`, puis `ALTER ROLE sga_mkt LOGIN PASSWORD ...` (fait sur ce PC).
- Comptes : `u-mkt-01` est bloqué (essais anciens) ; utiliser `u-mkt-02` et `u-mkt-03`. La base locale garde la campagne
  « Essai de vérification ».
- Suite de tests longue (7 min) : la lancer en 3 parts parallèles avec un `COVERAGE_FILE` par part, puis `coverage combine`.
- Voir aussi les pièges du bloc « REPRISE : P9.4 » (limite 50 lignes, anti-inférence, CRLF/LF, `.env` à barres inverses).

**Reste à faire**
1. P9.6 : Playwright (connexion, une question par famille, un refus, une révocation), format algérien, badges de
   sensibilité, accessibilité, états vides. Plan d'abord.
2. P10 : benchmark sur la station (Tailscale), lenteur de l'anti-recoupement et du journal, rapport.
3. Petits restes : `/aud/optimiseur/choix`, ADR 0020 (ni Tailwind ni shadcn/ui), `npm audit`.

**Décisions en attente**
- Encadrante : critères d'export (wilaya, tranche d'âge, scores ; « sans épargne » impossible), radical en clair, seuil de
  15 et fichier réservé à l'auteur ; DAT agrégé seulement et sans la wilaya ; seuil du RAG ; corpus de l'optimiseur ;
  12 mois de flux exposés contre 3 au dictionnaire.
- Banque : photo du siège et logo.
- Utilisateur : pousser `refonte/p9-frontend` ; remplacer `origin/main`.

## REPRISE : P9.5 (historique)

- **P9.4 faite, NON commitée** (accord à demander) sur `refonte/p9-frontend` (HEAD `0354210`) : pages `/produit` (PRD) et
  `/etudes` (DAT), frontend seulement. `tsc` vert ; `next build` vert avant une dernière retouche d'une ligne (libellés d'axe).
  Vérifié en `mock` : `u-prd-01`, `u-prd-04` (sans score), `u-dat-01`, aucun blocage anti-recoupement observé sur ces parcours.
  Tests backend non relancés (aucun fichier backend modifié).
- **Écarts avec le rapport v2, à valider avec l'encadrante** : explorateur DAT **agrégé** (pas de lignes pseudonymisées :
  nouvelle route et règles de k-anonymat pour des lignes à définir) ; DAT ne voit pas la wilaya (champ de forme `exacte`
  dans `semantic/modele.yaml`, masqué par le mode GENERALISE) ; moto, location et pack sans modèle de score.
- Requêtes enregistrées DAT : `localStorage` du navigateur (définition seulement).
- **Ne pas lancer `next build` pendant que `npm run dev` tourne** : les deux écrivent dans `.next` (page sans style).
- **Suite : P9.5 MKT** (`/mkt/*`, plan d'abord), puis P9.6 et P10. Le bloc « REPRISE : P9.4 » ci-dessous reste valable
  pour Git, le lancement et les pièges.

## REPRISE : P9.4 (historique)

**Git**
- Branche `refonte/p9-frontend`, HEAD `0354210` (P9.3), poussée sur `origin` (dépôt **public**). Commits P9 : `1e53a86` (P9.0, P9.1,
  installation), `79f2404` (P9.2), `0354210` (P9.3).
- Ce fichier est modifié et **non commité**. Ne rien commiter ni pousser sans demande.
- `frontend/public/facade-siege.jpg` : **ne jamais commiter** sans autorisation de la banque (`git add -A -- . ':!frontend/public/facade-siege.jpg'`).
- `origin/main` contient encore **l'ancien projet** (historique sans ancêtre commun). Remplacement proposé (en gardant
  l'ancien sur une branche `ancienne-version`), **pas encore décidé** par l'utilisateur.

**Prochaine étape : P9.4, pages Produits (PRD) et Études (DAT)**. Aucun code écrit. D'abord un plan court et l'accord de
l'utilisateur. Attendu (rapport v2, partie 11 ; PLAN_REFONTE_V2, P9) : PRD = fiche produit, potentiel, ventes croisées,
répartition du score ; DAT = explorateur pseudonymisé, profilage, requêtes enregistrées, **sans bouton d'export**.
Vérifier d'abord ce que `/requete` permet réellement (indicateurs toujours agrégés, aucune ligne client), et la portée
produit des postes PRD (`policy/matrice.yaml`). Ensuite P9.5 (MKT, `/mkt/*`), P9.6 (qualité, Playwright), P10.

**Fait en P9**
- DIR : `/tableau-de-bord`, `/carte` (58 wilayas, positions saisies à la main). AUD : `/audit/{journal,refus,comptes,revue,front}`,
  routes `sga.pep.conformite`. Non faits : `/aud/exports` (avec P9.5), `/aud/optimiseur/choix`.
- Briques à réutiliser : `frontend/lib/requetes.ts` (`useRequete`, en série, cache 10 min), `components/Blocs.tsx`
  (`Bloc`, `Graphe`, `Reserve`, `Fenetre`), menu par famille dans `app/(app)/layout.tsx`, `middleware.ts` (matcher).

**Vérifié (P9.3)** : 1304 tests verts, 209 ignorés (intégration sans `SGA_TEST_DSN`) ; suite complète avec bases non
relancée depuis P9.0 à P9.3 (1481 verts avant P9.2). `tsc`, `next build` (avertissement connu de `jose`), navigateur en `mock`.

**Lancer** (depuis le dossier du dépôt ; `.claude/launch.json` du dossier parent : `sga-api-mock`, `sga-web`)
- `docker start sga-v2-postgres-1 sga-v2-neo4j-1`
- `uv run --no-sync --directory backend python scripts/dev_api.py --mock`
- `npm --prefix frontend run dev` puis `http://localhost:3000`

**Pièges**
- `requete` sans `limite` rend 50 lignes au plus (58 wilayas : `limite: 100`).
- Calcul des groupes anti-inférence : délai 15 s (flux mensuels lents). Base : 12 mois de flux exposés, le dictionnaire n'en
  décrit que 3 (à confirmer avec l'encadrante).
- L'historique anti-recoupement grossit à chaque ouverture d'un tableau de bord, et le journal est relu en entier par les
  pages d'audit : à mesurer en P10.
- OneDrive peut abîmer `frontend/.next` : le supprimer. `uv run --no-sync`. Fichiers en CRLF sur le disque (patcher avec
  `newline=''`), sauf `.sh`, `.sql`, `rag/**/*.md` en LF.
- Le `.env` de ce PC a des `\` dans le chemin de la clé : `uv run --env-file` échoue ici (utiliser `dev_api.py` ou charger en Python).
- Base locale : compte de Lila Bouzid bloqué depuis des essais anciens ; `python -m sga.iam reactiver` pour le rouvrir.

## 2026-12-20 : P9.3 faite (pages AUD)

Routes `sga.pep.conformite` (journal, vérification, refus, alertes, front), logique pure `sga.audit.consultation`, pages `frontend/app/(app)/audit/*`. Chaque consultation est auditée avant la lecture. Non faits : `/aud/exports` (P9.5), `/aud/optimiseur/choix`. Limite : le journal est relu en entier à chaque requête (à mesurer en P10). Suite : P9.4 (PRD et DAT).

## 2026-12-20 : P9.2 faite (tableau de bord et carte DIR)

Pages `/tableau-de-bord` et `/carte` (58 wilayas, carte schématique saisie à la main), export PDF par impression (non audité), requêtes en série avec cache de 10 min (`lib/requetes.ts`). Délai de calcul des groupes anti-inférence porté de 5 à 15 s (les flux mensuels prenaient 4,3 s et plus). Vérifié en `mock` avec un profil DIR et un refus de page pour PRD. À traiter : l'historique anti-recoupement grossit à chaque chargement du tableau de bord (à mesurer en P10) ; le Copilot expose 12 mois de flux, et non 3. Suite : P9.3 (AUD).

## 2026-12-20 : installation vérifiée sur une copie neuve (README réécrit)

`graph-seed` plantait (dossiers `semantic/` et `rag/` absents du conteneur : montés dans le compose) ; `backend/scripts/installer.py` crée les comptes et ingère le corpus ; `rag/corpus` forcé en LF ; `.env` généré avec des `/`. P9.0 et P9.1 commitées. La photo `frontend/public/facade-siege.jpg` n'est pas dans Git (autorisation à obtenir).

## Historique : 2026-12-20, P9.0 et P9.1 (commitées depuis)

**État** : branche `refonte/p9-frontend` (partie de `main` 5ce9b46), rien de commité, rien poussé. Commit de P9.0 et
P9.1 proposé à l'utilisateur, **pas encore accordé**. Non suivis à ne pas oublier : `docs/DESIGN.md`,
`docs/PLAN_P9_FRONTEND.md`, `docs/maquettes/` (deux maquettes rejetées), `frontend/`.

**Direction visuelle validée** : maquettes `sga-copilot-maquette`
(connexion V4 avec sa photo, gabarit d'`index.html`). Consigne de l'utilisateur : reprendre le design, **réécrire le
contenu d'après le projet** (ne rien afficher que le projet ne fait pas). Elles remplacent la partie visuelle de
`PLAN_P9_FRONTEND.md`.

**Fait**
- P9.0 : `POST /requete` (chaîne de `/ask` sans LLM, audit `origine = requete`, 60/min), `GET /mes-acces`
  (`pep/copilote/mes_acces.py`), `GET /mes-questions` (`audit/historique.py`, rôle `sga_auditor`, `SGA_AUDITOR_DSN`
  ajouté à `.env.example`, au compose et au `.env` local). Contrat `api.md` à jour. Pas de favoris.
- P9.1 : `frontend/` (Next.js 14, TanStack Query, ECharts, Montserrat local, TypeScript 5 : la 7 casse Next 14).
  Connexion, accueil, Mes accès, Mes questions, Copilot, refus avec « Pourquoi ? ». CSS des maquettes, ni Tailwind ni
  shadcn/ui (**ADR 0020 à mettre à jour**, avec l'ordre DIR/AUD/PRD/DAT/MKT).
- `backend/scripts/dev_api.py [--mock]` : lance l'API avec `../.env` (`uv run --env-file` lit mal les chemins Windows).

**Vérifié** : suite backend 1272 verts, couverture 100 %, 209 ignorés (dont l'intégration PostgreSQL, faute de
`SGA_TEST_DSN`), 1 échec : `test_les_fichiers_du_corpus_sont_en_lf` (`rag/corpus` en CRLF sur le disque, LF dans Git ;
fichiers non modifiés par P9). `next build` et `tsc` verts avant les dernières retouches, `tsc` vert après.
Dans le navigateur, profil DIR `n.amrani` en `--mock` : connexion par profil de démonstration, réponse chiffrée avec
graphique sur la vraie base, refus et explication.

**Pas vérifié** : connexion par mot de passe, familles MKT/PRD/DAT/AUD, extraits documentaires et explication avec
document de politique, expiration du jeton (rafraîchissement), Playwright.

**Lancer** (depuis `pfe-copie`, voir `frontend/README.md`)
- `docker start sga-v2-postgres-1 sga-v2-neo4j-1`
- `uv run --no-sync --directory backend python scripts/dev_api.py --mock`
- `npm --prefix frontend run dev` puis **`http://localhost:3000`** (pas 127.0.0.1 : Next réécrit l'hôte, cookies différents)

**À savoir**
- Le modèle local `qwen2.5-coder:1.5b` a refusé « Combien de clients par segment ? » (« aucun indicateur chiffré ») :
  démonstration avec le modèle de la station (`remote`).
- L'image Docker de l'API est périmée (`sga-v2-api-1` arrêtée).
- `npm audit` signale des failles : à examiner avant P10.
- Photo du siège et logo : autorisation à demander avant toute publication (`DESIGN.md` 10.6).

**Reste** : P9.2 (tableau de bord DIR avec `/requete` : indicateurs, carte par wilaya, flux de janvier à mars seulement,
export PDF), puis P9.3 AUD (routes `/aud/journal*` à écrire), P9.4 PRD et DAT, P9.5 MKT, P9.6 qualité.

## Historique (dépassé) : 2026-12-20 matin, P9 pas commencée

- `main` sur `5ce9b46`, rien poussé. Aucune ligne de code P9, aucune branche `refonte/p9-frontend`.
- Non commités : `docs/DESIGN.md` (brief complet pour un designer), `docs/PLAN_P9_FRONTEND.md`, `docs/maquettes/`.
- **Direction visuelle NON validée.** Deux maquettes rejetées par l'utilisateur. La partie visuelle de
  `PLAN_P9_FRONTEND.md` (sections 2 à 4 et l'apport visuel de la section 5) et `maquettes/p9_maquette.html`
  ne sont pas à reprendre. Attentes : `DESIGN.md` section 10.
- Le plan fonctionnel du bloc « REPRISE : P9 » ci-dessous reste validé. P9.0 (backend : `/mes-acces`,
  `/mes-questions`, `POST /requete`) ne dépend pas du design et peut commencer.

## REPRISE : P9 (frontend), plan validé par l'utilisateur le 2026-12-19

**État** : `main` = P0 à P8 (`afdb1cd`), arbre propre, rien poussé. Aucune branche P9 créée : la première chose à faire est `git switch -c refonte/p9-frontend`. `frontend/` ne contient qu'un README. Node 26 et npm 11 sont installés (**npm, pas pnpm**, décision de l'utilisateur ; le README de `frontend/` cite pnpm : à corriger). Dernière suite complète : 1470 verts, 100 %.

**Routes de l'API qui existent** : `/ask`, `/health`, `/etat-llm` (`main.py`) ; `/auth/connexion|rafraichir|deconnexion`, `/.well-known/jwks.json`, `/auth/demo/profils|session` (dev), `/moi`, `/aud/comptes`, `/aud/comptes/{sub}/revocation`, `/aud/revues/{campagne}`, `/aud/revues/{campagne}/{sub}` (`auth/routes.py`).
**Routes du contrat `docs/contrats/api.md` qui n'existent PAS** : `/mes-acces`, `/mes-questions`, `/aud/journal`, `/aud/journal/verification`, `/aud/refus`, `/aud/alertes-inference`, `/aud/exports`, `/aud/optimiseur/front|choix`, tout `/mkt/*`.

**Décisions validées (ne pas rediscuter)**
1. **Nouvelle route `POST /requete`** : prend une requête sémantique JSON déjà formée et passe par la même chaîne que `/ask` (validation, PDP, compilation, contrôle du SQL, anti-inférence, audit) **sans le LLM n° 1**. Raison : un tableau de bord ne doit pas dépendre d'un LLM lent ou arrêté. À ajouter au contrat `api.md` dans le même commit.
2. **Ordre modifié** par rapport à l'ADR 0020 (DIR, MKT, AUD, PRD, DAT) : **DIR, AUD, PRD, DAT, puis MKT en dernier** (MKT demande `/mkt/*`, les exports à double validation et les questions ouvertes 7 et 12 du rapport). Si le temps manque : « trois familles bien faites » = DIR, AUD, PRD. À consigner dans l'ADR 0020.
3. Next.js 14 (celui de l'ADR), TypeScript, Tailwind, shadcn/ui, TanStack Query, ECharts. **Proxy `/api/*` de Next vers FastAPI** (cookies `HttpOnly` sans CORS), middleware qui vérifie le jeton avec le JWKS, jamais de `localStorage`, sélecteur de profils seulement si `SGA_ENV=dev`. Le front ne tourne pas dans Docker (budget mémoire), `npm run dev`.

**Découpage (un commit par sous-étape, suite verte à chaque fois, accord avant fusion, ne rien pousser)**
- **P9.0 backend minimal** : `/mes-acces`, `/mes-questions`, `POST /requete`, tests (purs 100 % et intégration).
- **P9.1 socle** : projet Next, proxy, connexion et sélecteur dev, middleware JWKS, mise en page par famille (une couleur par famille), panneau Copilot, état du LLM, Mes accès, refus avec « Pourquoi ? » (champ `reference` de `/ask`, voir api.md section 4), signalement des groupes masqués, accueil par poste.
- **P9.2 DIR** : tableau de bord (KPI), carte par wilaya, comparatifs, flux mensuels, export PDF.
- **P9.3 AUD** : d'abord les routes manquantes (`/aud/journal`, `/aud/journal/verification`, `/aud/refus`, `/aud/alertes-inference`, `/aud/optimiseur/front` qui lit `reports/phase7_front.json` selon `docs/contrats/front.schema.json`), puis les pages : journal et chaîne, refus par motif, alertes, comptes et révocation, revue des accès, front de Pareto.
- **P9.4 PRD puis DAT** : fiche produit, potentiel, ventes croisées ; explorateur pseudonymisé sans bouton d'export.
- **P9.5 MKT** : `/mkt/*` et pages (en dernier).
- **P9.6 qualité** : format algérien (DZD, `jj/mm/aaaa`), badges de sensibilité, accessibilité, états vides, Playwright en mode `mock` (connexion, une question par famille, un refus, une révocation).
**Critère de fin** : une démonstration de bout en bout par famille, en mode `mock` puis `remote`.

**À savoir avant de coder** : le contrat de réponse de `/ask` est dans `docs/contrats/api.md` section 4 (`statut` ok, refus ou erreur ; `outil` donnees ou document ; `reference` sur les refus ; `groupes_masques`). Les graphiques sont déjà fabriqués par le serveur (`option_echarts`) : le front ne fait que les afficher. L'image Docker de l'API est périmée (`docker compose -p sga-v2 --env-file ..\.env --profile light up -d --build api`) ; le mot de passe Neo4j est `SGA_NEO4J_PASSWORD` dans `.env`. Le seuil de similarité du RAG (0,70) reste à décider avec l'encadrante. Les pièges de P8 (OneDrive, `--no-sync`, CRLF, jamais `ruff format` sur tout `src`) restent valables pour le backend.

**Pour reprendre** : (1) lire ce bloc, `CLAUDE.md`, `docs/PLAN_REFONTE_V2.md` (P9), l'ADR 0020, `docs/contrats/api.md` et `jeton.md` ; (2) `git status` (propre) et `git log --oneline | head -3` (attendu : le commit de ce checkpoint, puis `afdb1cd`, sur `main`) ; (3) créer la branche et commencer par P9.0 ; (4) finir chaque sous-étape par les commandes pour la lancer et la tester sur son PC (règle de l'utilisateur).

## P8.6 faite : P8 terminée et fusionnée dans `main` (33b4d56, avance rapide, rien poussé)

**Réalisé** : `rag/evaluation/questions.json` (30 questions : 10 de réglage dont 2 hors corpus, 20 de mesure dont 4 hors corpus), `sga.rag.evaluation` (pur, 100 % : rappel@4, MRR, exactitude, `regler_seuil` = milieu des seuils optimaux, rapport), `python -m sga.rag evaluer [--sortie F]` (SGA_RAG_DSN lecteur, embeddings selon `EMBED_MODE`, trois modes : hybride, texte, vecteur ; écrit `reports/phase8_eval.json`), `rechercher(..., mode=)`. **Résultats réels** (nomic-embed-text, corpus brouillon ingéré dans la base `sga` locale avec ce modèle) : hybride rappel@4 0,94, MRR 0,89 ; plein texte 0,94 / 0,87 ; vecteurs 1,00 / 0,88. Seuil réglé 0,70 (`SEUIL_DEFAUT`), qui écarte 4/4 questions hors corpus mais perd 4 positives sur 16 à la mesure : les similarités du modèle sont serrées (0,61-0,81 le bon document, 0,58-0,68 hors corpus). **L'hybride n'apporte pas de gain mesurable ici** : à dire tel quel dans le rapport (ADR 0018, section Mesure). **Décision à prendre avec l'encadrante** : seuil plus bas (répondre plus, quitte à citer un extrait peu sûr) ou 0,70 ; refaire la mesure avec le corpus validé. Rapport relançable : `SGA_RAG_DSN=... uv run --no-sync python -m sga.rag evaluer`. **Suite** : P9 (frontend) et P10 (mesures). L'image Docker de l'API est périmée (`up -d --build api`).

## P8.5 faite (définitions et explication des refus)

**Réalisé** : `sga.rag.explication` (pur, 100 %) : tables `INDICATEUR_DOCUMENT` (indicateur -> `dico-*`, `nb_clients` exclu) et `MOTIF_DOCUMENT` (motif -> `politique-<motif>`), `definitions()` (coupées à 450 caractères, visibles du profil seulement), `reference_politique()`. `decrire`/`traduire` prennent `definitions=` (section « Définitions métier » du prompt n° 1, indicateurs visibles seulement) ; `interpreter(..., corpus=)` ; `reponse_refus(..., reference=)` ; l'audit `copilote_refus` garde l'identifiant (`reference`), jamais le texte. Contrat : `api.md` section 4. Suite complète : 1456 verts, 100 %. Un poste PRD voit dans la définition du taux de détention les noms des autres produits (accepté). **Reste : P8.6** (30 questions, rappel@4, MRR, réglage du seuil sur 10 et mesure sur 20, ADR 0018, plan).

## P8.4 faite (branchement dans /ask)

**Réalisé** : `question_documentaire()` (`sga.semantique.validation`) ; `interpreter` lève `QuestionDocumentaire` ; `Copilote._repondre_documents` (paramètre `documents: Documents | None`) ; `sga.pep.copilote.documents` (protocole, `contexte_de`, `references`, `reponse_documents`) et `documents_pg.DocumentsPg` (pool lecteur, embeddings ; `LlmError` -> 503 `llm_indisponible`, base -> 503 `documents_indisponible`) ; `wiring.get_copilote` branche `DocumentsPg(settings.rag_dsn, build_embedder, corpus)`. Audit `copilote_document` (identifiants des extraits, jamais le texte) ; résultat inutilisable -> `statut = erreur`, `copilote_refus` `document:fuite` ou `document:modele`. Aucun document pertinent = `ok` avec `extraits` vide. Contrat : `docs/contrats/api.md` section 4. Suite complète : 1432 verts, 100 %.
**AUD (décidé par l'utilisateur, fait après le commit P8.4)** : contexte de données vide -> pas d'appel au LLM, la question va directement aux documents ; sans document pertinent (ou sans `documents`), le refus `rbac` / `contexte_vide` reste : les fixtures du benchmark P6.7 sont inchangées. **Reste : P8.5** (définitions du dictionnaire dans le prompt du LLM n° 1, explication des refus par table `motif` -> `politique-<motif>`) **et P8.6** (évaluation, seuil, ADR 0018). L'image Docker de l'API est périmée : `up -d --build api` avant un essai HTTP.

## P8.3 faite (recherche hybride)

**Réalisé** : `sga.rag.fusion` (pur, 100 % de branches : RRF k = 60, `appliquer_seuil`, `verifier_modele`, `ensure_visible`, erreurs `ExtraitNonVisible` et `ModeleIncompatible`, `Contexte`, `Extrait`) et `sga.rag.recherche.rechercher(conn, question, contexte, embedder, corpus, seuil=, limite=, candidats=)` -> `Resultat(extraits, pertinent, candidats)`. `conn` = connexion `sga_rag_reader` (`settings.rag_dsn`) ; le contexte est posé par `set_config` local à la transaction ; plein texte en OU (`replace(plainto_tsquery, ' & ', ' | ')`), 20 + 20 candidats, fusion, modèle, `ensure_visible`, seuil, 4 extraits. Question vide = aucun accès à la base. **`SEUIL_DEFAUT` = 0,5 est provisoire, jamais mesuré** (à régler en P8.6). `ensure_visible` lève une erreur : P8.4 doit la journaliser. Suite complète : 1419 verts, 100 %. Tests : `tests/rag/test_recherche.py`, `tests/integration/test_recherche_pg.py`. Piège : variable Neo4j = `SGA_NEO4J_PASSWORD` dans `.env`. **Reste : P8.4 à P8.6** (le bloc ci-dessous décrit la reprise à P8.3, déjà réalisée).

## REPRISE : P8.3 (historique)

**État** : `main` = P0 à P7 (P7 fusionnée en avance rapide, `ba748a3`, rien poussé). Branche de travail **`refonte/p8-rag`** (depuis `main`), arbre propre : **P8.1 (`db0df8b`) et P8.2 (`44dbb55`) commitées**.
Dernière suite complète (PostgreSQL et Neo4j) : 1389 verts, couverture 100 %, `ruff` et `lint-imports` (5 contrats) verts. Plan P8 validé par l'utilisateur le 2026-12-19 (découpage P8.1 à P8.6 ci-dessous, un commit par sous-étape, accord avant fusion, ne rien pousser).

**Plan de P8** : P8.1 corpus et contrat (fait) ; P8.2 stockage RLS et ingestion (fait) ; **P8.3 recherche hybride (à faire)** ; P8.4 branchement de `outil=document` dans `/ask` ; P8.5 définitions dans le prompt du LLM n° 1 et explication des refus ;
P8.6 évaluation (30 questions, rappel@4, MRR) et documents (ADR 0018, plan, checkpoint). Détail : `docs/PLAN_REFONTE_V2.md` (P8, « Réalisé en P8.1 / P8.2 »), `docs/RAPPORT_EXPERT_REFONTE_2.md` partie 9, ADR 0018.

**Ce qui existe (P8.1 et P8.2)**
- `rag/corpus/*.md` : 40 documents (en-tête YAML : `id`, `titre`, `categorie`, `familles`, `rang` 0 à 4, `produit`, `motif`, `canari`, `version`), contrat `rag/document.schema.json`. Corpus **brouillon** de l'assistant, à valider avec l'encadrante.
  Rang 0 = AUD (habilitation 0) : 7 documents `politique-<motif>` (rbac, abac, mls, ucon, k_anonymat, finalite, inference, visibles des 5 familles) et 3 `ctrl-*` (AUD seul). 8 fiches `fiche-detail-<produit>` visibles du seul poste PRD de ce produit. Phrases-témoins `CANARY-…` sur tout document non visible des 4 familles de données.
- `sga.rag.corpus` : `charger_corpus()`, `Document` (dataclass gelée) avec **`visible_par(famille, habilitation, produit)`** (règle de visibilité : famille dans `familles`, `rang <= habilitation`, produit égal si le document en porte un) et `somme`.
- `sga.rag.decoupe.decouper(document)` : extraits de 800 caractères au plus, titre en tête. `sga.rag.ingestion.ingerer(conn, documents, embedder, tout=)` et `vecteur_sql(v)` (littéral pgvector). `python -m sga.rag ingerer [--tout] [--a-blanc]`.
- `infra/postgres/init/15_rag.sql` : tables `rag.document` (`id, titre, categorie, familles text[], rang, produit, motif, canari, version, somme`) et `rag.extrait` (`id, id_document, ordre, texte, tsv` tsvector français généré, `embedding vector(768)`, `embed_model`),
  index GIN et HNSW (`vector_cosine_ops`). **RLS forcée** : `sga_rag_reader` ne lit que ce que `rag.contexte_famille()`, `rag.contexte_habilitation()`, `rag.contexte_produit()` (lus dans `current_setting('sga.famille' | 'sga.habilitation' | 'sga.produit', true)`) autorisent ; contexte absent ou inconnu = 0 ligne (échec fermé).
  Un extrait hérite de la visibilité de son document. Droits : le lecteur ne lit que `rag.*` et n'écrit rien ; `sga_rag_writer` voit et écrit tout ; les autres rôles n'ont aucun accès.
- Tests : `tests/rag/` (purs), `tests/integration/test_rag_pg.py` (24 tests : la RLS rend exactement `visible_par` pour chaque famille et chaque produit, canaris, droits, ingestion, commande). `15_rag.sql` est dans `SQL_FILES` du conftest d'intégration.

**À faire en P8.3** (`sga.rag.recherche`, `tests/rag/test_recherche.py`, `tests/integration/test_recherche_pg.py`) :
- Entrée : une question (texte) et un contexte `(famille, habilitation, produit)` venu du jeton (jamais du LLM) ; la connexion lecteur (`sga.connexions.connexion(dsn)` / `pool`, DSN `settings.rag_dsn`) ouvre une transaction, fait `SELECT set_config('sga.famille', %s, true)` (idem habilitation et produit), puis cherche.
- Recherche hybride : 20 meilleurs en plein texte (`tsv @@ plainto_tsquery('french', ...)`, `ts_rank`) et 20 meilleurs par similarité (`embedding <=> %s::vector`, embedding de la question avec `embedder.embed([q], "query")`), **fusion par rang réciproque (RRF, k = 60)**, 4 extraits au plus.
- **Seuil de similarité** : sous le seuil, résultat « aucun document pertinent ». Le seuil se règle en P8.6 sur 10 questions et se mesure sur 20 autres ; en P8.3, le rendre configurable (constante par défaut + paramètre), sans mesure.
- Ne jamais comparer des vecteurs de modèles différents : refuser (ou filtrer) si `embed_model` d'un extrait diffère de `embedder.model`.
- **`ensure_visible`** (3ᵉ niveau, en Python, indépendant de la RLS) : relire les documents des extraits retournés (`id_document` -> `Document` du corpus) et refuser tout extrait dont `visible_par` est faux (lever une erreur, ne pas filtrer en silence, et le journaliser plus tard en P8.4).
- Pur et testable sans base : la fusion RRF, le seuil, `ensure_visible`. Ajouter ces modules à `--cov` dans `pyproject.toml` (aujourd'hui seuls `sga.rag.corpus` et `sga.rag.decoupe` y sont : `ingestion` et `cli` dépendent de la base).
- Les embeddings en mode `mock` ne prouvent aucune pertinence : tester la mécanique (RRF, RLS, seuil) avec `MockEmbedder`, jamais le rappel ni la MRR.

**Décisions déjà prises avec l'utilisateur (ne pas rediscuter)** : réponse documentaire = **extraits cités sans LLM** (déterministe, pas de LLM n° 2) ; rang 0 pour AUD ; filtrage par produit pour les fiches détaillées de PRD ; corpus rédigé par l'assistant, brouillon ; seuil réglé sur 10 questions et mesuré sur 20 (pas sur le même jeu) ; audit `copilote_document` = identifiants des extraits, jamais le texte (P8.4) ;
chaque motif de refus du PDP correspond à un document `politique-<motif>` fixe, par table de correspondance, pas par recherche (P8.5) ; définitions du dictionnaire injectées dans le contexte du LLM n° 1 sans changer son contrat de sortie (P8.5).

**Pour la base Docker locale** : le script 15 est appliqué à la base `sga` (idempotent ; sinon `Get-Content infra\postgres\init\15_rag.sql | docker exec -i sga-v2-postgres-1 psql -U sga -d sga`), mais **aucun document n'y est ingéré**. Ingestion réelle :
`ollama pull nomic-embed-text` puis, avec `SGA_RAG_WRITER_DSN=postgresql://sga_rag_writer:<mot de passe>@127.0.0.1:5432/sga` dans le shell, `uv run --no-sync python -m sga.rag ingerer` (en dev, `EMBED_MODE=mock` pour tester la mécanique). Changer de modèle d'embedding réingère tout automatiquement.
Tests d'intégration : `SGA_TEST_DSN=postgresql://sga:<POSTGRES_PASSWORD de .env>@127.0.0.1:5432/postgres` (base jetable créée par test, rien n'est touché dans `sga`).

**Pièges** : `uv run --no-sync` partout (OneDrive verrouille `.venv`) ; **fichiers du dépôt en CRLF sur le disque** (patcher en lisant et écrivant avec `newline=''`) ; ne jamais lancer `ruff format` sur tout `src` ou `tests` (reformate des dizaines de fichiers : ne formater que les fichiers touchés) ;
titres YAML contenant `: ` entre guillemets ; `sga.rag` ne peut pas importer `sga.llm.{client,factory,traduction,mock,wiring}` (contrat import-linter `rag-sans-generation`, seul `sga.rag.cli` est ignoré ; `sga.llm.embed` est permis) ;
aucune ligne de plus de 100 caractères ; les fichiers `.sql` et `.sh` restent en LF ; la console Windows affiche mal les accents des sorties (cosmétique : `PYTHONUTF8=1` pour un sous-processus) ; commits terminés par le `Co-Authored-By` du modèle en cours ; pas de test qui ne peut pas échouer.

**Pour reprendre** : (1) lire ce bloc, `CLAUDE.md`, la partie P8 de `docs/PLAN_REFONTE_V2.md`, l'ADR 0018 ; (2) `git status` (propre) et `git log --oneline | head -3` (attendu : `44dbb55` sur `refonte/p8-rag`) ; (3) `cd backend ; uv run --no-sync pytest tests/rag -q` ;
(4) proposer un plan court de P8.3 (fichiers, signatures, tests) si l'utilisateur ne l'a pas déjà validé ; (5) finir la sous-étape par les commandes pour la lancer et la tester sur son PC (règle de l'utilisateur).

## Bilan de P7 (historique, P7 est fusionnée dans `main`)

**État à la fin de P7** : P7.1 à P7.6 commitées sur `refonte/p7-optimiseur`, **fusionnée dans `main` en avance rapide (`ba748a3`)**, rien poussé ; la branche peut être supprimée.
Suite de l'optimiseur : 79 tests verts, 100 % de branches sur `sga.optimiseur`, `ruff` et `lint-imports` (4 contrats) verts. Dernière suite complète avec PostgreSQL et Neo4j : fin de P6.8 (P7 ne touche pas à la base).

**Ce que P7 a livré** (détail : `docs/PLAN_REFONTE_V2.md`, ADR 0017) :
- `sga.optimiseur` : `corpus`, `espace` (26 gènes, 5,0e11 matrices), `couverture`, `objectifs`, `reference`, `nsga` (pymoo, graine 42, 100 x 200), `comparaison` (aléatoire, glouton, hypervolume), `front` (Z3, JSON, proposition), `cli`.
- Commandes (depuis `backend`, sans base ni Docker) : `uv run --no-sync python -m sga.optimiseur front` (43 s, écrit `reports/phase7_front.json`, ignoré par Git),
  `uv run --no-sync python -m sga.optimiseur proposer ID` (écrit `reports/matrice_proposee_ID.yaml` ; ne touche jamais `policy/matrice.yaml`), `uv run --no-sync pytest tests/optimiseur -q`.
- **Résultats** : 100 solutions toutes prouvées par Z3 ; matrice actuelle (0,920 ; 704 ; 15) dominée (ex. 1,0 ; 414 ; 9). Hypervolume : NSGA-II 0,6176, glouton 0,6169, aléatoire 0,4284.
  **Le glouton est presque aussi bon** (problème quasi séparable) : le dire tel quel dans le rapport. Mutation réglée à ~3 gènes par individu (essais sur graines 42 et 1).
- Corpus de 89 questions = **brouillon** à valider avec l'encadrante ; la couverture en dépend. Question ouverte n° 8 (optimiseur hors ligne, écart au cahier) toujours à valider.
- Décisions actées : pas de gènes par produit pour PRD ; pas de bits d'export ; AUD, IDENTIFIANT, flux de MKT et PRD, portée de PRD fixes ; une proposition n'est jamais appliquée automatiquement.

**Suite** : P8 en cours (voir « REPRISE : P8.3 »), puis P9 (frontend ; la page AUD du front de Pareto lit `docs/contrats/front.schema.json`) et P10 (mesures).

**Pièges** : `uv run --no-sync` partout (OneDrive verrouille `.venv`) ; ne jamais lancer `ruff format` sur tout `src` ou `tests` (reformate des dizaines de fichiers sans rapport : ne formater que les fichiers touchés) ;
`yaml` n'existe que dans le venv du backend ; fichiers `.sql` et `.sh` en LF ; commits terminés par le `Co-Authored-By` du modèle en cours ; aucune ligne de plus de 100 caractères ; la console Windows affiche mal les accents des commandes (cosmétique).

**Pour reprendre** : (1) lire ce bloc, `CLAUDE.md`, `docs/PLAN_REFONTE_V2.md` (P7 puis la phase visée) ; (2) `git status`, `git log --oneline | head -8` (attendu : P7.5 `5ed1ca3` puis le commit P7.6 sur `refonte/p7-optimiseur`) ;
(3) `cd backend ; uv run --no-sync pytest tests/optimiseur -q --no-cov`.

## 0. P6 (terminée et fusionnée) : historique et décisions

### Décisions prises avec l'utilisateur (2026-12-18), à ne pas rediscuter
1. **Le compilateur lit les tables `core.*` et `ref.*` avec de vraies jointures** (option B), pas la vue `copilot.client_360`.
   Neo4j fournit les chemins (`shortestPath` sur `JOINT_AVEC`). Conséquence à faire en P6.4 : donner à `sga_app_reader` **et**
   à `sga_inference` le `SELECT` sur `core.client`, `core.client_produit`, `core.client_score`, `core.mouvement_mensuel` et `ref.*`
   (**jamais** `core.client_identite`, le radical), et modifier l'ADR 0014. La vue `client_360` reste pour les tableaux de bord de P9.
   Les 12 mois de `core.mouvement_mensuel` sont exposés (le groupe FLUX gouverne l'accès), alors que le catalogue n'en décrit que 3.
2. **Reportés après P6** : les exports MKT (`/mkt/*`, questions 7 et 12 ouvertes), `/mes-questions`, et la recherche documentaire
   (le RAG dépend de l'ancien PDP ; P8 le recâble). D'ici là, `outil=document` répond `document_indisponible`.
3. **Un commit par sous-étape** (P6.1 à P6.8) sur la branche `refonte/p6-semantique`, chacun avec la suite verte ; fusion dans `main`
   à la fin, avec l'accord de l'utilisateur. Les commits se terminent par la ligne `Co-Authored-By` du modèle en cours (Sonnet 5.5 depuis P6.2).

### État de la branche `refonte/p6-semantique`
- **P6.1 commitée (`c35335c`)** : `semantic/modele.yaml`, contrat `semantic/modele.schema.json` (+ exemple, `test_contrats.py`, README
  des contrats), chargeur `sga.semantique.modele` (100 % de branches), contrat import-linter `sga.semantique` et `sga.securite` sans LLM,
  `--cov=sga.semantique` ajouté dans `pyproject.toml`.
- **P6.2 commitée (`8136af8`)** : graphe généré (`sga.graph.semantique`), 12 tests d'intégration + lignes pures.
- **P6.3 commitée (`c3fe258`)** : `sga.semantique.{contexte,validation}` (100 % de branches), `sga.llm.traduction` (prompt n° 1 : `decrire`, `traduire`),
  fixtures `tests/fixtures/llm/traduction.json`, test d'équivalence contexte pur / Neo4j (5 familles). Exemple corrigé : `tri.champ` = clé du résultat
  (`taux_detention_epargne`). Le prompt ne cite aucun nom du modèle hors contexte visible.
- **P6.4 commitée (`d3058b9`)** : `sga.semantique.compilateur` (`compiler(requete_validee, modele, k, modes=, chemin=)` -> `Compilation` : `sql`, `params`
  nommés `%(pN)s`, `colonnes` (axes, indicateurs, `n`), `groupes_sql`, `masques_sql`, `relations`), 100 % de branches ; `14_lecture_semantique.sql`
  (SELECT sur `core.*` hors `client_identite` et `ref.*` pour `sga_app_reader` et `sga_inference`) ; ADR 0014 modifié ;
  `tests/integration/test_compilateur_pg.py` (résultats comparés à la vue `client_360`, dernier calcul, masques) ; `scripts/essai_compilateur.py`.
  **Écarts au plan, à connaître pour P6.5 et P6.6** :
  - « dernier calcul » s'écrit `NOT EXISTS (... date_calcul > ...)` : le SQL compilé ne contient **aucun** MIN ni MAX ; le contrôle P6.5 peut donc refuser
    MIN et MAX sans exception (le plan prévoyait `MAX(date_calcul)`). Il devra en revanche accepter ce `NOT EXISTS` (sous-requête sur la même table de scores).
  - Les paramètres sont **liés** : `psycopg` exécute `sql` avec `params` ; `SourceGroupesPg.groups` et `SqlExecutor` n'acceptent pas encore de paramètres
    (`conn.execute(sql)`) : à étendre en P6.6. Un dict avec des clés inutilisées est accepté (les trois textes partagent `params`).
  - `masques_sql` est une sous-requête (`SELECT COUNT(*) FROM (... HAVING ... < k)`) : le contrôle P6.5 doit prévoir ce cas ou la lancer hors contrôle.
  - `LEFT JOIN` partout : un client sans mouvement forme un groupe `mois = NULL` si l'axe `mois` est demandé (aucun cas dans le jeu synthétique).
  - Les rôles `sga_app_reader` et `sga_inference` voient les quasi-identifiants exacts de `core.client` ; la restriction est faite par PDP, validation et compilateur.
  - Une base déjà créée n'a pas le script 14 : `Get-Content infra\postgres\init\14_lecture_semantique.sql | docker exec -i sga-v2-postgres-1 psql -U sga -d sga` (ou `down -v`).
- **P6.5 commitée (`3d86c8d`)** : `sga.semantique.controle` : `controler(compilation, modele, k, max_lignes=1000)` lève `ControleRefuse(code, detail)`.
  Il **relit** le SQL compilé avec sqlglot, indépendamment du compilateur, sur les trois textes. Il impose : une seule instruction SELECT sans commentaire ;
  liste blanche de nœuds ; **aucun MIN ni MAX** ; relations déclarées dans le modèle (+ `securite.client_index` dans `groupes_sql` seulement), jamais `core.client_identite` ;
  jointures déclarées (`LEFT JOIN` sur la clé du modèle, restrictions sur les colonnes déclarées, `NOT EXISTS` du dernier calcul de la forme exacte du compilateur) ;
  valeurs uniquement par paramètres liés, littéraux limités à ceux du modèle ; `HAVING COUNT(DISTINCT c.id_client) >= k` avec **exactement le k de la politique**
  (`< k` pour `masques_sql`) ; limite liée de 1 à `max_lignes` ; aucune colonne non agrégée hors du `GROUP BY` ; colonnes du résultat = `Compilation.colonnes`.
  100 % de branches (69 tests, dont tout le modèle compilé puis contrôlé). Codes : `sql_invalide`, `commentaire`, `instructions_multiples`, `extremum_interdit`,
  `noeud_interdit`, `parametre_invalide`, `parametre_inconnu`, `litteral_interdit`, `groupement_invalide`, `relation_non_declaree`, `alias_invalide`, `alias_inconnu`,
  `radical_interdit`, `colonne_non_qualifiee`, `jointure_non_declaree`, `structure_invalide`, `seuil_absent`, `seuil_invalide`, `limite_invalide`.
  **Écart au plan** : l'ancien `sql_guard` (SQL écrit par le LLM sur la vue des 39 variables) n'a PAS été étendu : il est supprimé en P6.8. Le contrôle du SQL compilé
  est un module neuf, sans dépendance sur l'ancien. `scripts/essai_compilateur.py --attaque max|identite|seuil|jointure` montre un refus.
- **P6.6 commitée** : `sga.pep.copilote.*` (voir « Réalisé en P6.6 » dans `docs/PLAN_REFONTE_V2.md`). `/ask` est sur `current_principal` et le nouveau PDP ;
  `get_copilote` (`pep/copilote/wiring.py`) assemble modèle, `Moteur`, `GrapheSemantique`, LLM, audit PostgreSQL, `GardeInference` (`SGA_INFERENCE_DSN`) et `LecteurPg`.
  Événements d'audit : `copilote_requete`, `copilote_resultat`, `copilote_refus`, `copilote_inference`. Réponses : `docs/contrats/api.md` section 4.
  `scripts/essai_ask.py DIR "Combien de clients par segment ?"` joue le pipeline complet sur la pile Docker (LLM `mock` par défaut, `--llm local` pour Ollama).
  **Piège rencontré** : la base Docker créée avant P4 n'avait pas le schéma `securite` (script 13) : l'anti-inférence répondait `indisponible`. Réparé à la main :
  `Get-Content infra\postgres\init\13_securite.sql | docker exec -i sga-v2-postgres-1 psql -U sga -d sga` puis `SELECT securite.rafraichir_client_index();`.
  **L'image Docker de l'API est périmée** (ancien code) : `docker compose -p sga-v2 --env-file ..\.env --profile light up -d --build api` avant d'appeler `/ask` par HTTP ;
  `LLM_MODE=mock` n'est pas disponible dans l'image (fixtures hors de l'image), donc `local` ou `remote`.
- **P6.7 commitée** : benchmark réécrit (voir « Réalisé en P6.7 » dans le plan). `tests/fixtures/llm/{benchmark,attaques}.json` = source unique (questions, requêtes
  sémantiques attendues, oracles SQL, motifs et codes attendus) et fixtures du mode `mock`. Commande : section 3 ; avec la vraie base :
  `SGA_EVAL_ADMIN_DSN=postgresql://sga:<mdp>@127.0.0.1:5432/sga` (sinon base jetable de 300 clients). `SGA_EVAL=1` : LLM réel. Rapport : `reports/phase6_eval.json`.
- **P6.8 faite** (un seul commit, voir `git log`) : suppression de tout l'ancien, selon le plan validé (détail dans « Réalisé en P6.8 », `docs/PLAN_REFONTE_V2.md`).
  Le code pur d'inférence vit dans `sga.securite.groupes` ; le protocole `Embedder` dans `sga.llm.embed` ; `python -m sga.graph seed` ne charge que le graphe sémantique ;
  `00_extensions.sql` remplace les extensions de l'ancien `01` ; `sga.synthetic.generate` ne charge plus que le schéma normalisé.
  **Limites à connaître** : le RAG n'existe plus jusqu'à P8 ; `/me` a disparu (`/moi`) ; la base Docker locale garde ses anciennes tables (inoffensives), seule `down -v` les retire
  (ne PAS lancer `down -v` sans l'accord de l'utilisateur : il perdrait aussi `securite`, appliqué à la main en P6.6, et les comptes) ; l'image Docker de l'API est périmée (`up -d --build api`).
  **Prochaine étape** : l'utilisateur décide de la fusion de `refonte/p6-semantique` dans `main` (avance rapide, rien n'est poussé), puis P7, P8 ou P9.
- Dernière suite complète (fin de P6.6, avec PostgreSQL et Neo4j) : la suite complète passe (voir le dernier commit), couverture 100 % ; `ruff` et `lint-imports` (4 contrats) verts.
  `tests/integration/test_iam_pg.py::test_connexion_revocation_et_journal_sur_postgresql` a échoué une fois dans la suite complète mais passe seul : instable, à surveiller.

### Pour reprendre après P6.8 (historique ; pour P7, voir « REPRISE : P7.3 » en tête de fichier)
1. Lire ce fichier, `CLAUDE.md`, la partie P6 de `docs/PLAN_REFONTE_V2.md` (P6.8) et `docs/contrats/api.md`. `git status` doit être propre sur `refonte/p6-semantique`.
2. Pile : `docker ps` ; si arrêtée, section 3 (`docker compose -p sga-v2 ... up -d`). La base `sga` du conteneur a déjà le script 14 (droits de lecture) ; une base neuve le joue seule.
   Vérification rapide : `cd backend ; uv run --no-sync python scripts/essai_compilateur.py DIR` (résultat de 5 segments) et `... DIR --attaque max` (refus `extremum_interdit`).
3. P6 est terminée : proposer la fusion dans `main`, puis la phase suivante (P7, P8 ou P9).
4. Tests : commande avec bases en section 3 (variables `SGA_TEST_DSN`, `SGA_TEST_NEO4J_URI`, `SGA_NEO4J_PASSWORD`), `uv run --no-sync` partout (OneDrive verrouille `.venv`).
5. Règle de l'utilisateur : finir chaque sous-étape testable par les commandes pour la lancer et la tester sur son PC. Il décide avant toute fusion dans `main` ; ne rien pousser.

### Conception retenue (déjà dans le code, à suivre pour la suite)
- **`modele.yaml`** : chaque *champ* a une table, une expression (`{t}` = alias de sa table), un type, une forme (`exacte` ou
  `generalisee`) et ses **colonnes du catalogue** (`catalogue:` nom, `{groupe}`, `{groupe, produit}` ou `{mesure}`) : **le PDP décide sur
  ces colonnes**. Les champs paramétrés (`par: produit`) restreignent une table 1-N à une ligne par client (`restriction` : produit, modèle
  de score, `dernier: date_calcul`). Indicateurs = formules relues (`{champ}`, `{id_client}`), jamais de MIN ni MAX.
- **Contexte visible** (`calculer_contexte`) : un élément est visible si le PDP accorderait ses colonnes dans une requête agrégée
  (sonde `Moteur.decider`, `taille_groupe = k`) et qu'aucune n'est en `GENERALISE` sous forme exacte. Neo4j donne d'abord les candidats
  (`PEUT_VOIR`) ; le calcul pur sert d'oracle (test d'équivalence écrit en P6.3, `tests/integration/test_graphe_semantique.py`). `nb_clients` (aucune colonne) n'est visible que si un axe l'est.
- **Validation** (`valider`) : schéma JSON, puis tout connu **et** visible ; seule substitution : l'équivalence `age -> tranche_age`
  (signalée dans `equivalences`). **Règle de grain** : une seule table 1-N non restreinte (les mouvements) par requête, et alors pas
  d'indicateur « par client » (moyenne d'un champ du client) ; `COUNT(DISTINCT id_client)` reste juste. Sans aucune colonne du catalogue
  (ex. « combien de clients au total ? »), refus `axe_requis` : **limite assumée**, le PDP refuse une demande sans colonne.
- **Ordre prévu du pipeline (P6.6)** : entrée -> contexte (Neo4j) -> LLM n° 1 (`system` = contexte, `user` = question seule, contrat
  du mode `mock`) -> validation -> PDP sur `colonnes_catalogue()` (`agrege=True`, `inference_ok=True`, `taille_groupe=k` garanti par le
  `HAVING`) -> compilation avec les modes accordés -> contrôle du SQL -> audit « requête » (donne l'`audit_seq`) ->
  `GardeInference.admettre` (motif `inference`) -> exécution (pool, lecture seule) -> contrôle de sortie (n >= k par ligne,
  `groupes_masques` par une seconde requête) -> graphique (`tools/chart.py`) -> audit final. Pas de LLM n° 2 pour les données
  (phrase déterministe). Réponse au format de `docs/contrats/api.md` (`statut`, `colonnes`, `lignes`, `mode_llm`…).
- **Compilateur (P6.4)** : `FROM core.client` (racine), jointures `LEFT JOIN` des tables restreintes avec la restriction dans le `ON`
  (valeurs en paramètres liés), `GROUP BY` des dimensions, `COUNT(DISTINCT c.id_client) AS n`, `HAVING >= k`, tri, limite ; il produit
  aussi le `groups_sql` de l'anti-inférence (`array_agg` des `securite.client_index.idx`). Le contrôle (P6.5) refuse tout ce qui n'est pas
  déclaré, et MIN/MAX sauf `MAX(date_calcul)` (dernier calcul de score).
- **Motifs de refus** : la correspondance PDP -> contrat reste à écrire (`portee` -> `abac`, etc.). `finalite` n'est pas dans la liste du
  contrat : l'ajouter à `api.md` avec le code.

## 1. État en un coup d'œil

| Phase | Contenu | État | Commit |
|---|---|---|---|
| Avant refonte | Phases 0 à 8 du cahier, correctifs de l'étape 0 | instantané | `f928b48` |
| **P0** | Suppression de midPoint, Keycloak, parcours RH ; contrats figés ; socle Docker | fait | `f9ace01` |
| **P1** | Catalogue, schémas `ref`/`core`, générateur au format long, vue `copilot.client_360` | fait | `4b814a3` |
| **P2** | Matrice d'accès, PDP par famille (`sga.pdp.acces`), SoD, preuves Z3 | fait | `046b322` |
| **P3** | Authentification interne, comptes `iam.*`, chargeur, API AUD | fait | `aae1354` |
| **P4** | Anti-inférence transactionnelle, pool de connexions, limite sur `/ask` | fait | `971c198` |
| **P5** | Client LLM mock/local/remote, embeddings | fait | `65779a1` |
| **P6** | Couche sémantique et nouveau pipeline | **fait** sur `refonte/p6-semantique`, à fusionner (voir section 0) | P6.1 : `c35335c` ; P6.8 : voir `git log` |
| P7 | Optimiseur NSGA-II de la matrice | **fait**, fusionné dans `main` | P7.5 : `5ed1ca3` ; P7.6 : `ba748a3` |
| P8 | RAG recâblé | **fait**, fusionné dans `main` | P8.1 : `db0df8b` ; P8.6 : `33b4d56` |
| P9 | Frontend par famille | **plan validé** (2026-12-19), à commencer par P9.0 | voir « REPRISE : P9 » |
| P10 | Mesures et rapport | à faire | |

- **Dépôt** : `<dossier du dépôt>`. Branche `main` = P5 incluse ; travail en cours sur `refonte/p6-semantique`.
  Les branches `refonte/p0-...` à `refonte/p3-...` existent encore (supprimables).
  **Rien n'a été poussé sur GitHub** (`origin` = `rabahikenzo4-png/pfe-copie`). Ne pousser que sur demande explicite.
- **Identité Git locale** au dépôt : `rabahikenzo4-png` et son e-mail `noreply` GitHub. Commit racine sans passé :
  l'ancien historique n'existe pas.
- **Documents de décision** (copie en dehors du dépôt dans `..\projet\`, la copie du dépôt fait foi) :
  `docs/RAPPORT_EXPERT_REFONTE_2.md` (décisions, v2), `docs/PLAN_REFONTE_V2.md` (phases et dépendances),
  `docs/contrats/` (formats figés), `docs/adr/` (0012 à 0021).
- **Dernière vérification** (fin de P4) : 1678 tests passent avec PostgreSQL et Neo4j (37 ignorés),
  couverture de branches 100 % sur les modules purs (dont `sga.securite.*`), `lint-imports` (3 contrats) et `ruff` verts.

## 2. Ce que la refonte a changé (à ne pas redécouvrir)

1. **Abandon de l'objectif 3 du cahier** (NLP vers IGA, midPoint, Keycloak) : validé. Plus de famille ADM.
2. **5 familles** : DIR, MKT, PRD, DAT, AUD. Un compte = un poste = une famille. Le produit (PRD) vient du poste.
3. **Coexistence ancien / nouveau** (principe constant) : chaque phase a construit le nouveau **à côté** de l'ancien ;
   **P6 a basculé** le pipeline et **P6.8 a supprimé l'ancien (FAIT)**. Liste historique de ce qui a été supprimé :
   - schéma public `dim_clients`, `fact_flux_mensuels`, `v_clients_39_vars`, `ref_colonnes`, `client_index`
     (scripts `01` à `08`, hors `09` à `12`) ;
   - ancien PDP par rôle (`sga/pdp/{engine,model,policy,visibility,z3_engine}.py`), `sga.iam.models` (`Role`, `Mls`, `Identity`),
     `sga.iam.jwt.JwtVerifier._identity`, `pep/entry.current_identity`, routes `/me` et `/ask` ;
   - `pep/{pipeline,gateway,wiring}.py`, `tools/{sql_guard,needs,executor,inference,inference_pg,rag*}.py`, `llm/{sqlgen,intent,glossary}.py`,
     `optimizer/*`, `graph/{seed,catalog,history,inference_store}.py`, `infra/neo4j/seed/seed.cypher`.
   - Le critère « plus aucune référence aux 39 variables » est atteint (restent les noms d'origine dans `synthetic/columns.py` et des assertions d'absence dans les tests).
4. **Le LLM n'écrira plus de SQL** (P6) : il produit un JSON (`semantic/requete.schema.json`), le code compile le SQL.
5. **Développement sur le portable** (i7-1065G7, 12 Go, MX110 inutilisable), **LLM sur la station du binôme** (RTX 5070) via Tailscale
   (P5, P10). Les embeddings restent sur le CPU du portable.

## 3. Reprendre : démarrage de l'environnement

### Outils (Windows, PowerShell ou Git Bash)
- `uv` pour Python (backend). `Docker Desktop` (à lancer : `C:\Program Files\Docker\Docker\Docker Desktop.exe`, attendre `docker info`).
- `.wslconfig` recommandé (non créé par Claude) : `memory=5GB`, `processors=4`, `swap=2GB`, puis `wsl --shutdown`.

### Pièges déjà rencontrés (gagnez du temps)
- **OneDrive verrouille `backend/.venv`** : `uv sync` échoue parfois (`Access is denied`). Relancer, ou utiliser `uv run --no-sync ...`.
- **`localhost` bloque sous Windows** (IPv6 `::1`, non publié par Docker) : toujours `127.0.0.1` dans les DSN.
- **Fins de ligne** : `.sh` et `.sql` doivent rester en **LF** (`.gitattributes`), sinon l'initialisation PostgreSQL échoue
  (`required file not found`). Le shell Windows réécrit en CRLF à l'édition : vérifier avec `file`.
- **Projet Docker Compose nommé `sga-v2`** (`-p sga-v2`), volumes neufs. Les anciens volumes `infra_*` datent de novembre et gardent d'anciens mots de passe.
- **PyJWT vérifie `iat` et `exp` sur l'heure réelle** : dans les tests, l'horloge simulée doit rester dans le passé (voir `tests/auth/conftest.py`).
- **Pas de backslash dans une expression de f-string** (le projet vise Python 3.11).
- **FastAPI récent** : `app.routes` ne liste pas les routes incluses ; utiliser `app.openapi()["paths"]`.
- **Un test qui recharge `sga.main` (`importlib.reload`) casse les autres tests** : ne pas le faire.
- La console Windows déforme les accents : c'est l'affichage, pas les fichiers.

### Lancer la pile
```powershell
cd backend
uv run --no-sync python -m sga.settings init        # écrit ..\.env et ..\secrets\jwt-rs256.pem (refuse d'écraser)
cd ..\infra
docker compose -p sga-v2 --env-file ..\.env --profile light up -d --build
```
Services : PostgreSQL, Neo4j, API (port 8000), plus `seed` (charge 50 000 clients dans `core`) et `graph-seed`
qui se terminent seuls. Premiers comptes, avec `SGA_AUTH_DSN` et `SGA_AUDIT_WRITER_DSN` dans l'environnement du shell
(valeurs de `.env`, hôte `127.0.0.1`) :
```powershell
cd backend
uv run --no-sync python -m sga.iam charger
"Un-mot-de-passe-de-demo-solide!" | uv run --no-sync python -m sga.iam mot-de-passe s.haddad --depuis-stdin
```
Comptes (tous fictifs) : `policy/utilisateurs.yaml`. En `SGA_ENV=dev` (valeur du `.env` généré), `/auth/demo/profils` ouvre une session sans mot de passe.
Arrêter : `docker compose -p sga-v2 --env-file ..\.env --profile light stop`. Repartir de zéro : `down -v`.

### Lancer les tests
```powershell
cd backend
uv run --no-sync pytest -q                     # sans base : environ 2 min 30, 1512 réussis, 151 ignorés
uv run --no-sync lint-imports ; uv run --no-sync ruff check .
```
Avec PostgreSQL et Neo4j (pile lancée), en bash :
```bash
PGPW=$(grep '^POSTGRES_PASSWORD=' ../.env | cut -d= -f2-); NEOPW=$(grep '^SGA_NEO4J_PASSWORD=' ../.env | cut -d= -f2-)
SGA_TEST_DSN="postgresql://sga:${PGPW}@127.0.0.1:5432/postgres" SGA_TEST_NEO4J_URI=bolt://127.0.0.1:7687 \
SGA_NEO4J_PASSWORD="$NEOPW" uv run --no-sync pytest -q       # environ 4 min, 1640 réussis
```
`pytest` impose **100 % de branches** sur `sga.pdp`, `sga.tools.chart`, `sga.securite.groupes`, `sga.semantique`, les modules purs de `sga.auth`,
`sga.iam.chargeur` et `sga.iam.cli` (liste dans `backend/pyproject.toml`, `addopts`). Un fichier PostgreSQL ou de câblage
n'y figure pas : il est couvert par la suite d'intégration. **Tout nouveau module pur doit être ajouté à cette liste.**

## 4. Règles de travail suivies (à continuer)

- **Une branche par phase** : `refonte/pN-nom`, créée depuis `main`. Fin de phase : tests, `lint-imports`, `ruff` verts, ADR et plan à jour,
  **un commit**, puis **demander l'accord avant de fusionner** (avance rapide dans `main`). Ne pas pousser.
- **Contrats figés** (`docs/contrats/README.md`) : modifier un schéma impose de mettre à jour schéma, exemple et `tests/test_contrats.py`
  dans le même commit. Contrats actuels : catalogue, matrice (+ `plafond_export`), comptes, jeton, requête sémantique, routes d'API.
- **Fail-closed partout** : une information inconnue refuse. Les paramètres de sûreté n'ont pas de valeur par défaut permissive.
- **Le LLM ne décide jamais** : aucun import LLM dans `sga.pdp` (test AST et import-linter).
- **Aucun secret par défaut** ; `.env` et `secrets/` hors Git ; mots de passe jamais dans un fichier ni en argument.
- **Honnêteté des tests** : ne pas écrire de test qui ne peut pas échouer (une preuve Z3 vide a déjà été corrigée en P2).
- Les commits se terminent par `Co-Authored-By: Claude <modèle> <noreply@anthropic.com>`.
- L'utilisateur parle **français** ; il veut les **écarts au plan** et les **limites** dits explicitement, et décide avant toute fusion.

## 5. P4 : ce qui a été fait, et par où reprendre (P5 ou P6)

**Fait en P4** (voir le plan, « Réalisé en P4 », et l'ADR 0016) : `13_securite.sql`, `sga.securite.{admission,historique_pg,garde_ask,file_attente}`,
`sga.connexions` (pool par DSN : `StockagePg`, `PgAuditStore.append`, `PgPassageStore.search`), limite de 10 questions par minute et par `sub`
sur `/ask` (429), file LLM bornée (503 `file_saturee`). `load_normalise` appelle `securite.rafraichir_client_index()`.

**À savoir pour P6** :
- Le nouveau détecteur n'est **branché nulle part** : P6 doit appeler `GardeInference.admettre(sub, groups_sql, audit_seq, now)` **avant**
  de rendre les données, avec `SourceGroupesPg` et `HistoriquePg` (DSN `SGA_INFERENCE_DSN`), et refuser si le verdict n'est pas `ok`.
  `groups_sql` doit renvoyer une ligne par groupe : le tableau des rangs `securite.client_index.idx` (joindre `copilot.client_360` par `id_client`).
  L'`audit_seq` doit exister avant l'admission : P6 fixe l'ordre (entrée d'audit « requête admise » puis exécution).
- `graph/inference_store.py` et `tools/inference*.py` restent pour l'ancien pipeline ; `sga.securite.admission` importe encore `sga.tools.inference`
  (types, `find_conflict`) : **déplacer ce code pur** dans `sga.securite` quand `tools/inference.py` sera supprimé.
- Aucun planificateur n'appelle `GardeInference.purger` (90 jours) : à brancher (tâche de démarrage ou commande).
- La limite de débit et la file sont **en mémoire d'un seul processus** : lancer l'API avec un seul worker uvicorn, sinon les limites se multiplient.
- Tests d'intégration : `make_db` ferme les pools (`sga.connexions.fermer_tout`) avant de supprimer la base ; tout nouveau test PostgreSQL doit en faire autant.
- `uv sync` sous OneDrive : `UV_LINK_MODE=copy uv sync`, à relancer jusqu'à réussite.

## 5 bis. P5 : ce qui a été fait

`sga.llm.{client,mock,factory,wiring}`, réglages `LLM_MODE` (`local` par défaut ; `mock` seulement en `dev` et `test`), `OLLAMA_BASE_URL` (remplace `OLLAMA_HOST`),
`EMBED_MODE`, `EMBED_MODEL` (remplace `OLLAMA_EMBED_MODEL`) ; délai de connexion 5 s séparé du délai de génération ; `rag_chunks.embed_model` ;
`llm_mode` dans chaque entrée d'audit ; `GET /etat-llm` ; `POST /ask` en `503 llm_indisponible`. Voir le plan, « Réalisé en P5 ».

**À savoir pour P6** :
- Contrat du mode `mock` : le message `user` envoyé à `LlmClient.chat` doit être **la question seule** (le contexte va dans `system`) ; la fixture est
  trouvée par la question normalisée. P6 réécrit le benchmark de 50 questions : ses réponses attendues serviront de fixtures (`tests/fixtures/llm/*.json`,
  `{"question", "requete"}`, validées par `requete.schema.json`). Aujourd'hui il n'y a que les 3 exemples de `semantic/exemples`.
- `AuditAvecContexte` enveloppe le magasin d'audit : toute nouvelle entrée porte `llm_mode`. Ne pas écrire de champ `llm_mode` soi-même (erreur).
- Le mode `mock` n'est pas prévu dans Docker (fixtures hors de l'image) ; le garde-fou refuse `mock` hors `dev` et `test`.
- **Non vérifié** : `remote`. Tailscale est déconnecté sur le portable ; le binôme doit encore confirmer Ollama et le pilote à jour, `tailscale serve` du port
  11434, le partage de la machine et l'ACL (rapport v2, 15.3). Avec `LLM_MODE=remote` et `OLLAMA_BASE_URL=http://<station>:11434`, tester `GET /etat-llm`.
- Un index RAG ingéré avant P5 est marqué `inconnu` : la recherche le refuse tant que `python -m sga.tools.rag_pg` n'a pas ré-ingéré le corpus.
- `sga.settings init` tirait parfois un secret refusé par son propre validateur (fragment « todo », « secret »…) : corrigé (`token()` retire ces tirages).

## 6. Les phases suivantes (résumé, détail dans le plan)

- **P5 — Client LLM** (FAIT, voir 5 bis ; résumé de départ conservé) : `MockLlmClient` (fixtures `backend/tests/fixtures/llm/*.json`), `OllamaClient` avec `OLLAMA_BASE_URL`
  (remplace `OLLAMA_HOST`) et délais séparés (5 s de connexion), `LLM_MODE` (mock, local, remote), refus de démarrer en `mock` hors dev et test,
  `EMBED_MODE`, `embed_model` stocké avec chaque vecteur, mode LLM écrit dans l'audit. `llm/client.py` définit déjà un `Protocol LlmClient`.
  **Prérequis à vérifier avec le binôme** (jamais confirmé) : Ollama et pilote à jour sur la station, `tailscale serve` du port 11434,
  machine partagée (*Share*), ACL, `OLLAMA_MAX_LOADED_MODELS=1` (voir rapport v2, partie 15.3).
- **P6 — Couche sémantique et pipeline** (chemin critique, 2 semaines) : dépend de P1, P2, P5 (et P3, P4 pour l'intégration finale).
  `semantic/modele.yaml` (**le fichier n'existe pas encore**), graphe Neo4j généré (`python -m sga.graph seed` à réécrire), validation du JSON,
  compilateur SQL (jointures par `shortestPath`, `COUNT(DISTINCT id_client)`, `HAVING >= 15`), `sql_guard` étendu, `pipeline.ask` découpé en
  étapes, benchmark de 50 questions réécrit (sert aussi de fixtures au mode `mock`). **Basculer** `/ask` sur `current_principal` et `sga.pdp.acces.Moteur`,
  puis supprimer l'ancien (liste en section 2). Ajouter `/mes-acces`. Point d'attention : `sga_app_reader` lit la vue avec les quasi-identifiants exacts
  (ADR 0014) ; une vue par famille est possible si on veut une défense au niveau de la base.
- **P7 — Optimiseur** (FAIT, voir « REPRISE : après P7 ») : dépend de P2 et de `modele.yaml` (P6.1). Utiliser `sga.pdp.acces.matrice.verifier_matrice` et
  `z3_preuves.prouver_invariants` pour écarter les matrices candidates (déjà écrits pour cela). Corpus de 20 à 30 questions par famille à rédiger avec l'encadrante.
- **P8 — RAG** (EN COURS, voir « REPRISE : P8.3 ») : corpus synthétique de 30 à 40 documents étiquetés par famille et rang (rédaction possible dès maintenant, indépendante), RLS sur `familles`,
  recherche hybride, embeddings `nomic-embed-text` sur CPU.
- **P9 — Frontend** (`frontend/`, rien d'écrit) : Next.js 14 ; socle (connexion, sélecteur de démo) possible dès maintenant sur `docs/contrats/api.md`.
  Ordre : DIR, MKT, AUD, PRD, DAT. Cookies `HttpOnly`, jamais de `localStorage`. Les routes AUD de comptes et de revue existent déjà (P3).
- **P10 — Mesures** : benchmark des modèles sur la station via Tailscale, temps réseau mesuré à part, versions du pilote et d'Ollama notées.

## 7. Questions encore ouvertes pour l'encadrante

Réglées : 1 (abandon de l'objectif 3), 3, 4, 5 (dictionnaire des données). **Ouvertes** (rapport v2, partie 14) :
2 (regroupement en 5 familles), **6** (liste nominative pour le chef de produit : supposé non), **7** (contenu de l'export MKT, plafond 5000, double validation S2),
**8** (NSGA-II hors ligne au lieu de la sélection en 2 s : écart au cahier), **9** (Z3 à l'exécution ou seulement en CI : choix actuel, CI seulement),
**10** (région commerciale), **11** (démonstration avec le LLM distant), **12** (un ciblage MKT peut-il filtrer sur une colonne « agrégat seul » ?
la matrice actuelle dit non, ce qui bloque l'exemple « non-détenteurs d'épargne » du rapport ; l'autoriser demande `export: true` sur `PRODUITS` pour MKT).

## 8. Limites connues et dettes assumées

- Authentification : limite de débit par IP en mémoire d'un seul processus ; pas de détection de rejeu
  d'un jeton de rafraîchissement ; pas de changement de mot de passe en libre-service ; une révocation par AUD **bloque** le compte
  (seule `python -m sga.iam reactiver` le rouvre).
- PDP : le contexte « heure et canal » du rapport n'est pas implémenté (aucun besoin défini) ; la SoD S3 (choisir et fusionner une matrice) et S4 (créer un compte)
  sont des règles de revue de code, pas du code ; `GENERALISE` n'abaisse pas le rang MLS.
- Données : 12 mois de flux en base, 3 exposés au Copilot (le dictionnaire n'en décrit que 3) ; `top_client_actif` et `top_csm` sont fournis par la source
  (aucune règle de calcul connue) ; la wilaya du client diffère de celle de l'agence pour environ 10 % des clients (jeu fictif).
- Le service Docker `seed` ne charge plus que le schéma normalisé ; une base créée avant P6.8 garde ses anciennes tables.

## 9. Mémoire de l'assistant

La mémoire de projet de l'assistant (`hors dépôt`) contient un résumé à jour de ces décisions,
mais **ce fichier et le dépôt font foi**. En cas de doute : `git log`, `docs/PLAN_REFONTE_V2.md`, puis la suite de tests.
