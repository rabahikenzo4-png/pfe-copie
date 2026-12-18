"""Pipeline du Copilot (P6.6) sur PostgreSQL et Neo4j réels : chiffres contre la vue `client_360`,
paramètres liés, historique anti-inférence, 503 si Neo4j est arrêté, route `/ask`."""

import os
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from sga.audit.store import InMemoryAuditStore
from sga.auth.limite import LimiteDebit
from sga.graph.client import GraphSettings, get_driver
from sga.graph.semantique import GrapheSemantique, amorcer
from sga.llm.mock import MockLlmClient
from sga.main import creer_app
from sga.pdp.acces import Moteur, Principal, charger_matrice
from sga.pep.copilote.copilote import Copilote
from sga.pep.copilote.lecteur_pg import LecteurPg
from sga.pep.copilote.wiring import get_copilote
from sga.pep.entry import current_principal
from sga.policy.catalogue import charger_catalogue
from sga.securite.admission import GardeInference
from sga.securite.file_attente import FileAttente
from sga.securite.garde_ask import GardeAsk, get_garde_ask
from sga.securite.historique_pg import HistoriquePg, SourceGroupesPg
from sga.semantique.modele import charger_modele
from tests.copilote.conftest import FIXTURES, QUESTION

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
DIR = Principal("u-dir-01", "DIR", "DIR_RETAIL")


@pytest.fixture(scope="module")
def modele():
    return charger_modele()


@pytest.fixture(scope="module")
def graphe(modele):
    uri = os.environ.get("SGA_TEST_NEO4J_URI")
    if not uri:
        pytest.skip("SGA_TEST_NEO4J_URI non défini")
    driver = get_driver(GraphSettings(uri=uri))
    try:
        driver.verify_connectivity()
    except Exception as exc:
        driver.close()
        pytest.skip(f"Neo4j injoignable : {exc}")
    amorcer(driver, modele, charger_matrice())
    yield GrapheSemantique(driver)
    driver.close()


@pytest.fixture(scope="module")
def audit():
    """Un seul journal pour tout le module : `audit_seq` ne repart pas de 1 (en production il est
    unique, et l'historique anti-inférence en dépend)."""
    return InMemoryAuditStore()


@pytest.fixture
def monde(pg_data_dsn, modele, graphe, audit):
    from sga.connexions import fermer_tout

    cat = charger_catalogue()
    historique = HistoriquePg(pg_data_dsn, role="sga_inference")
    copilote = Copilote(
        modele=modele, moteur=Moteur(charger_matrice(catalogue=cat), cat), graphe=graphe,
        llm=MockLlmClient(FIXTURES), audit=audit, horloge=lambda: NOW,
        garde=GardeInference(SourceGroupesPg(pg_data_dsn, role="sga_inference"), historique, k=15),
        lecteur=LecteurPg(pg_data_dsn, role="sga_app_reader"),
    )  # fmt: skip
    yield type("Monde", (), {"copilote": copilote, "audit": audit, "historique": historique})()
    fermer_tout()


def test_chiffres_identiques_a_la_vue_et_groupes_enregistres(pg, monde):
    r = monde.copilote.ask(DIR, QUESTION)
    assert r["statut"] == "ok" and r["colonnes"] == ["segment", "nb_clients"]
    pg.rollback()
    attendu = dict(
        pg.execute(
            "SELECT segment, count(*) FROM copilot.client_360 "
            "GROUP BY segment HAVING count(*) >= 15"
        ).fetchall()
    )
    assert attendu and {s: n for s, n in r["lignes"]} == attendu
    masques = pg.execute(
        "SELECT count(*) FROM (SELECT 1 FROM copilot.client_360 GROUP BY segment "
        "HAVING count(*) < 15) t"
    ).fetchone()[0]
    assert r["groupes_masques"] == masques
    with monde.historique.transaction(DIR.sub) as tx:  # l'admission a enregistré les groupes
        publies = tx.lus(datetime(2026, 1, 1, tzinfo=UTC))
    assert sorted(g.size for g in publies) == sorted(attendu.values())


def test_meme_question_deux_fois_ne_est_pas_une_attaque(monde):
    assert monde.copilote.ask(DIR, QUESTION)["statut"] == "ok"
    assert monde.copilote.ask(DIR, QUESTION)["statut"] == "ok"  # écart nul : admis


def test_neo4j_arrete_donne_503(monde, modele):
    from sga.auth.erreurs import ErreurApi

    arrete = GrapheSemantique(get_driver(GraphSettings(uri="bolt://127.0.0.1:1")))
    monde.copilote.graphe = arrete
    with pytest.raises(ErreurApi) as e:
        monde.copilote.ask(DIR, QUESTION)
    assert (e.value.statut, e.value.erreur) == (503, "semantique_indisponible")


def test_route_ask_rend_la_reponse_du_pipeline(monde):
    app = creer_app()
    app.dependency_overrides[current_principal] = lambda: DIR
    app.dependency_overrides[get_copilote] = lambda: monde.copilote
    app.dependency_overrides[get_garde_ask] = lambda: GardeAsk(
        LimiteDebit(10, 60.0), FileAttente(2, 2, 5.0)
    )
    client = TestClient(app)
    r = client.post("/ask", json={"question": QUESTION})
    assert r.status_code == 200 and r.json()["statut"] == "ok"
    assert r.json()["mode_llm"] == "mock" and "sql" not in r.text.lower().replace("synthese", "")
    assert client.post("/ask", json={"question": ""}).status_code == 422
    assert client.post("/ask", json={"question": "x" * 501}).status_code == 422
    assert client.post("/ask", json={}).status_code == 422
