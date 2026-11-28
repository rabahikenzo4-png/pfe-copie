"""Règles individuelles, cas limites, fail-closed et politiques personnalisées."""

from dataclasses import replace
from datetime import timedelta

import pytest

from sga.iam.models import Role
from sga.pdp import (
    DEFAULT_POLICY,
    Access,
    Compartment,
    DecisionRequest,
    Policy,
    Verdict,
    decide,
    decide_fast,
)

from .helpers import NOW, ident, req

ENGINES = pytest.mark.parametrize("engine", [decide_fast, decide], ids=["python", "z3"])
AM, DS, PO = Role.ANALYSTE_MARKETING, Role.DATA_SCIENTIST, Role.PRODUCT_OWNER


# --- k-anonymat (k = 15) ---
@ENGINES
@pytest.mark.parametrize(
    ("cohort", "ok"), [(None, False), (-1, False), (0, False), (14, False), (15, True), (16, True)]
)
@pytest.mark.parametrize("role", [AM, DS, PO])
def test_k_anonymat_seuil_15(engine, role, cohort, ok):
    d = engine(req(role, ["libelle_segment"], cohort=cohort))
    assert (d.verdict is Verdict.GRANTED) is ok
    assert d.violations == (() if ok else ("k_anonymity",))
    assert (d.denied_columns == ()) is ok


@ENGINES
def test_data_scientist_k_exige_meme_hors_agregat(engine):
    d = engine(req(DS, ["radical", "age"], aggregated=False, cohort=14))
    assert d.verdict is Verdict.DENIED and d.violations == ("k_anonymity",)
    d = engine(req(DS, ["radical", "age"], aggregated=False, cohort=15))
    assert d.verdict is Verdict.GRANTED_WITH_MASKING
    assert [c.access for c in d.columns] == [Access.HASHED, Access.CLEAR]


# --- UCON ---
@ENGINES
def test_ucon_bornes(engine):
    cols = ["libelle_segment"]
    assert engine(req(AM, cols, valid_until=NOW + timedelta(seconds=1))).verdict is Verdict.GRANTED
    assert engine(req(AM, cols, valid_until=NOW)).verdict is Verdict.GRANTED  # borne incluse
    just_after = NOW - timedelta(microseconds=1)
    d = engine(req(AM, cols, valid_until=just_after))
    assert d.verdict is Verdict.DENIED and d.violations == ("ucon",)
    assert d.columns[0].access is Access.DENIED


@ENGINES
@pytest.mark.parametrize("role", [AM, DS, PO])
def test_ucon_expire_bloque_tous_les_roles(engine, role):
    d = engine(req(role, ["libelle_segment"], valid_until=NOW - timedelta(days=1)))
    assert d.verdict is Verdict.DENIED and "ucon" in d.violations


# --- ABAC, MLS, SoD (avec la politique réelle puis des politiques modifiées) ---
@ENGINES
def test_abac_mauvaise_direction(engine):
    d = engine(req(AM, ["libelle_segment"], direction="Direction des Risques"))
    assert d.verdict is Verdict.DENIED and d.columns[0].violations == ("abac",)


@ENGINES
def test_abac_non_exige_sans_direction_requise(engine):
    policy = replace(DEFAULT_POLICY, required_direction={})
    d = engine(req(AM, ["libelle_segment"], direction="Direction des Risques"), policy)
    assert d.verdict is Verdict.GRANTED


@ENGINES
def test_mls_compartiment_different(engine):
    clearance = {**DEFAULT_POLICY.clearance, AM: (Compartment.AUDIT, 3)}
    d = engine(req(AM, ["libelle_segment"]), replace(DEFAULT_POLICY, clearance=clearance))
    assert d.verdict is Verdict.DENIED and d.columns[0].violations == ("mls",)


