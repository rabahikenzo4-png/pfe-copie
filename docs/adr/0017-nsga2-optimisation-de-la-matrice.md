# ADR 0017 — NSGA-II : optimisation de la matrice d'accès hors ligne

**Statut :** proposé (2026-12-11, étape 0 de la refonte) — **à valider par l'encadrante avant l'étape 1**.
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
- À l'exécution, plus aucune heuristique : substituts supprimés ; seules les équivalences déclarées vers une colonne moins sensible.

## Écart au cahier — À VALIDER
Le cahier exige une sélection de colonnes en moins de 2 s ; ici l'optimiseur est hors ligne. Alternative si refus : optimiser la
généralisation des quasi-identifiants à l'exécution (argument plus faible). Version réduite : conserver l'optimiseur actuel et l'assumer.
