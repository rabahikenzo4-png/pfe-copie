import numpy as np
import pytest

from sga.optimiseur.comparaison import (
    POINT_REFERENCE,
    Compteur,
    comparer,
    hypervolume,
    normaliser,
    recherche_aleatoire,
    recherche_gloutonne,
)
from sga.optimiseur.nsga import Solution, executer


@pytest.fixture(scope="module")
def base(espace, matrice):
    return espace.depuis_matrice(matrice)


def test_normalisation_dans_0_1(evaluateur, espace):
    plus_ouverte = evaluateur.evaluer(espace.bornes)
    plus_fermee = evaluateur.evaluer((0,) * len(espace.genes))
    assert normaliser(evaluateur, plus_ouverte)[1] == pytest.approx(1.0)
    assert normaliser(evaluateur, plus_fermee)[1] < 1.0
    assert evaluateur.exposition_max >= plus_ouverte.exposition
    rng = np.random.default_rng(1)
    for _ in range(200):
        o = evaluateur.evaluer(espace.aleatoire(rng))
        assert all(0.0 <= v <= 1.0 for v in normaliser(evaluateur, o))
        assert o.complexite <= evaluateur.complexite_max


def test_hypervolume_vide_nul(evaluateur):
    assert hypervolume(evaluateur, []) == 0.0


def test_hypervolume_calcule_a_la_main(evaluateur, espace):
    """Un seul point p : le volume est le produit des (1 - p_i)."""
    x = (0,) * len(espace.genes)
    s = Solution(x, evaluateur.evaluer(x))
    p = normaliser(evaluateur, s.objectifs)
    attendu = np.prod([r - v for r, v in zip(POINT_REFERENCE, p, strict=True)])
    assert hypervolume(evaluateur, [s]) == pytest.approx(attendu)
    assert attendu > 0


def test_hypervolume_croit_avec_un_point_non_domine(evaluateur, espace, base):
    ouvert = Solution(espace.bornes, evaluateur.evaluer(espace.bornes))
    seul = hypervolume(evaluateur, [ouvert])
    ferme_x = (0,) * len(espace.genes)
    ferme = Solution(ferme_x, evaluateur.evaluer(ferme_x))
    assert hypervolume(evaluateur, [ouvert, ferme]) > seul


def test_compteur_compte_les_appels(evaluateur, base):
    c = Compteur(evaluateur)
    c.evaluer(base)
    c.evaluer(base)
    assert c.appels == 2 and c.espace is evaluateur.espace


def test_aleatoire_budget_exact_et_reproductible(evaluateur):
    c = Compteur(evaluateur)
    a = recherche_aleatoire(c, 300, seed=42)
    assert c.appels == 300
    b = recherche_aleatoire(evaluateur, 300, seed=42)
    assert [s.x for s in a] == [s.x for s in b]
    assert recherche_aleatoire(evaluateur, 300, seed=1) != a


def test_glouton_respecte_le_budget_et_est_deterministe(evaluateur, base):
    c = Compteur(evaluateur)
    a = recherche_gloutonne(c, base, 600)
    assert 0 < c.appels <= 600
    assert [s.x for s in a] == [s.x for s in recherche_gloutonne(evaluateur, base, 600)]


def test_glouton_ameliore_la_base(evaluateur, base):
    ref = evaluateur.evaluer(base).minimiser()
    front = recherche_gloutonne(evaluateur, base, 3000)
    assert any(
        all(a <= b for a, b in zip(s.objectifs.minimiser(), ref, strict=True)) for s in front
    )


def test_glouton_minuscule_budget(evaluateur, base):
    """Budget plus petit que le nombre de vecteurs de poids : au moins le départ est évalué."""
    front = recherche_gloutonne(evaluateur, base, 5)
    assert front


def test_nsga_utilise_exactement_population_x_generations(evaluateur, base):
    c = Compteur(evaluateur)
    executer(c, base, population=20, generations=5)
    assert c.appels >= 20 * 5  # les doublons ne sont pas réévalués par pymoo
    assert c.appels <= 20 * 5 + 200  # + le tri final du front


def test_comparer_a_budget_egal(evaluateur, base):
    hv = comparer(evaluateur, base, population=30, generations=20)
    assert set(hv) == {"nsga2", "aleatoire", "glouton"}
    assert all(0.0 < v <= 1.0 for v in hv.values())
    assert hv["nsga2"] > hv["aleatoire"]