@ENGINES
def test_mls_rang_insuffisant_et_declassification(engine):
    low = {**DEFAULT_POLICY.clearance, AM: (Compartment.METIER, 1)}
    policy = replace(DEFAULT_POLICY, clearance=low)
    # Faible (rang 1) passe ; Moyenne (rang 2, en clair) est refusée par MLS.
    assert engine(req(AM, ["libelle_segment"]), policy).verdict is Verdict.GRANTED
    d = engine(req(AM, ["age"]), policy)
    assert d.columns[0].violations == ("mls",)
    # radical (Haute=3) masqué => rang effectif 2 > 1 : refusé ; avec rang 2 : accordé.
    assert engine(req(AM, ["radical"]), policy).columns[0].violations == ("mls",)
    ok = {**DEFAULT_POLICY.clearance, AM: (Compartment.METIER, 2)}
    d = engine(req(AM, ["radical"]), replace(DEFAULT_POLICY, clearance=ok))
    assert d.verdict is Verdict.GRANTED_WITH_MASKING


@ENGINES
def test_declassification_plancher_a_1(engine):
    # Colonne Faible (rang 1) en agrégat : rang effectif max(1, 0) = 1.
    policy = replace(
        DEFAULT_POLICY, clearance={**DEFAULT_POLICY.clearance, PO: (Compartment.METIER, 1)}
    )
    assert engine(req(PO, ["libelle_segment"]), policy).verdict is Verdict.GRANTED


@ENGINES
def test_sod_interdit_meme_si_le_reste_autorise(engine):
    sod = frozenset({(AM, Compartment.METIER)})
    d = engine(req(AM, ["libelle_segment"]), replace(DEFAULT_POLICY, sod_forbidden=sod))
    assert d.verdict is Verdict.DENIED and d.columns[0].violations == ("sod",)


# --- Verdicts ---
@ENGINES
def test_verdicts(engine):
    assert engine(req(AM, ["libelle_segment", "wilaya"])).verdict is Verdict.GRANTED
    assert engine(req(AM, ["radical", "wilaya"])).verdict is Verdict.GRANTED_WITH_MASKING
    d = engine(req(AM, ["radical", "debit_janv"], aggregated=False))
    assert d.verdict is Verdict.DENIED
    assert d.denied_columns == ("debit_janv",)  # radical reste exploitable pour l'optimiseur


# --- Fail-closed ---
@ENGINES
def test_aucune_colonne(engine):
    d = engine(req(AM, []))
    assert d.verdict is Verdict.DENIED and d.violations == ("no_columns",) and d.columns == ()


@ENGINES
def test_colonne_inconnue(engine):
    d = engine(req(DS, ["age", "colonne_inventee"]))
    assert d.verdict is Verdict.DENIED and d.violations == ("unknown_column",)
    assert [(c.column, c.violations) for c in d.columns] == [
        ("age", ()), ("colonne_inventee", ("unknown_column",)),
    ]  # fmt: skip


def test_requete_exige_des_dates_avec_fuseau():
    naive = NOW.replace(tzinfo=None)
    with pytest.raises(ValueError, match="now"):
        DecisionRequest(ident(AM), ("age",), True, 100, naive, True)
    with pytest.raises(ValueError, match="valid_until"):
        DecisionRequest(ident(AM, valid_until=naive), ("age",), True, 100, NOW, True)


def test_politique_exige_une_habilitation_par_role():
    incomplete = {r: v for r, v in DEFAULT_POLICY.clearance.items() if r is not AM}
    with pytest.raises(ValueError, match="Analyste_Marketing|ANALYSTE_MARKETING"):
        replace(DEFAULT_POLICY, clearance=incomplete)
    assert isinstance(DEFAULT_POLICY, Policy)


def test_decision_serialisable_pour_l_audit():
    d = decide(req(AM, ["radical", "debit_janv"], aggregated=False))
    out = d.to_dict()
    assert out["verdict"] == "DENIED" and out["policy_version"] == DEFAULT_POLICY.version
    assert out["columns"][0] == {"column": "radical", "access": "MASKED", "violations": []}
    assert out["columns"][1]["violations"] == ["aggregate_required"]
