from itertools import product

import pytest

from sga.optimiseur.nsga import ProblemeMatrice, Solution, executer, front_de


@pytest.fixture(scope="module")
def base(espace, matrice):
    return espace.depuis_matrice(matrice)


@pytest.fixture(scope="module")
def libres(espace):
    """Peu de gènes (au plus 5, au plus 800 combinaisons) : le front exact se calcule à la main."""
    choisis, taille = [], 1
    for i, borne in enumerate(espace.bornes):
        if borne >= 1 and taille * (borne + 1) <= 800 and len(choisis) < 5:
            choisis.append(i)
            taille *= borne + 1
    return choisis


def _vecteurs(solutions):
    return {s.objectifs.minimiser() for s in solutions}


def test_front_egal_au_calcul_exhaustif(evaluateur, espace, base, libres):
    tout = []
    for valeurs in product(*(range(espace.bornes[i] + 1) for i in libres)):
        x = list(base)
        for i, v in zip(libres, valeurs, strict=True):
            x[i] = v
        tout.append(Solution(tuple(x), evaluateur.evaluer(x)))
    exact = front_de(tout)
    trouve = executer(evaluateur, base, libres=libres, population=40, generations=40)
    assert _vecteurs(trouve) == _vecteurs(exact)
    assert len(exact) > 1  # un vrai compromis, pas un point unique


def test_reproductible_avec_la_meme_graine(evaluateur, base, libres):
    a = executer(evaluateur, base, libres=libres, population=20, generations=10, seed=42)
    b = executer(evaluateur, base, libres=libres, population=20, generations=10, seed=42)
    assert [s.x for s in a] == [s.x for s in b]


def test_graine_differente_reste_un_front_valide(evaluateur, espace, base, libres):
    front = executer(evaluateur, base, libres=libres, population=20, generations=10, seed=7)
    assert front
    for s in front:
        assert espace.reparer(s.x) == s.x
        assert all(s.x[i] == base[i] for i in range(len(base)) if i not in libres)


def test_front_sans_doublon_et_non_domine(evaluateur, base):
    front = executer(evaluateur, base, population=20, generations=5)
    assert len({s.x for s in front}) == len(front)
    vecteurs = [s.objectifs.minimiser() for s in front]
    for i, p in enumerate(vecteurs):
        for j, q in enumerate(vecteurs):
            assert i == j or not (all(a <= b for a, b in zip(q, p, strict=True)) and q != p)


def test_la_matrice_actuelle_est_dominee_ou_au_front(evaluateur, base):
    """La base est dans la population initiale : le front ne peut pas être pire qu'elle."""
    ref = evaluateur.evaluer(base).minimiser()
    front = executer(evaluateur, base, population=30, generations=15)
    assert any(
        all(a <= b for a, b in zip(s.objectifs.minimiser(), ref, strict=True)) for s in front
    )


def test_rappel_appele_a_chaque_generation(evaluateur, base, libres):
    vues = []
    executer(evaluateur, base, libres=libres, population=10, generations=3, rappel=vues.append)
    assert vues == [1, 2, 3]


@pytest.mark.parametrize("libres", [[], [99], [-1]])
def test_genes_libres_invalides(evaluateur, base, libres):
    with pytest.raises(ValueError, match="gènes libres"):
        ProblemeMatrice(evaluateur, base, libres)


def test_complet_borne_les_valeurs_hors_domaine(evaluateur, espace, base):
    probleme = ProblemeMatrice(evaluateur, base)
    x = probleme.complet([999.4] * len(base))
    assert x == espace.bornes
    assert probleme.complet([-3.2] * len(base)) == (0,) * len(base)
