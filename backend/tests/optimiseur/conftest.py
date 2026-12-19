import pytest

from sga.optimiseur.corpus import charger_corpus
from sga.optimiseur.couverture import Couverture, analyser
from sga.optimiseur.espace import Espace
from sga.optimiseur.objectifs import Evaluateur
from sga.pdp.acces.matrice import charger_matrice
from sga.semantique.modele import charger_modele


@pytest.fixture(scope="session")
def modele():
    return charger_modele()


@pytest.fixture(scope="session")
def matrice():
    return charger_matrice()


@pytest.fixture(scope="session")
def questions():
    return charger_corpus()


@pytest.fixture(scope="session")
def espace(modele, matrice):
    return Espace(modele.catalogue, matrice)


@pytest.fixture(scope="session")
def couverture(modele, matrice, questions):
    return Couverture([analyser(q, modele, matrice) for q in questions], modele, matrice)


@pytest.fixture(scope="session")
def evaluateur(espace, couverture):
    return Evaluateur(espace, couverture)
