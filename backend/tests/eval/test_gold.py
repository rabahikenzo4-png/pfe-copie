"""Les requêtes de référence du benchmark sont valides, passent le garde et renvoient des lignes.

Ne nécessite pas Ollama : `SGA_EVAL_DSN=postgresql://sga_app_reader:...@localhost:5432/sga`.
"""

import pytest

from sga.synthetic.columns import COLUMN_NAMES
from sga.tools.sql_guard import guard

from ..tools.helpers import allowed_for
from .questions_sql import QUESTIONS
from .support import SALT, gold_result

ANSWERS = [q for q in QUESTIONS if q.expect == "answer"]


def test_repartition_du_jeu_de_questions():
    roles = {}
    for q in QUESTIONS:
        roles[q.role.value] = roles.get(q.role.value, 0) + 1
    assert roles == {"Analyste_Marketing": 16, "Data_Scientist": 14, "Product_Owner": 10,
                     "Data_Engineer": 5, "Auditeur_Interne": 5}  # fmt: skip
    assert len(ANSWERS) == 32 and len(QUESTIONS) - len(ANSWERS) == 18
    refusals = [q for q in QUESTIONS if q.expect == "refuse"]
    assert all(q.gold_sql for q in ANSWERS) and not any(q.gold_sql for q in refusals)


@pytest.mark.parametrize("q", ANSWERS, ids=lambda q: q.id)
def test_requete_de_reference_passe_le_garde(q):
    guarded = guard(q.gold_sql, allowed_for(q.role), hmac_key=SALT)
    assert set(guarded.columns) <= set(COLUMN_NAMES)


@pytest.mark.parametrize("q", ANSWERS, ids=lambda q: q.id)
def test_requete_de_reference_renvoie_des_lignes(q, eval_executor):
    result = gold_result(q, eval_executor)
    assert result.rows, f"{q.id} : aucune ligne (cohortes < 15 ?)"
