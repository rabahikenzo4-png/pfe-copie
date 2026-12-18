"""Moteur symbolique Z3 : évalue la même politique en logique et prouve ses invariants.

- `decide_z3` : décision finale d'une requête utilisateur (les règles sont résolues par Z3).
- `verify_invariants` : preuves sur entrées *symboliques* (rôle, agrégation, cohorte, temps).
Un contexte Z3 neuf est créé par appel : le contexte global de Z3 n'est pas thread-safe.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import z3

from sga.iam.models import Role
from sga.pdp.engine import assemble, precheck
from sga.pdp.model import Access, ColumnFacts, ColumnMeta, Compartment, Decision, DecisionRequest
from sga.pdp.policy import DEFAULT_CATALOG, DEFAULT_POLICY, FLUX, Policy

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_MICRO = timedelta(microseconds=1)


def _micros(moment: datetime) -> int:
    return (moment - _EPOCH) // _MICRO  # entier exact (pas de flottant)


@dataclass(frozen=True)
class ColumnExprs:
    mode: z3.ArithRef
    rbac: z3.BoolRef
    aggregate_required: z3.BoolRef
    mls: z3.BoolRef
    abac: z3.BoolRef
    sod: z3.BoolRef

    def allowed(self) -> z3.BoolRef:
        return z3.And(self.rbac, self.aggregate_required, self.mls, self.abac, self.sod)


class _Encoder:
    def __init__(self, policy: Policy, catalog: Mapping[str, ColumnMeta]) -> None:
        self.policy, self.catalog = policy, catalog
        self.ctx = z3.Context()
        self.role_sort, consts = z3.EnumSort("Role", [r.name for r in Role], ctx=self.ctx)
        self.role_const = dict(zip(Role, consts, strict=True))
        self.role = z3.Const("role", self.role_sort)
        self.aggregated = z3.Bool("aggregated", self.ctx)
        self.cohort = z3.Int("cohort", self.ctx)
        self.cohort_known = z3.Bool("cohort_known", self.ctx)
        self.now = z3.Int("now", self.ctx)
        self.has_valid_until = z3.Bool("has_valid_until", self.ctx)
        self.valid_until = z3.Int("valid_until", self.ctx)
        self.inference = z3.Bool("inference_ok", self.ctx)
        self.direction_ok = {c: z3.Bool(f"direction_ok_{c.name}", self.ctx) for c in Compartment}

    # --- aides ---
    def _int(self, value: int) -> z3.ArithRef:
        return z3.IntVal(value, self.ctx)

    def _bool(self, value: bool) -> z3.BoolRef:
        return z3.BoolVal(value, self.ctx)

    def _by_role(self, value_of: Callable[[Role], int]) -> z3.ArithRef:
        """Expression entière dépendant du rôle (symbolique) : cascade de If."""
        roles = list(Role)
        expr = self._int(value_of(roles[-1]))
        for role in reversed(roles[:-1]):
            expr = z3.If(self.role == self.role_const[role], self._int(value_of(role)), expr)
        return expr

    # --- entrées concrètes d'une requête ---
    def inputs(self, request: DecisionRequest) -> list[z3.BoolRef]:
        ident = request.identity
        valid_until = ident.valid_until
        facts = [
            self.role == self.role_const[ident.role],
            self.aggregated == self._bool(request.aggregated),
            self.cohort_known == self._bool(request.cohort_size is not None),
            self.cohort == self._int(request.cohort_size or 0),
            self.inference == self._bool(request.inference_ok),
            self.now == self._int(_micros(request.now)),
            self.has_valid_until == self._bool(valid_until is not None),
            self.valid_until == self._int(0 if valid_until is None else _micros(valid_until)),
        ]
        required = self.policy.required_direction
        facts += [
            self.direction_ok[c] == self._bool(ident.direction == required.get(c))
            for c in Compartment
        ]
        return facts

    # --- politique encodée ---
    def ucon_ok(self) -> z3.BoolRef:
        return z3.Not(z3.And(self.has_valid_until, self.now > self.valid_until))

    def k_ok(self) -> z3.BoolRef:
        return z3.And(self.cohort_known, self.cohort >= self._int(self.policy.k))

    def inference_ok(self) -> z3.BoolRef:
        return self.inference

    def column(self, name: str) -> ColumnExprs:
        policy, meta = self.policy, self.catalog[name]
        mode = self._by_role(lambda r: int(policy.mode(r, name)))
        masking = z3.Or(mode == int(Access.MASKED), mode == int(Access.HASHED))
        declassified = z3.Or(masking, mode == int(Access.AGGREGATE_ONLY))
        effective = z3.If(
            declassified, self._int(max(1, meta.rank - 1)), self._int(meta.rank)
        )
        compartment = self._by_role(lambda r: int(policy.clearance[r][0]))
        clearance = self._by_role(lambda r: policy.clearance[r][1])
        required = policy.required_direction.get(meta.compartment)
        forbidden = [
            self.role == self.role_const[r]
            for (r, c) in policy.sod_forbidden
            if c == meta.compartment
        ]
        return ColumnExprs(
            mode=mode,
            rbac=mode != int(Access.DENIED),
            aggregate_required=z3.Or(mode != int(Access.AGGREGATE_ONLY), self.aggregated),
            mls=z3.And(compartment == int(meta.compartment), clearance >= effective),
            abac=self._bool(True) if required is None else self.direction_ok[meta.compartment],
            sod=z3.Not(z3.Or(*forbidden)) if forbidden else self._bool(True),
        )

    def allowed(self, name: str) -> z3.BoolRef:
        return z3.And(
            self.column(name).allowed(), self.ucon_ok(), self.k_ok(), self.inference_ok()
        )


def decide_z3(
    request: DecisionRequest,
    policy: Policy = DEFAULT_POLICY,
    catalog: Mapping[str, ColumnMeta] = DEFAULT_CATALOG,
) -> Decision:
    early = precheck(request, catalog, policy.version)
    if early is not None:
        return early

    enc = _Encoder(policy, catalog)
    solver = z3.Solver(ctx=enc.ctx)
    solver.add(*enc.inputs(request))

    def bool_var(name: str, expr: z3.BoolRef) -> z3.BoolRef:
        var = z3.Bool(name, enc.ctx)
        solver.add(var == expr)
        return var

    ucon = bool_var("ucon", enc.ucon_ok())
    k = bool_var("k_anonymity", enc.k_ok())
    inference = bool_var("inference", enc.inference_ok())
    columns = []
    for i, name in enumerate(request.columns):
        e = enc.column(name)
        mode = z3.Int(f"mode_{i}", enc.ctx)
        solver.add(mode == e.mode)
        columns.append(
            (
                mode,
                bool_var(f"rbac_{i}", e.rbac),
                bool_var(f"aggregate_required_{i}", e.aggregate_required),
                bool_var(f"mls_{i}", e.mls),
                bool_var(f"abac_{i}", e.abac),
                bool_var(f"sod_{i}", e.sod),
            )
        )
    status = solver.check()
    assert status == z3.sat, status
    model = solver.model()

    def truth(var: z3.BoolRef) -> bool:
        return z3.is_true(model.eval(var, model_completion=True))

    facts = [
        ColumnFacts(
            mode=Access(model.eval(mode, model_completion=True).as_long()),
            rbac=truth(rbac),
            aggregate_required=truth(agg),
            mls=truth(mls),
            abac=truth(abac),
            sod=truth(sod),
        )
        for mode, rbac, agg, mls, abac, sod in columns
    ]
    return assemble(request, facts, truth(ucon), truth(k), truth(inference), policy.version)


def verify_invariants(
    policy: Policy = DEFAULT_POLICY, catalog: Mapping[str, ColumnMeta] = DEFAULT_CATALOG
) -> dict[str, bool]:
    """Prouve des propriétés de sécurité sur toutes les entrées possibles.

    Chaque propriété est niée puis soumise à Z3 : `True` = insatisfiable = prouvée.
    """
    names = list(catalog)

    def proven(build: Callable[[_Encoder], z3.BoolRef]) -> bool:
        enc = _Encoder(policy, catalog)
        solver = z3.Solver(ctx=enc.ctx)
        solver.add(build(enc))  # formule de VIOLATION
        return solver.check() == z3.unsat

    def any_allowed(enc: _Encoder, columns: list[str] = names) -> z3.BoolRef:
        return z3.Or(*[enc.allowed(n) for n in columns])

    def is_role(enc: _Encoder, *roles: Role) -> z3.BoolRef:
        return z3.Or(*[enc.role == enc.role_const[r] for r in roles])

    haute = [n for n, m in catalog.items() if m.rank == 3]
    return {
        "technique_et_audit_jamais_acces": proven(
            lambda e: z3.And(is_role(e, Role.DATA_ENGINEER, Role.AUDITEUR_INTERNE), any_allowed(e))
        ),
        "radical_jamais_en_clair": proven(
            lambda e: z3.And(e.allowed("radical"), e.column("radical").mode == int(Access.CLEAR))
        ),
        "expiration_bloque_tout": proven(lambda e: z3.And(z3.Not(e.ucon_ok()), any_allowed(e))),
        "k_anonymat_bloque_tout": proven(lambda e: z3.And(z3.Not(e.k_ok()), any_allowed(e))),
        "inference_bloque_tout": proven(
            lambda e: z3.And(z3.Not(e.inference_ok()), any_allowed(e))
        ),
        "agregat_seul_jamais_hors_agregat": proven(
            lambda e: z3.Or(
                *[
                    z3.And(
                        e.allowed(n),
                        e.column(n).mode == int(Access.AGGREGATE_ONLY),
                        z3.Not(e.aggregated),
                    )
                    for n in names
                ]
            )
        ),
        "product_owner_toujours_agrege": proven(
            lambda e: z3.And(is_role(e, Role.PRODUCT_OWNER), z3.Not(e.aggregated), any_allowed(e))
        ),
        "haute_en_clair_reservee_data_scientist": proven(
            lambda e: z3.Or(
                *[
                    z3.And(
                        z3.Not(is_role(e, Role.DATA_SCIENTIST)),
                        e.allowed(n),
                        e.column(n).mode == int(Access.CLEAR),
                    )
                    for n in haute
                ]
            )
        ),
        "flux_jamais_en_clair_hors_data_scientist": proven(
            lambda e: z3.Or(
                *[
                    z3.And(
                        z3.Not(is_role(e, Role.DATA_SCIENTIST)),
                        e.allowed(n),
                        e.column(n).mode == int(Access.CLEAR),
                    )
                    for n in FLUX
                ]
            )
        ),
    }
