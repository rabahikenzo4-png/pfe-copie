# ADR 0017 — NSGA-II : optimisation de la matrice d'accès hors ligne

**Statut :** proposé (2026-12-11, étape 0 de la refonte) — **à valider par l'encadrante avant l'étape 1**.
**Référence :** `docs/RAPPORT_EXPERT_REFONTE_2.md`, parties 8 et 14 (question 7).
**Remplace** l'ADR 0008.

## Contexte
Le NSGA-II actuel opère sur 2 à 8 variables (≤ 256 combinaisons), calcule un front de Pareto puis le jette (sélection lexicographique),
et ses tests le comparent à un oracle exhaustif : une métaheuristique n'y est pas justifiée (I5).

## Décision
- NSGA-II optimise la **matrice d'accès** (hors ligne) : variables = mode par (famille, groupe) ; plus de 10²⁴ matrices.
- Objectifs : maximiser la couverture des questions métier de référence (20 à 30 par famille), minimiser l'exposition, minimiser la
  complexité (nombre d'exceptions).
- Contraintes dures (réparées) : MLS, AUD tout REFUSE, FLUX refusé à MKT et PRD, IDENTIFIANT jamais en CLAIR, DAT sans export.
  La famille ADM (v1) est supprimée : elle était fixée à REFUSE, l'espace de recherche ne change pas.
- Résultat : un front de Pareto présenté au DPO, qui **choisit** ; le choix produit une proposition de `matrice.yaml`, vérifiée par Z3.
- Qualité mesurée par l'hypervolume contre recherche aléatoire et recherche gloutonne de même budget. `seed = 42`.
- À l'exécution, plus aucune heuristique : substituts supprimés ; seules les équivalences déclarées vers une colonne moins sensible.

## Écart au cahier — À VALIDER
Le cahier exige une sélection de colonnes en moins de 2 s ; ici l'optimiseur est hors ligne. Alternative si refus : optimiser la
généralisation des quasi-identifiants à l'exécution (argument plus faible). Version réduite : conserver l'optimiseur actuel et l'assumer.
