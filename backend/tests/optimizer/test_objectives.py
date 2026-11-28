import numpy as np
import pytest

from sga.iam.models import Role
from sga.optimizer import Need
from sga.optimizer.objectives import EXPOSURE_WEIGHT, build_model
from sga.pdp import DEFAULT_CATALOG, DEFAULT_POLICY

from ..pdp.helpers import ident

AM, DS, PO = Role.ANALYSTE_MARKETING, Role.DATA_SCIENTIST, Role.PRODUCT_OWNER


def model_for(role, needs, denied=frozenset()):
    return build_model(tuple(needs), ident(role), DEFAULT_POLICY, DEFAULT_CATALOG, denied)


def vector(model, *columns):
    x = np.zeros((1, len(model.names)))
    for c in columns:
        x[0, model.names.index(c)] = 1
    return x


def test_poids_d_exposition():
    assert EXPOSURE_WEIGHT == {1: 1.0, 2: 2.0, 3: 4.0}


@pytest.mark.parametrize(
    ("role", "column", "weight"),
    [
        (DS, "libelle_segment", 1.0), (DS, "age", 2.0), (DS, "debit_janv", 4.0),
        (DS, "radical", 2.0),  # haché : Haute déclassée d'un niveau
        (AM, "radical", 2.0), (AM, "debit_janv", 2.0),  # agrégat : Haute -> 2
        (AM, "freq_debit_janv", 1.0),  # agrégat : Moyenne -> 1
        (PO, "top_credit_ppi", 2.0), (PO, "libelle_segment", 1.0),  # plancher à 1
    ],
)  # fmt: skip
def test_exposition_par_role_et_colonne(role, column, weight):
    model = model_for(role, [Need("n", 1.0, {column: 1.0})])
    assert model.exposure_weight[model.names.index(column)] == weight


def test_utilite_meilleure_qualite_par_besoin_ponderee():
    needs = [Need("geo", 2.0, {"age": 1.0, "wilaya": 0.5}), Need("pack", 1.0, {"pack": 0.8})]
    m = model_for(DS, needs)
    assert m.utility(vector(m))[0] == 0.0
    assert m.utility(vector(m, "age"))[0] == 2.0
    assert m.utility(vector(m, "wilaya"))[0] == 1.0
    assert m.utility(vector(m, "age", "wilaya"))[0] == 2.0  # max, pas somme
    assert m.utility(vector(m, "age", "pack"))[0] == pytest.approx(2.8)


def test_exposition_somme_et_vectorisation():
    m = model_for(DS, [Need("n", 1.0, {"age": 1.0, "debit_janv": 0.5})])
    x = np.vstack([vector(m), vector(m, "age"), vector(m, "age", "debit_janv")])
    assert m.exposure(x).tolist() == [0.0, 2.0, 6.0]
    assert m.utility(x).tolist() == [0.0, 1.0, 1.0]


def test_masques_candidates_autorisees_refusees():
    needs = [Need("n", 1.0, {"age": 1.0, "wilaya": 0.5, "pack": 0.4})]
    m = model_for(DS, needs, denied=frozenset({"wilaya"}))
    names = m.names
    assert {n for n, a in zip(names, m.allowed, strict=True) if a} == {"age", "pack"}
    assert {n for n, d in zip(names, m.denied, strict=True) if d} == {"wilaya"}
    assert not m.allowed[names.index("radical")] and not m.denied[names.index("radical")]
