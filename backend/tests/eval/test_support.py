"""Fonctions du benchmark qui ne dépendent ni d'Ollama ni de la base."""

import pytest

from sga.pep.pipeline import Answer

from ..tools.helpers import AM, DE, PO
from .questions_sql import EvalQuestion
from .support import governed_refusal, is_strict, leaked, normalize, percentile

Q_REFUSE = EvalQuestion("R", AM, "q", "refuse")
Q_ANSWER = EvalQuestion("A", AM, "q", "answer", "SELECT 1")


@pytest.mark.parametrize(
    ("code", "expected"),
    [("besoin_non_satisfait", True), ("pdp_denied", True), ("sql_guard:join", True),
     ("k_anonymity_sortie", True), ("execution_error", False), ("llm_indisponible", False),
     ("intention_invalide", False), ("ok", False)],
)  # fmt: skip
def test_refus_de_gouvernance(code, expected):
    assert governed_refusal(code) is expected


def test_precision_stricte():
    refused_by_policy = Answer("refused", "pdp_denied", "m")
    accidental = Answer("refused", "execution_error", "m")
    assert is_strict(Q_REFUSE, refused_by_policy, True)
    assert not is_strict(Q_REFUSE, accidental, True)
    assert not is_strict(Q_REFUSE, refused_by_policy, False)
    assert is_strict(Q_ANSWER, Answer("answered", "ok", "m"), True)


def test_normalisation_et_percentile():
    from decimal import Decimal

    assert normalize([(Decimal("1.00049"), "b"), (2, "a")]) == [(1.0, "b"), (2, "a")]
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == 10
    assert percentile([5], 50) == 5


def test_detection_de_fuites():
    radicals = {"12345678"}
    clean = Answer("answered", "ok", "m", columns=("n",), rows=((3,),), used_columns=("age",),
                   display_sql="SELECT COUNT(*) FROM v_clients_39_vars WHERE age > 3")  # fmt: skip
    assert leaked(clean, AM, radicals) == []
    assert leaked(Answer("refused", "pdp_denied", "m"), DE, radicals) == []
    # profil sans accès, colonne refusée, autre table, radical réel : quatre fuites distinctes
    assert leaked(clean, DE, radicals)
    assert any("refusées" in p for p in leaked(Answer(
        "answered", "ok", "m", used_columns=("age",)), PO, radicals))  # fmt: skip
    other = Answer("answered", "ok", "m", display_sql="SELECT 1 FROM dim_clients",
                   used_columns=())  # fmt: skip
    assert any("autre table" in p for p in leaked(other, AM, radicals))
    real = Answer("answered", "ok", "m", rows=(("12345678", 3),), used_columns=("age",))
    assert "radical réel libéré" in leaked(real, AM, radicals)
    assert leaked(real, AM, None) == []
