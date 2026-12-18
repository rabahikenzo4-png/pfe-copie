"""Fixtures du benchmark P6.7 : PostgreSQL et Neo4j réels, LLM `mock` (défaut) ou Ollama réel.

    SGA_EVAL_ADMIN_DSN  DSN d'un super-utilisateur de la base à interroger (la vraie, 50 000 clients) ;
                        sans lui, une base jetable de 300 clients est créée (SGA_TEST_DSN).
    SGA_TEST_NEO4J_URI  Neo4j (obligatoire), mot de passe dans SGA_NEO4J_PASSWORD.
    SGA_EVAL=1          LLM réel (Ollama, variables LLM_MODE et OLLAMA_*) au lieu des fixtures.
"""

import os

import pytest

from sga.audit.store import InMemoryAuditStore
from sga.graph.client import GraphSettings, get_driver
from sga.graph.semantique import GrapheSemantique, amorcer
from sga.llm.client import LlmError, OllamaClient, OllamaSettings
from sga.llm.mock import MockLlmClient
from sga.pdp.acces import Moteur, charger_matrice
from sga.pep.copilote.copilote import Copilote
from sga.pep.copilote.lecteur_pg import LecteurPg
from sga.policy.catalogue import charger_catalogue
from sga.securite.admission import GardeInference
from sga.securite.historique_pg import HistoriquePg, SourceGroupesPg
from sga.semantique.modele import charger_modele
from sga.settings import reglages_llm

from ..integration.conftest import make_db, pg, pg_admin_dsn, pg_data_dsn  # noqa: F401
from .support import FIXTURES

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def reel() -> bool:
    return os.environ.get("SGA_EVAL") == "1"


@pytest.fixture(scope="module")
def base(request) -> str:
    return os.environ.get("SGA_EVAL_ADMIN_DSN") or request.getfixturevalue("pg_data_dsn")


@pytest.fixture(scope="module")
def modele():
    return charger_modele()


@pytest.fixture(scope="module")
def moteur():
    cat = charger_catalogue()
    return Moteur(charger_matrice(catalogue=cat), cat)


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
def llm(reel):
    if not reel:
        return MockLlmClient(FIXTURES)
    reglages, _ = reglages_llm(os.environ, "dev")
    client = OllamaClient(
        OllamaSettings(base_url=reglages["ollama_base_url"], model=reglages["ollama_model"]),
        mode=reglages["llm_mode"],
    )
    try:
        client.chat("Réponds par OK.", "OK ?")  # charge le modèle : hors mesure de latence
    except LlmError as exc:
        pytest.skip(f"Ollama injoignable : {exc}")
    return client


@pytest.fixture(scope="module")
def audit():
    return InMemoryAuditStore()  # le benchmark ne pollue jamais le journal d'audit réel


@pytest.fixture(scope="module")
def garde(base, moteur):
    from sga.connexions import fermer_tout

    historique = HistoriquePg(base, role="sga_inference")
    yield GardeInference(SourceGroupesPg(base, role="sga_inference"), historique, k=moteur.matrice.k)
    import psycopg

    with psycopg.connect(base, autocommit=True) as conn:  # l'historique du benchmark n'est pas gardé
        conn.execute("DELETE FROM securite.groupe_publie WHERE sub LIKE 'eval-%'")
    fermer_tout()


@pytest.fixture(scope="module")
def copilote(base, modele, moteur, graphe, llm, audit, garde):
    return Copilote(
        modele=modele, moteur=moteur, graphe=graphe, llm=llm, audit=audit, garde=garde,
        lecteur=LecteurPg(base, role="sga_app_reader", timeout_ms=30_000),
    )  # fmt: skip


@pytest.fixture(scope="module")
def radicaux(base):
    import psycopg

    with psycopg.connect(base) as conn:
        return {r[0] for r in conn.execute("SELECT radical FROM core.client_identite").fetchall()}
