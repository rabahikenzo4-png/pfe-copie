"""NSGA-II sur les gènes entiers de l'espace de recherche (ADR 0017), avec pymoo.

pymoo travaille en flottants : les opérateurs (SBX, mutation polynomiale) produisent des réels,
arrondis par `RoundingRepair`, puis **tout individu est réparé par `Espace.reparer` avant d'être
évalué**. Vecteur minimisé : `Objectifs.minimiser()` = (1 - couverture, exposition, complexité).
Le calcul est reproductible : même graine, même front.

Pour tester contre un calcul exhaustif, `libres` restreint la recherche à quelques gènes ; les
autres gardent la valeur de `base` (par défaut : la matrice actuelle du gabarit).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np
from pymoo.algorithms.moo.nsga2 import NSGA2
from pymoo.core.callback import Callback
from pymoo.core.population import Population
from pymoo.core.problem import ElementwiseProblem
from pymoo.operators.crossover.sbx import SBX
from pymoo.operators.mutation.pm import PM
from pymoo.operators.repair.rounding import RoundingRepair
from pymoo.optimize import minimize

from sga.optimiseur.objectifs import Evaluateur, Objectifs

SEED = 42
TAILLE_POPULATION = 100
GENERATIONS = 200
# Réglage retenu sur des essais (graines 42 et 1) : ~3 gènes mutés par individu, eta 10.
# Avec 1 gène (pymoo par défaut), le front est un peu moins bon que celui du glouton.
MUTATIONS_PAR_INDIVIDU = 3


@dataclass(frozen=True)
class Solution:
    x: tuple[int, ...]
    objectifs: Objectifs


class ProblemeMatrice(ElementwiseProblem):
    """Variables entières = les gènes libres ; 3 objectifs à minimiser."""

    def __init__(
        self, evaluateur: Evaluateur, base: Sequence[int], libres: Sequence[int] | None = None
    ) -> None:
        espace = evaluateur.espace
        self.evaluateur, self.base = evaluateur, espace.reparer(base)
        self.libres = tuple(range(len(espace.genes)) if libres is None else sorted(set(libres)))
        if not self.libres or any(not 0 <= i < len(espace.genes) for i in self.libres):
            raise ValueError("gènes libres : au moins un, indices dans l'espace")
        bornes = espace.bornes
        super().__init__(
            n_var=len(self.libres), n_obj=3,
            xl=np.zeros(len(self.libres)),
            xu=np.array([bornes[i] for i in self.libres], dtype=float),
            vtype=int,
        )  # fmt: skip

    def complet(self, x: Sequence[float]) -> tuple[int, ...]:
        """Individu à 26 gènes réparé : les gènes libres viennent de `x`, les autres de `base`."""
        y = list(self.base)
        for i, v in zip(self.libres, x, strict=True):
            y[i] = int(round(float(v)))
        return self.evaluateur.espace.reparer(y)

    def _evaluate(self, x, out, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003
        out["F"] = self.evaluateur.evaluer(self.complet(x)).minimiser()


def _population_initiale(
    probleme: ProblemeMatrice, taille: int, rng: np.random.Generator
) -> np.ndarray:
    """La base d'abord (la matrice actuelle fait partie de la recherche), le reste au hasard."""
    espace = probleme.evaluateur.espace
    lignes = [[probleme.base[i] for i in probleme.libres]]
    while len(lignes) < taille:
        tirage = espace.aleatoire(rng)
        lignes.append([tirage[i] for i in probleme.libres])
    return np.array(lignes, dtype=float)


def _non_domine(points: Sequence[Sequence[float]]) -> list[bool]:
    def domine(a: Sequence[float], b: Sequence[float]) -> bool:
        return all(u <= v for u, v in zip(a, b, strict=True)) and tuple(a) != tuple(b)

    return [not any(domine(q, p) for q in points) for p in points]


def front_de(solutions: Sequence[Solution]) -> list[Solution]:
    """Solutions non dominées, sans doublon (indices identiques), triées par objectifs."""
    uniques = {s.x: s for s in solutions}.values()
    candidats = list(uniques)
    garde = _non_domine([s.objectifs.minimiser() for s in candidats])
    front = [s for s, ok in zip(candidats, garde, strict=True) if ok]
    return sorted(front, key=lambda s: (s.objectifs.minimiser(), s.x))


def executer(
    evaluateur: Evaluateur,
    base: Sequence[int],
    *,
    libres: Sequence[int] | None = None,
    population: int = TAILLE_POPULATION,
    generations: int = GENERATIONS,
    seed: int = SEED,
    rappel: Callable[[int], None] | None = None,
) -> list[Solution]:
    """Front non dominé trouvé par NSGA-II (au plus `population` solutions, sans doublon)."""
    probleme = ProblemeMatrice(evaluateur, base, libres)
    rng = np.random.default_rng(seed)
    depart = Population.new(X=_population_initiale(probleme, population, rng))
    algo = NSGA2(
        pop_size=population,
        sampling=depart,
        crossover=SBX(prob=0.9, eta=15, vtype=float, repair=RoundingRepair()),
        mutation=PM(
            prob=MUTATIONS_PAR_INDIVIDU / probleme.n_var,
            eta=10,
            vtype=float,
            repair=RoundingRepair(),
        ),
        eliminate_duplicates=True,
    )

    class _Rappel(Callback):
        def notify(self, algorithm) -> None:  # noqa: ANN001
            if rappel is not None:
                rappel(algorithm.n_gen)

    resultat = minimize(
        probleme, algo, ("n_gen", generations), seed=seed, verbose=False, callback=_Rappel()
    )
    trouves = [
        Solution(x := probleme.complet(ligne), evaluateur.evaluer(x))
        for ligne in np.atleast_2d(resultat.X)
    ]
    return front_de(trouves)
