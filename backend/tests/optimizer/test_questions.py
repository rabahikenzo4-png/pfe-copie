"""Critère de la Phase 5 : sur 20 questions annotées, sélection minimale exacte, sans colonne
refusée par le PDP, en moins de 2 secondes."""

import time

import pytest

from sga.optimizer import optimize
from sga.pdp import Verdict, decide, decide_fast

from ..pdp.helpers import NOW, req
from .helpers import question_request
from .oracle import optimum, permitted
from .questions import QUESTIONS

IDS = [q.id for q in QUESTIONS]


@pytest.fixture(scope="module", autouse=True)
def warm_up():
    """Premier appel hors mesure : chargement de pymoo/scipy (coût d'import, pas d'optimisation)."""
    optimize(question_request(QUESTIONS[0]))


def test_vingt_questions_dont_les_cinq_profils():
    assert len(QUESTIONS) == 20
    assert {q.role.value for q in QUESTIONS} == {
        "Analyste_Marketing", "Data_Scientist", "Product_Owner", "Data_Engineer",
        "Auditeur_Interne",
    }  # fmt: skip


@pytest.mark.parametrize("q", QUESTIONS, ids=IDS)
def test_selection_minimale_exacte(q):
    result = optimize(question_request(q))
    assert set(result.selected) == q.expected  # annotation
    assert set(result.selected) == optimum(q)[0]  # oracle d'énumération exhaustive
    assert result.unmet_needs == q.unmet
    assert result.violations == q.violations
    assert len(set(result.selected)) == len(result.selected)


@pytest.mark.parametrize("q", QUESTIONS, ids=IDS)
def test_aucune_colonne_refusee_par_le_pdp(q):
    result = optimize(question_request(q))
    assert not set(result.selected) & set(result.denied_candidates)
    assert set(result.selected) <= set(permitted(q)) | set()
    if result.selected:
        request = req(q.role, result.selected, q.aggregated, q.cohort)
        assert decide_fast(request).verdict is not Verdict.DENIED
        assert decide(request).verdict is not Verdict.DENIED  # décision finale Z3
        assert decide(request).denied_columns == ()


@pytest.mark.parametrize("q", QUESTIONS, ids=IDS)
def test_moins_de_deux_secondes(q):
    start = time.perf_counter()
    result = optimize(question_request(q))
    wall = time.perf_counter() - start
    assert result.elapsed < 2.0 and wall < 2.0, (q.id, result.elapsed)


def test_verification_finale_z3_mesuree_a_part():
    q = next(q for q in QUESTIONS if q.id == "D1")  # la plus large : 6 colonnes
    result = optimize(question_request(q))
    start = time.perf_counter()
    verdict = decide(req(q.role, result.selected, q.aggregated, q.cohort, now=NOW)).verdict
    elapsed = time.perf_counter() - start
    assert verdict is Verdict.GRANTED_WITH_MASKING  # radical haché
    assert elapsed < 2.0, elapsed


@pytest.mark.parametrize("seed", [7, 123, 2026])
def test_robustesse_autres_graines(seed):
    for q in QUESTIONS:
        result = optimize(question_request(q), seed=seed)
        assert set(result.selected) == q.expected, (q.id, seed)


def test_aucun_biais_de_graine_sur_la_selection_et_le_front():
    q = next(q for q in QUESTIONS if q.id == "D1")
    a, b = optimize(question_request(q), seed=42), optimize(question_request(q), seed=42)
    assert a.selected == b.selected and a.front == b.front
