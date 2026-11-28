import numpy as np
import pytest

from sga.synthetic.columns import (
    BINARY_COLUMNS,
    COLUMN_NAMES,
    COLUMNS,
    DIM_COLUMNS,
    FLUX_T1_COLUMNS,
    SCORE_COLUMNS,
)
from sga.synthetic.domains import AGE_MAX, AGE_MIN, PROFILS, SEGMENTS, WILAYAS
from sga.synthetic.generate import N_CLIENTS, N_MOIS, dataset_hash, generate


@pytest.fixture(scope="module")
def full():
    return generate()


def test_dictionnaire_39_variables():
    assert len(COLUMNS) == 39
    assert len(DIM_COLUMNS) == 27 and len(FLUX_T1_COLUMNS) == 12
    assert [c.num for c in COLUMNS] == list(range(1, 40))
    assert len(set(COLUMN_NAMES)) == 39
    assert all(n == n.lower() and " " not in n for n in COLUMN_NAMES)  # snake_case


def test_dictionnaire_conforme_au_cahier():
    by_name = {c.name: c for c in COLUMNS}
    assert by_name["radical"].sensitivity == "Haute"
    assert by_name["debit_janv"].sensitivity == "Haute"
    assert by_name["freq_debit_janv"].sensitivity == "Moyenne"
    assert by_name["age"].sensitivity == "Moyenne"
    assert by_name["top_credit_ppi"].sensitivity == "Haute"
    assert by_name["credit_mars"].num == 38 and by_name["freq_credit_mars"].num == 39
    assert COLUMN_NAMES[27:30] == ["debit_janv", "freq_debit_janv", "credit_janv"]


def test_effectifs(full):
    assert N_CLIENTS == 50_000 and N_MOIS == 12
    assert all(len(a) == 50_000 for a in full.clients.values())
    assert all(len(a) == 600_000 for a in full.flux.values())
    assert len(set(full.clients["radical"].tolist())) == 50_000


def test_domaines(full):
    c = full.clients
    for name in BINARY_COLUMNS:
        assert set(np.unique(c[name]).tolist()) <= {0, 1}, name
    for name in SCORE_COLUMNS + ["score_attrition"]:
        assert c[name].min() >= 0 and c[name].max() <= 1, name
    assert c["age"].min() >= AGE_MIN and c["age"].max() <= AGE_MAX
    assert set(c["wilaya"].tolist()) <= set(WILAYAS)
    assert set(c["libelle_profil_sga"].tolist()) <= set(PROFILS)
    assert set(c["libelle_segment"].tolist()) <= set(SEGMENTS)
    assert all(len(x) == 8 for x in c["radical"].tolist()[:1000])
    assert all(len(x) == 3 for x in c["code_agence"].tolist()[:1000])


def test_flux(full):
    f = full.flux
    assert set(np.unique(f["mois"]).tolist()) == set(range(1, 13))
    assert f["debit"].min() >= 0 and f["credit"].min() >= 0
    # fréquence nulle <=> montant nul
    assert ((f["debit"] == 0) == (f["freq_debit"] == 0)).all()
    assert ((f["credit"] == 0) == (f["freq_credit"] == 0)).all()


def test_coherences_metier(full):
    c = full.clients
    assert (c["pack"] <= c["cpt_cheque_dinars_115"]).all()
    expected = np.maximum.reduce(
        [c["top_credit_ppi"], c["top_credit_ppo"], c["credit_moto"], c["credit_location"]]
    )
    assert (c["top_engagement"] == expected).all()


def test_reproductibilite_par_hash():
    a, b = generate(2_000, 42), generate(2_000, 42)
    assert dataset_hash(a) == dataset_hash(b)
    assert dataset_hash(a) != dataset_hash(generate(2_000, 7))


def test_hash_complet_stable(full):
    assert dataset_hash(full) == dataset_hash(generate())
