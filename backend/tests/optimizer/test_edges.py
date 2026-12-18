import random
from datetime import timedelta

import pytest

from sga.iam.models import Role
from sga.optimizer import Need, optimize
from sga.pdp import DEFAULT_CATALOG, Access, DecisionRequest, decide_fast

from ..pdp.helpers import NOW, ROLES, ident
from .helpers import oreq, question_request
from .oracle import ORDER, exposure_weight, permitted, utility
from .questions import QUESTIONS

AM, DS = Role.ANALYSTE_MARKETING, Role.DATA_SCIENTIST


def n(name, importance=1.0, **alternatives):
    return Need(name, importance, dict(alternatives))


def test_ucon_expire_resultat_vide():
    needs = [n("segment", libelle_segment=1.0), n("geo", wilaya=1.0)]
    r = optimize(oreq(AM, needs, valid_until=NOW - timedelta(days=1)))
    assert r.selected == () and r.front == () and r.violations == ("ucon",)
    assert r.unmet_needs == ("segment", "geo")
    assert r.denied_candidates == ("wilaya", "libelle_segment")  # ordre des 39 variables


@pytest.mark.parametrize("cohort", [None, 0, 14])
def test_k_anonymat_resultat_vide(cohort):
    r = optimize(oreq(DS, [n("age", age=1.0)], cohort=cohort))
    assert r.selected == () and r.violations == ("k_anonymity",)
    assert optimize(oreq(DS, [n("age", age=1.0)], cohort=15)).selected == ("age",)


def test_aucun_besoin():
    r = optimize(oreq(AM, []))
    assert r.selected == () and r.unmet_needs == () and r.violations == () and r.front == ()


def test_aucune_colonne_autorisee_front_reduit_a_la_selection_vide():
    r = optimize(oreq(Role.DATA_ENGINEER, [n("geo", wilaya=1.0)]))
    assert r.selected == () and r.unmet_needs == ("geo",)
    assert [(p.columns, p.utility, p.exposure) for p in r.front] == [((), 0.0, 0.0)]
    assert r.denied_candidates == ("wilaya",)


def test_colonne_refusee_jamais_choisie_meme_si_meilleure_qualite():
    # En non-agrégé, debit_janv (qualité 1.0) est refusé : on ne l'obtient pas, même seul.
    r = optimize(oreq(AM, [n("flux", debit_janv=1.0, freq_debit_janv=0.3)], aggregated=False))
    assert r.selected == () and r.unmet_needs == ("flux",)
    assert r.denied_candidates == ("debit_janv", "freq_debit_janv")


def test_substitut_moins_sensible_prefere_a_qualite_egale():
    needs = [n("engagement", top_credit_ppi=1.0, top_engagement=1.0)]
    assert optimize(oreq(DS, needs)).selected == ("top_engagement",)  # Moyenne (2) < Haute (4)


def test_aucune_colonne_redondante_a_utilite_egale():
    needs = [n("geo", age=1.0, wilaya=1.0)]  # deux alternatives équivalentes (poids égaux)
    r = optimize(oreq(DS, needs))
    assert r.selected in (("age",), ("wilaya",))
    assert r.utility == 1.0 and r.exposure == 2.0


def test_qualite_inferieure_acceptee_quand_la_meilleure_est_refusee():
    # Product_Owner : wilaya refusée et aucune alternative autorisée -> besoin non satisfait
    needs = [n("geo", wilaya=1.0), n("profil", libelle_profil_sga=1.0, libelle_segment=0.5)]
    r = optimize(oreq(Role.PRODUCT_OWNER, needs))
    assert r.selected == ("libelle_profil_sga",) and r.unmet_needs == ("geo",)
    # Analyste : code_agence (0.7) accepté quand le meilleur (wilaya) est refusé par la politique
    from dataclasses import replace

    from sga.pdp import DEFAULT_POLICY

    modes = {r_: dict(m) for r_, m in DEFAULT_POLICY.modes.items()}
    del modes[AM]["wilaya"]
    policy = replace(DEFAULT_POLICY, modes=modes)
    r = optimize(oreq(AM, [n("geo", wilaya=1.0, code_agence=0.7)]), policy)
    assert r.selected == ("code_agence",) and r.utility == pytest.approx(0.7)
    assert r.unmet_needs == ()


@pytest.mark.parametrize(
    ("needs", "message"),
    [
        ([n("a", age=1.0), n("a", wilaya=1.0)], "double"),
        ([n("a", colonne_inventee=1.0)], "colonne inconnue"),
        ([n("a", age=0.0)], "qualité"),
        ([n("a", age=1.5)], "qualité"),
        ([n("a", 0.0, age=1.0)], "importance"),
        ([Need("a", 1.0, {})], "aucune colonne"),
    ],
)
def test_requetes_invalides_rejetees(needs, message):
    with pytest.raises(ValueError, match=message.split()[0]):
        optimize(oreq(AM, needs))


def test_front_de_pareto_valide():
    q = next(q for q in QUESTIONS if q.id == "D1")
    r = optimize(question_request(q))
    allowed = set(permitted(q))
    assert r.front and [p.exposure for p in r.front] == sorted(p.exposure for p in r.front)
    for p in r.front:
        assert set(p.columns) <= allowed  # faisable : aucune colonne refusée
        assert list(p.columns) == sorted(p.columns, key=ORDER.get)  # ordre des 39 variables
        assert p.utility == pytest.approx(utility(q, set(p.columns)))  # recalcul indépendant
        assert p.exposure == pytest.approx(sum(exposure_weight(q.role, c) for c in p.columns))
    for a in r.front:  # aucun point n'en domine un autre
        for b in r.front:
            dominates = a.utility >= b.utility and a.exposure <= b.exposure
            assert not dominates or (a.utility, a.exposure) == (b.utility, b.exposure)
    assert any(p.columns == r.selected for p in r.front)
    assert r.utility == max(p.utility for p in r.front)


def test_sonde_pdp_equivalente_a_decide_fast_sur_sous_ensembles_aleatoires():
    """L'optimiseur s'appuie sur des décisions colonne par colonne : elles sont indépendantes."""
    rng = random.Random(0)
    names = list(DEFAULT_CATALOG)
    for role in ROLES:
        for aggregated, cohort, expired in [(True, 100, False), (False, 100, False),
                                            (True, 5, False), (True, 100, True)]:  # fmt: skip
            identity = ident(role, valid_until=NOW - timedelta(days=1) if expired else None)

            def denied(columns, identity=identity, aggregated=aggregated, cohort=cohort):
                d = decide_fast(
                    DecisionRequest(identity, tuple(columns), aggregated, cohort, NOW, True)
                )
                return {c.column for c in d.columns if c.access is Access.DENIED}

            everything = denied(names)
            for _ in range(15):
                subset = rng.sample(names, rng.randint(1, 12))
                assert denied(subset) == everything & set(subset), (role, aggregated, cohort)
