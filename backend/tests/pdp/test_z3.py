"""Z3 : équivalence exhaustive avec le moteur Python + preuves d'invariants."""

import itertools
from dataclasses import replace
from datetime import timedelta

from sga.iam.models import Role
from sga.pdp import (
    DEFAULT_POLICY,
    Access,
    Compartment,
    Verdict,
    decide,
    decide_fast,
    verify_invariants,
)

from .helpers import ALL_COLUMNS, NOW, ROLES, req

RETAIL = DEFAULT_POLICY.required_direction[Compartment.METIER]

# (valid_until, libellé) : sans expiration, expiré, borne exacte (encore valide)
EXPIRY = [None, NOW - timedelta(microseconds=1), NOW]
SUBSETS = [
    ("radical",), ("radical", "age"), ("age", "wilaya"), ("top_carte", "credit_moto"),
    ("debit_janv", "freq_credit_mars"), ("libelle_segment", "top_client_actif", "pack"),
]  # fmt: skip


def test_equivalence_exhaustive_toutes_colonnes():
    """Contextes exhaustifs : 5 rôles x agrégé x cohorte x expiration x direction (180)."""
    grid = itertools.product(
        ROLES, [True, False], [None, 14, 15], EXPIRY, [None, "Autre"], [True, False]
    )
    count = 0
    for role, aggregated, cohort, valid_until, direction, inference in grid:
        r = req(
            role, ALL_COLUMNS, aggregated=aggregated, cohort=cohort,
            valid_until=valid_until, direction=direction, inference_ok=inference,
        )  # fmt: skip
        assert decide(r) == decide_fast(r), (
            role, aggregated, cohort, valid_until, direction, inference,
        )  # fmt: skip
        count += 1
    assert count == 360


def test_equivalence_verdicts_sur_sous_ensembles():
    n = 0
    for role, aggregated, cohort, subset in itertools.product(
        ROLES, [True, False], [14, 15], SUBSETS
    ):
        r = req(role, subset, aggregated=aggregated, cohort=cohort)
        assert decide(r) == decide_fast(r), (role, aggregated, cohort, subset)
        n += 1
    assert n == 120


def test_equivalence_sur_politiques_personnalisees():
    sod = frozenset({(Role.ANALYSTE_MARKETING, Compartment.METIER)})
    low_ds = {**DEFAULT_POLICY.clearance, Role.DATA_SCIENTIST: (Compartment.METIER, 1)}
    policies = [
        replace(DEFAULT_POLICY, required_direction={}),
        replace(DEFAULT_POLICY, k=20),
        replace(DEFAULT_POLICY, sod_forbidden=sod),
        replace(DEFAULT_POLICY, clearance=low_ds),
    ]
    for policy in policies:
        for role, cohort in itertools.product(ROLES, [15, 19, 20]):
            r = req(role, ALL_COLUMNS, aggregated=True, cohort=cohort)
            assert decide(r, policy) == decide_fast(r, policy)


def test_invariants_de_securite_prouves():
    proofs = verify_invariants()
    assert proofs, "aucune propriété vérifiée"
    assert all(proofs.values()), {k: v for k, v in proofs.items() if not v}
    assert len(proofs) == 9
    assert proofs["inference_bloque_tout"]


def test_verification_detecte_une_politique_defaillante():
    """Une politique laxiste doit faire échouer les invariants (la preuve est réelle)."""
    modes = {r: dict(m) for r, m in DEFAULT_POLICY.modes.items()}
    modes[Role.PRODUCT_OWNER]["age"] = Access.CLEAR
    modes[Role.PRODUCT_OWNER]["radical"] = Access.CLEAR
    modes[Role.DATA_ENGINEER] = {"age": Access.CLEAR}
    bad = replace(
        DEFAULT_POLICY,
        modes=modes,
        clearance={
            **DEFAULT_POLICY.clearance,
            Role.PRODUCT_OWNER: (Compartment.METIER, 3),
            Role.DATA_ENGINEER: (Compartment.METIER, 3),
        },
        required_direction={},
        sod_forbidden=frozenset(),
    )
    proofs = verify_invariants(bad)
    assert not proofs["product_owner_toujours_agrege"]
    assert not proofs["radical_jamais_en_clair"]
    assert not proofs["technique_et_audit_jamais_acces"]
    assert proofs["expiration_bloque_tout"] and proofs["k_anonymat_bloque_tout"]


def test_inference_detectee_bloque_tout_dans_les_deux_moteurs():
    """Une inférence détectée refuse toute colonne, quel que soit le rôle (ADR 0010)."""
    for role, engine in itertools.product(ROLES, (decide, decide_fast)):
        d = engine(req(role, ["age", "wilaya"], inference_ok=False))
        assert d.verdict is Verdict.DENIED and "inference" in d.violations, role
        assert all(c.access is Access.DENIED for c in d.columns), role
    ok = decide(req(Role.ANALYSTE_MARKETING, ["age"], inference_ok=True))
    assert ok.verdict is Verdict.GRANTED and "inference" not in ok.violations


def test_decision_z3_rapide_pour_une_requete_utilisateur():
    import time

    start = time.perf_counter()
    d = decide(req(Role.DATA_SCIENTIST, ["radical", "age", "debit_janv"], cohort=50))
    assert d.verdict is Verdict.GRANTED_WITH_MASKING
    assert time.perf_counter() - start < 2.0
