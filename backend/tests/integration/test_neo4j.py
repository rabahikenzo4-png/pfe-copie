"""Intégration Neo4j : nécessite SGA_TEST_NEO4J_URI (ex. bolt://localhost:7687)."""

import json
import os
import uuid
from dataclasses import replace

import pytest

from sga.audit.store import InMemoryAuditStore
from sga.graph import seed
from sga.graph.catalog import load_catalog
from sga.graph.client import GraphSettings, get_driver
from sga.graph.history import GraphHistory
from sga.iam.models import Role
from sga.pdp import DEFAULT_CATALOG, decide_fast
from sga.pep.gateway import build_payload

from ..pdp.helpers import ident, req

pytestmark = pytest.mark.integration

TEST_SEQ = 9_000_000  # numéros d'audit réservés aux tests (nettoyés en fin de test)


@pytest.fixture(scope="module")
def driver():
    uri = os.environ.get("SGA_TEST_NEO4J_URI")
    if not uri:
        pytest.skip("SGA_TEST_NEO4J_URI non défini")
    drv = get_driver(GraphSettings(uri=uri))
    try:
        drv.verify_connectivity()
    except Exception as exc:
        drv.close()
        pytest.skip(f"Neo4j injoignable : {exc}")
    seed.seed(drv)
    yield drv
    drv.close()


@pytest.fixture
def cleanup(driver):
    yield
    with driver.session() as s:
        s.run(f"MATCH (q:Query) WHERE q.audit_seq >= {TEST_SEQ} DETACH DELETE q").consume()
        s.run("MATCH (u:User) WHERE u.sub STARTS WITH 'test-' DETACH DELETE u").consume()


def count(driver, cypher):
    with driver.session() as s:
        return s.run(cypher).single()[0]


def payload_for(role, sub, columns, **kw):
    request = req(role, columns, **kw)
    request = replace(request, identity=replace(ident(role), sub=sub, username=sub))
    return build_payload(request, decide_fast(request))


def test_amorcage_idempotent(driver):
    for _ in range(2):
        seed.seed(driver)
        assert count(driver, "MATCH (c:Column) RETURN count(c)") == 39
        assert count(driver, "MATCH (r:Role) RETURN count(r)") == 5
        assert count(driver, "MATCH (d:Direction) RETURN count(d)") == 3
        assert count(driver, "MATCH (:Role)-[:BELONGS_TO]->(:Direction) RETURN count(*)") == 5


def test_projection_cypher_identique_a_la_politique(driver):
    expected = {(e["role"], e["column"]): e["mode"] for e in seed.access_edges()}
    assert seed.access_projection(driver) == expected
    assert expected and not [k for k in expected if k[0] in ("Data_Engineer", "Auditeur_Interne")]


def test_catalogue_du_graphe_identique_a_celui_du_pdp(driver):
    assert load_catalog(driver) == DEFAULT_CATALOG


def test_historique_enregistre_et_relu(driver, cleanup):
    sub = f"test-{uuid.uuid4().hex[:8]}"
    history = GraphHistory(driver)
    history.record(TEST_SEQ + 1, payload_for(Role.DATA_SCIENTIST, sub, ["radical", "age"]))
    history.record(
        TEST_SEQ + 2, payload_for(Role.DATA_SCIENTIST, sub, ["debit_janv"], cohort=3)
    )
    recent = history.recent(sub)
    assert [r["seq"] for r in recent] == [TEST_SEQ + 2, TEST_SEQ + 1]
    assert [r["verdict"] for r in recent] == ["DENIED", "GRANTED_WITH_MASKING"]
    assert recent[1]["columns"] == ["radical", "age"] and recent[1]["cohort_size"] == 100
    q = f"MATCH (:Query {{audit_seq: {TEST_SEQ + 1}}})-[:REQUESTED]->(c:Column) RETURN count(c)"
    assert count(driver, q) == 2
    assert history.recent(sub, limit=1)[0]["seq"] == TEST_SEQ + 2
    assert history.recent("test-inconnu") == []


def test_changement_de_role_remplace_la_relation(driver, cleanup):
    sub = f"test-{uuid.uuid4().hex[:8]}"
    history = GraphHistory(driver)
    history.record(TEST_SEQ + 3, payload_for(Role.ANALYSTE_MARKETING, sub, ["age"]))
    history.record(TEST_SEQ + 4, payload_for(Role.DATA_SCIENTIST, sub, ["age"]))
    q = f"MATCH (:User {{sub: '{sub}'}})-[:HAS_ROLE]->(r:Role) RETURN collect(r.name)"
    assert count(driver, q) == ["Data_Scientist"]


def test_reconstruction_depuis_le_journal_ignore_les_autres_evenements(driver, cleanup):
    sub = f"test-{uuid.uuid4().hex[:8]}"
    audit = InMemoryAuditStore()
    for cols in (["age"], ["wilaya"]):
        payload = payload_for(Role.DATA_SCIENTIST, sub, cols)
        audit.append(sub, "Data_Scientist", "pdp_decision", payload)
    audit.append("systeme", "systeme", "evenement_technique", {"x": 1})  # non-décision : ignoré
    entries = [replace(e, seq=TEST_SEQ + 10 + e.seq) for e in audit.entries()]  # hors chaîne réelle
    history = GraphHistory(driver)
    assert history.rebuild(entries) == 2
    assert history.rebuild(entries) == 2  # idempotent
    assert count(driver, f"MATCH (:User {{sub: '{sub}'}})-[:ISSUED]->(q) RETURN count(q)") == 2
    assert json.loads(entries[0].payload)["request"]["identity"]["sub"] == sub
