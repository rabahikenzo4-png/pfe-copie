# ADR 0017 — NSGA-II : optimisation de la matrice d'accès hors ligne

**Statut :** proposé (2026-12-11, étape 0 de la refonte), **implémenté en P7 (2026-12-19)** — à valider par l'encadrante (écart au cahier ci-dessous) ; le corpus de questions reste un brouillon.
**Référence :** `docs/RAPPORT_EXPERT_REFONTE_2.md`, parties 8 et 14 (question 7).
**Remplace** l'ADR 0008.

## Contexte
Le NSGA-II actuel opère sur 2 à 8 variables (≤ 256 combinaisons), calcule un front de Pareto puis le jette (sélection lexicographique),
et ses tests le comparent à un oracle exhaustif : une métaheuristique n'y est pas justifiée (I5).

## Décision
- NSGA-II optimise la **matrice d'accès** (hors ligne) : variables = mode par (famille, groupe). Mesuré en P7.2 : 26 gènes, **5,0·10¹¹ matrices valides** (et non 10²⁴ : les contraintes dures sont séparables par cellule, le domaine de chaque gène est l'ensemble de ses modes valides, la réparation se réduit à borner l'indice). Restent fixes, faute de signal dans le corpus : AUD, le groupe IDENTIFIANT, les flux de MKT et PRD, les indicateurs d'export (l'export de ciblage de MKT est une exigence métier) et la portée par produit de PRD.
- Objectifs : maximiser la couverture des questions métier de référence (20 à 30 par famille ; une question est couverte si le Copilot l'accepte), minimiser l'exposition (colonnes x rang MLS x poids du mode, `sga.optimiseur.objectifs`), minimiser la
  complexité (nombre d'exceptions : familles hors du mode majoritaire du groupe, colonnes exportables, portées).
- Contraintes dures (réparées) : MLS, AUD tout REFUSE, FLUX refusé à MKT et PRD, IDENTIFIANT jamais en CLAIR, DAT sans export.
  La famille ADM (v1) est supprimée : elle était fixée à REFUSE, l'espace de recherche ne change pas.
- Résultat : un front de Pareto présenté au DPO, qui **choisit** ; le choix produit une proposition de `matrice.yaml`, vérifiée par Z3.
- Qualité mesurée par l'hypervolume contre recherche aléatoire et recherche gloutonne de même budget. `seed = 42`.
- Réalisation (P7.3 à P7.5, `sga.optimiseur`) : pymoo NSGA-II, population 100 x 200 générations (20 000 évaluations), SBX et mutation polynomiale arrondies puis réparées (`Espace.reparer`) ;
  la matrice actuelle est dans la population initiale ; réglage retenu : environ 3 gènes mutés par individu (eta 10). Chaque solution du front est prouvée par Z3 (15 invariants) :
  **une matrice qui échoue n'est jamais proposée**. `python -m sga.optimiseur front` écrit `reports/phase7_front.json` (contrat `docs/contrats/front.schema.json`) ;
  `python -m sga.optimiseur proposer ID` écrit une proposition de `matrice.yaml` (version + 1, relue par `charger_matrice` et reprouvée), **jamais** `policy/matrice.yaml`.
- À l'exécution, plus aucune heuristique : substituts supprimés ; seules les équivalences déclarées vers une colonne moins sensible.

## Résultats mesurés (2026-12-19, graine 42, corpus brouillon de 89 questions, portable)
- Front de 100 solutions en 43 s, toutes prouvées par Z3. Matrice actuelle : couverture 0,920, exposition 704, complexité 15 ; elle est **dominée** (ex. solution 1 : 1,0 ; 414 ; 9).
- Hypervolume à budget égal (objectifs normalisés, référence (1, 1, 1)) : NSGA-II 0,6176, glouton 0,6169, aléatoire 0,4284.
  **Le glouton est presque aussi bon** (écart de 0,001) : le problème est quasi séparable par gène. Avec la mutation par défaut de pymoo (un gène), NSGA-II (0,6163) faisait un peu moins bien que le glouton ;
  le réglage actuel a été choisi sur deux graines (42 et 1). À présenter tel quel, sans surestimer l'avantage de la métaheuristique.
- La couverture dépend du corpus (brouillon rédigé par l'assistant) : elle doit être revue après validation par l'encadrante.

## Écart au cahier — À VALIDER
Le cahier exige une sélection de colonnes en moins de 2 s ; ici l'optimiseur est hors ligne. Alternative si refus : optimiser la
généralisation des quasi-identifiants à l'exécution (argument plus faible). Version réduite : conserver l'optimiseur actuel et l'assumer.
