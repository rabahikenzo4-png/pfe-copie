"""Problème pymoo : sélection binaire de colonnes (vecteur de 39 variables)."""

from __future__ import annotations

import numpy as np
from pymoo.core.problem import Problem
from pymoo.core.repair import Repair
from pymoo.core.sampling import Sampling

from sga.optimizer.objectives import ObjectiveModel


class SelectionProblem(Problem):
    """min (-utilité, exposition) sous la contrainte « aucune colonne refusée par le PDP »."""

    def __init__(self, model: ObjectiveModel) -> None:
        self.model = model
        super().__init__(
            n_var=len(model.names), n_obj=2, n_ieq_constr=1, xl=0, xu=1, vtype=bool
        )

    def _evaluate(self, x, out, *args, **kwargs):
        x = x.astype(float)
        out["F"] = np.column_stack([-self.model.utility(x), self.model.exposure(x)])
        out["G"] = (x * self.model.denied).sum(axis=1)  # 0 = faisable


class AllowedSampling(Sampling):
    """Échantillonnage aléatoire sur les colonnes autorisées, plus les deux extrêmes du front."""

    def __init__(self, allowed: np.ndarray) -> None:
        super().__init__()
        self.allowed = allowed

    def _do(self, problem, n_samples, *args, random_state=None, **kwargs):
        x = (random_state.random((n_samples, problem.n_var)) < 0.5) & self.allowed
        x[0] = False  # aucune colonne : exposition nulle
        if n_samples > 1:
            x[1] = self.allowed  # toutes les colonnes autorisées : utilité maximale
        return x


class AllowedRepair(Repair):
    """Remet à 0 toute colonne non candidate ou refusée par le PDP."""

    def __init__(self, allowed: np.ndarray) -> None:
        super().__init__()
        self.allowed = allowed

    def _do(self, problem, x, **kwargs):
        return x.astype(bool) & self.allowed
