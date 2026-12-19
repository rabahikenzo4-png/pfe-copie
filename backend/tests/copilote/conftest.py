"""Fixtures du pipeline : vrai modèle, vrai catalogue, vraie matrice ; Neo4j, PostgreSQL et audit
remplacés par des doublures déterministes."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from sga.audit.store import InMemoryAuditStore
from sga.graph.semantique import GrapheIndisponible
from sga.llm.mock import MockLlmClient
from sga.pdp.acces import Moteur, Principal, charger_matrice
from sga.pep.copilote.copilote import Copilote
from sga.policy.catalogue import charger_catalogue
from sga.securite.admission import GardeInference, HistoriqueMemoire
from sga.securite.groupes import make_group
from sga.semantique.modele import charger_modele

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "llm"
DIR = Principal("u-dir-01", "DIR", "DIR_RETAIL")
QUESTION = "Combien de clients par segment ?"
COLONNES = ("segment", "nb_clients", "n")  # colonnes lues pour QUESTION (axes, indicateurs, n)
LIGNES = [("Premium", 120, 120), ("Standard", 300, 300)]
GROUPE = list(range(20))
VOISIN = [*range(20), 20]  # un client de plus : |A Δ B| = 1 < k


@pytest.fixture(scope="session")
def catalogue():
    return charger_catalogue()


@pytest.fixture(scope="session")
def modele(catalogue):
    return charger_modele(catalogue=catalogue)


@pytest.fixture(scope="session")
def moteur(catalogue):
    return Moteur(charger_matrice(catalogue=catalogue), catalogue)


class GrapheFactice:
    """Neo4j : tout le modèle est candidat, le chemin vient de l'oracle pur."""

    def __init__(self, modele):
        self.modele, self.panne, self.sans_chemin = modele, False, False

    def _verifier(self):
        if self.panne:
            raise GrapheIndisponible("Neo4j arrêté")

    def candidats(self, famille):
        self._verifier()
        m = self.modele
        return {
            "Indicateur": set(m.indicateurs), "Dimension": set(m.dimensions),
            "Filtre": set(m.filtres),
        }  # fmt: skip

    def synonymes(self):
        self._verifier()
        return []

    def chemin(self, racine, cible):
        self._verifier()
        if self.sans_chemin:
            raise ValueError("aucun chemin")
        return self.modele.chemin(cible)


class SourceFactice:
    """Groupes libérés : un scénario par appel (liste de groupes, ou exception)."""

    def __init__(self, *scenarios):
        self.scenarios, self.appels = list(scenarios), []

    def groups(self, groups_sql, params=None):
        self.appels.append((groups_sql, params))
        scenario = self.scenarios.pop(0) if len(self.scenarios) > 1 else self.scenarios[0]
        if isinstance(scenario, Exception):
            raise scenario
        return [make_group(r) for r in scenario]


class LecteurFactice:
    def __init__(self, lignes=LIGNES, masques=3, colonnes=COLONNES, erreur=None):
        self.lignes, self.masques, self.colonnes, self.erreur = lignes, masques, colonnes, erreur
        self.appels = []

    def lire(self, requetes):
        self.appels.append(list(requetes))
        if self.erreur:
            raise self.erreur
        return [(self.colonnes, list(self.lignes)), (("count",), [(self.masques,)])]


@pytest.fixture
def monde(modele, moteur):
    """Tout ce qu'il faut pour bâtir un `Copilote` ; chaque test ajuste les doublures."""
    return type("Monde", (), {
        "graphe": GrapheFactice(modele), "audit": InMemoryAuditStore(),
        "source": SourceFactice([GROUPE]), "lecteur": LecteurFactice(),
        "llm": MockLlmClient(FIXTURES), "moteur": moteur, "modele": modele,
    })()  # fmt: skip


@pytest.fixture
def fabriquer(monde):
    def construire() -> Copilote:
        return Copilote(
            modele=monde.modele, moteur=monde.moteur, graphe=monde.graphe, llm=monde.llm,
            audit=monde.audit, lecteur=monde.lecteur, horloge=lambda: NOW,
            garde=GardeInference(monde.source, HistoriqueMemoire(), k=monde.moteur.matrice.k),
        )  # fmt: skip

    return construire
