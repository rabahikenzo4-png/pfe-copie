"""Optimiseur NSGA-II : sous-ensemble minimal de colonnes (moindre privilège, ADR 0008)."""

from __future__ import annotations

import time
from collections.abc import Mapping

import numpy as np
from pymoo.algorithms.moo.nsga2 import NSGA2
from pymoo.operators.crossover.pntx import TwoPointCrossover
from pymoo.operators.mutation.bitflip import BitflipMutation
from pymoo.optimize import minimize

from sga.optimizer.model import OptimizationRequest, OptimizationResult, ParetoPoint
from sga.optimizer.objectives import ObjectiveModel, build_model
from sga.optimizer.problem import AllowedRepair, AllowedSampling, SelectionProblem
from sga.pdp.engine import decide_python
from sga.pdp.model import Access, ColumnMeta, DecisionRequest, Verdict
from sga.pdp.policy import DEFAULT_CATALOG, DEFAULT_POLICY, Policy

SEED = 42
POP_SIZE = 60
N_GEN = 30
_ROUND = 9  # tolérance flottante pour comparer les utilités et expositions


def validate(request: OptimizationRequest, catalog: Mapping[str, ColumnMeta]) -> None:
    names = [n.name for n in request.needs]
    if len(set(names)) != len(names):
        raise ValueError("noms de besoins en double")
    for need in request.needs:
        if need.importance <= 0:
            raise ValueError(f"importance invalide pour {need.name!r}")
        if not need.alternatives:
            raise ValueError(f"aucune colonne pour le besoin {need.name!r}")
        for column, quality in need.alternatives.items():
            if column not in catalog:
                raise ValueError(f"colonne inconnue : {column!r}")
            if not 0 < quality <= 1:
                raise ValueError(f"qualité hors de ]0, 1] pour {column!r}")


def _candidates(request: OptimizationRequest, catalog: Mapping[str, ColumnMeta]) -> list[str]:
    wanted = {c for need in request.needs for c in need.alternatives}
    return [n for n in catalog if n in wanted]  # ordre des 39 variables


def _empty(
    request: OptimizationRequest,
    candidates: list[str],
    violations: tuple[str, ...],
    start: float,
) -> OptimizationResult:
    return OptimizationResult(
        selected=(),
        utility=0.0,
        exposure=0.0,
        front=(),
        denied_candidates=tuple(candidates),
        unmet_needs=tuple(n.name for n in request.needs),
        violations=violations,
        elapsed=time.perf_counter() - start,
    )


def _run_nsga(model: ObjectiveModel, seed: int, pop_size: int, n_gen: int):
    n_allowed = int(model.allowed.sum())
    # Population bornée par la taille de l'espace de recherche (2**n) : sinon l'élimination des
    # doublons peine à produire des descendants nouveaux (espace presque épuisé).
    pop_size = min(pop_size, max(4, 2**n_allowed // 4))
    algorithm = NSGA2(
        pop_size=pop_size,
        sampling=AllowedSampling(model.allowed),
        crossover=TwoPointCrossover(),
        mutation=BitflipMutation(prob=1.0, prob_var=min(0.5, 2.0 / max(n_allowed, 1))),
        repair=AllowedRepair(model.allowed),
        eliminate_duplicates=True,
    )
    res = minimize(SelectionProblem(model), algorithm, ("n_gen", n_gen), seed=seed, verbose=False)
    return np.atleast_2d(res.X).astype(bool), np.atleast_2d(res.F)


def _pick(front: list[ParetoPoint], index: Mapping[str, int]) -> ParetoPoint:
    """Utilité maximale, puis exposition minimale, puis moins de colonnes, puis ordre canonique."""
    return min(
        front,
        key=lambda p: (
            -round(p.utility, _ROUND),
            round(p.exposure, _ROUND),
            len(p.columns),
            tuple(index[c] for c in p.columns),
        ),
    )


def optimize(
    request: OptimizationRequest,
    policy: Policy = DEFAULT_POLICY,
    catalog: Mapping[str, ColumnMeta] = DEFAULT_CATALOG,
    *,
    seed: int = SEED,
    pop_size: int = POP_SIZE,
    n_gen: int = N_GEN,
) -> OptimizationResult:
    start = time.perf_counter()
    validate(request, catalog)
    candidates = _candidates(request, catalog)
    if not candidates:
        return _empty(request, candidates, (), start)

    # Sonde PDP : décisions par colonne (indépendantes les unes des autres, ADR 0006).
    probe = decide_python(
        DecisionRequest(
            request.identity,
            tuple(candidates),
            request.aggregated,
            request.cohort_size,
            request.now,
            # Sonde optimiste, comme la cohorte : l'inférence dépend du résultat réel (groupes
            # exacts), inconnu ici. La décision finale (avec le vrai verdict) est celle du PDP.
            inference_ok=True,
        ),
        policy,
        catalog,
    )
    if probe.violations:  # UCON, k-anonymat : tout est refusé
        return _empty(request, candidates, probe.violations, start)
    denied = frozenset(c.column for c in probe.columns if c.access is Access.DENIED)

    model = build_model(request.needs, request.identity, policy, catalog, denied)
    unmet = tuple(
        need.name
        for need in request.needs
        if not any(c not in denied for c in need.alternatives)
    )
    if not model.allowed.any():  # rien d'autorisé : le seul point faisable est la sélection vide
        empty = _empty(request, candidates, (), start)
        return OptimizationResult(
            **{**empty.__dict__, "front": (ParetoPoint((), 0.0, 0.0),), "unmet_needs": unmet}
        )
    x, f = _run_nsga(model, seed, pop_size, n_gen)

    index = {n: i for i, n in enumerate(model.names)}
    points = {
        tuple(model.names[j] for j in np.flatnonzero(row)): ParetoPoint(
            tuple(model.names[j] for j in np.flatnonzero(row)), float(-fi[0]), float(fi[1])
        )
        for row, fi in zip(x, f, strict=True)
    }
    front = sorted(points.values(), key=lambda p: (p.exposure, -p.utility, len(p.columns)))
    best = _pick(front, index)

    if best.columns:  # garde-fou : jamais de colonne refusée par le PDP
        check = decide_python(
            DecisionRequest(
                request.identity, best.columns, request.aggregated, request.cohort_size,
                request.now, inference_ok=True,  # même sonde optimiste que ci-dessus
            ),
            policy,
            catalog,
        )
        assert check.verdict is not Verdict.DENIED, check

    return OptimizationResult(
        selected=best.columns,
        utility=best.utility,
        exposure=best.exposure,
        front=tuple(front),
        denied_candidates=tuple(c for c in candidates if c in denied),
        unmet_needs=unmet,
        violations=(),
        elapsed=time.perf_counter() - start,
    )
