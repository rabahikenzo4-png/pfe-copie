"""Qualité du front : recherche aléatoire, recherche gloutonne et hypervolume (ADR 0017).

Les trois méthodes ont **le même budget d'évaluations** (population x générations de NSGA-II) et la
même graine. L'hypervolume se calcule sur des objectifs normalisés dans [0, 1] :
(1 - couverture, exposition / exposition de la matrice la plus ouverte, complexité / majorant),
avec le point de référence fixe (1, 1, 1) ; plus il est grand, meilleur est le front.
"""

from __future__ import annotations

from collections.abc import Sequence
from itertools import product

import numpy as np
from pymoo.indicators.hv import HV

from sga.optimiseur.nsga import GENERATIONS, SEED, TAILLE_POPULATION, Solution, executer, front_de
from sga.optimiseur.objectifs import Evaluateur, Objectifs

POINT_REFERENCE = (1.0, 1.0, 1.0)
PAS_POIDS = 6  # grille des poids du glouton : multiples de 1/6 sur le simplexe (28 vecteurs)


class Compteur:
    """Évaluateur qui compte ses appels (même interface que `Evaluateur`)."""

    def __init__(self, evaluateur: Evaluateur) -> None:
        self.evaluateur, self.espace, self.appels = evaluateur, evaluateur.espace, 0
        self.exposition_max = evaluateur.exposition_max
        self.complexite_max = evaluateur.complexite_max

    def evaluer(self, x: Sequence[int]) -> Objectifs:
        self.appels += 1
        return self.evaluateur.evaluer(x)


def normaliser(evaluateur: Evaluateur, objectifs: Objectifs) -> tuple[float, float, float]:
    v, e, c = objectifs.minimiser()
    return (v, e / evaluateur.exposition_max, c / evaluateur.complexite_max)


def hypervolume(evaluateur: Evaluateur, solutions: Sequence[Solution]) -> float:
    """Hypervolume (objectifs normalisés, référence (1, 1, 1)) ; 0 pour un front vide."""
    if not solutions:
        return 0.0
    points = np.array([normaliser(evaluateur, s.objectifs) for s in solutions])
    return float(HV(ref_point=np.array(POINT_REFERENCE))(points))


def recherche_aleatoire(
    evaluateur: Evaluateur, evaluations: int, seed: int = SEED
) -> list[Solution]:
    """Front non dominé de `evaluations` matrices tirées au hasard."""
    rng = np.random.default_rng(seed)
    espace = evaluateur.espace
    vues = []
    for _ in range(evaluations):
        x = espace.aleatoire(rng)
        vues.append(Solution(x, evaluateur.evaluer(x)))
    return front_de(vues)


def _poids() -> list[tuple[float, float, float]]:
    return [
        (a / PAS_POIDS, b / PAS_POIDS, (PAS_POIDS - a - b) / PAS_POIDS)
        for a, b in product(range(PAS_POIDS + 1), repeat=2)
        if a + b <= PAS_POIDS
    ]


def recherche_gloutonne(
    evaluateur: Evaluateur, base: Sequence[int], evaluations: int
) -> list[Solution]:
    """Descente gloutonne : pour chaque vecteur de poids, depuis `base`, on prend à chaque pas le
    meilleur voisin (un gène change d'un cran) tant qu'il améliore la somme pondérée des objectifs
    normalisés. Le budget est partagé à parts égales ; tout ce qui est évalué entre dans le front.
    Déterministe : aucun tirage."""
    espace = evaluateur.espace
    bornes = espace.bornes
    poids = _poids()
    part = max(evaluations // len(poids), 1)
    vues: dict[tuple[int, ...], Solution] = {}

    def evaluer(x: tuple[int, ...]) -> Solution:
        if x not in vues:
            vues[x] = Solution(x, evaluateur.evaluer(x))
        return vues[x]

    def score(w: tuple[float, ...], s: Solution) -> float:
        return sum(a * b for a, b in zip(w, normaliser(evaluateur, s.objectifs), strict=True))

    depart = espace.reparer(base)
    for w in poids:
        courant, restant = evaluer(depart), part
        while restant > 0:
            voisins = []
            for i, borne in enumerate(bornes):
                for pas in (-1, 1):
                    v = courant.x[i] + pas
                    if 0 <= v <= borne:
                        voisins.append(courant.x[:i] + (v,) + courant.x[i + 1 :])
            if len(voisins) > restant:
                voisins = voisins[:restant]
            restant -= len(voisins)
            meilleur = min((evaluer(v) for v in voisins), key=lambda s: score(w, s))
            if score(w, meilleur) >= score(w, courant):
                break
            courant = meilleur
    return front_de(list(vues.values()))


def comparer(
    evaluateur: Evaluateur,
    base: Sequence[int],
    *,
    population: int = TAILLE_POPULATION,
    generations: int = GENERATIONS,
    seed: int = SEED,
) -> dict[str, float]:
    """Hypervolume de NSGA-II, de la recherche aléatoire et de la recherche gloutonne, pour
    `population x generations` évaluations chacune."""
    budget = population * generations
    nsga = executer(evaluateur, base, population=population, generations=generations, seed=seed)
    return {
        "nsga2": hypervolume(evaluateur, nsga),
        "aleatoire": hypervolume(evaluateur, recherche_aleatoire(evaluateur, budget, seed)),
        "glouton": hypervolume(evaluateur, recherche_gloutonne(evaluateur, base, budget)),
    }
