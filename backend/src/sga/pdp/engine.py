"""Moteur Python pur (chemin rapide, utilisé par l'optimiseur NSGA-II en Phase 5)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from sga.pdp.model import (
    Access,
    ColumnDecision,
    ColumnFacts,
    ColumnMeta,
    Decision,
    DecisionRequest,
    Verdict,
)
from sga.pdp.policy import DEFAULT_CATALOG, DEFAULT_POLICY, Policy

_DECLASSIFYING = frozenset({Access.MASKED, Access.HASHED, Access.AGGREGATE_ONLY})
_MASKING = frozenset({Access.MASKED, Access.HASHED})


def effective_rank(rank: int, mode: Access) -> int:
    """Masquage, pseudonymisation et agrégation déclassent d'un niveau MLS (plancher 1)."""
    return max(1, rank - 1) if mode in _DECLASSIFYING else rank


def column_facts(
    policy: Policy, request: DecisionRequest, meta: ColumnMeta, column: str
) -> ColumnFacts:
    ident = request.identity
    mode = policy.mode(ident.role, column)
    compartment, clearance = policy.clearance[ident.role]
    required = policy.required_direction.get(meta.compartment)
    return ColumnFacts(
        mode=mode,
        rbac=mode is not Access.DENIED,
        aggregate_required=mode is not Access.AGGREGATE_ONLY or request.aggregated,
        mls=compartment == meta.compartment and clearance >= effective_rank(meta.rank, mode),
        abac=required is None or ident.direction == required,
        sod=(ident.role, meta.compartment) not in policy.sod_forbidden,
    )


def ucon_ok(request: DecisionRequest) -> bool:
    """UCON : l'accès cesse dès que `valid_until` est dépassé (bornes incluses)."""
    valid_until = request.identity.valid_until
    return valid_until is None or request.now <= valid_until


def k_ok(request: DecisionRequest, policy: Policy) -> bool:
    return request.cohort_size is not None and request.cohort_size >= policy.k


def inference_ok(request: DecisionRequest) -> bool:
    """Anti-inférence : le détecteur (hors PDP) doit avoir explicitement libéré la requête."""
    return request.inference_ok


def precheck(
    request: DecisionRequest, catalog: Mapping[str, ColumnMeta], version: str
) -> Decision | None:
    """Fail-closed sur une requête mal formée : aucune colonne ou colonne inconnue."""
    if not request.columns:
        return Decision(Verdict.DENIED, (), ("no_columns",), version)
    unknown = {c for c in request.columns if c not in catalog}
    if unknown:
        cols = tuple(
            ColumnDecision(c, Access.DENIED, ("unknown_column",) if c in unknown else ())
            for c in request.columns
        )
        return Decision(Verdict.DENIED, cols, ("unknown_column",), version)
    return None


def assemble(
    request: DecisionRequest,
    facts: Sequence[ColumnFacts],
    ucon: bool,
    k: bool,
    inference: bool,
    version: str,
) -> Decision:
    """Agrège les résultats de règles en décision (commun aux moteurs Python et Z3)."""
    global_violations = tuple(
        rule
        for rule, ok in (("ucon", ucon), ("k_anonymity", k), ("inference", inference))
        if not ok
    )
    decisions = []
    for name, f in zip(request.columns, facts, strict=True):
        violations = tuple(rule for rule, ok in f.checks() if not ok)
        allowed = not violations and not global_violations
        decisions.append(ColumnDecision(name, f.mode if allowed else Access.DENIED, violations))
    if any(d.access is Access.DENIED for d in decisions):
        verdict = Verdict.DENIED
    elif any(d.access in _MASKING for d in decisions):
        verdict = Verdict.GRANTED_WITH_MASKING
    else:
        verdict = Verdict.GRANTED
    return Decision(verdict, tuple(decisions), global_violations, version)


def decide_python(
    request: DecisionRequest,
    policy: Policy = DEFAULT_POLICY,
    catalog: Mapping[str, ColumnMeta] = DEFAULT_CATALOG,
) -> Decision:
    early = precheck(request, catalog, policy.version)
    if early is not None:
        return early
    facts = [column_facts(policy, request, catalog[c], c) for c in request.columns]
    return assemble(
        request, facts, ucon_ok(request), k_ok(request, policy), inference_ok(request),
        policy.version,
    )
