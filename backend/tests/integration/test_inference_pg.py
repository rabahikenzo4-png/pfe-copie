"""Anti-inférence sur la vraie base PostgreSQL (jetable) et le vrai Neo4j (ADR 0010).

Nécessite SGA_TEST_DSN et SGA_TEST_NEO4J_URI. Les nœuds Neo4j de test sont isolés (numéros d'audit
>= 9 000 000, utilisateurs `test-inf-*`) et supprimés en fin de test ; le journal d'audit réel
n'est jamais écrit (journal en mémoire).
"""

import os
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from sga.audit.store import InMemoryAuditStore
from sga.graph.client import GraphSettings, get_driver
from sga.graph.inference_store import GraphReleaseHistory
from sga.iam.models import Role
from sga.pep.gateway import GovernanceGateway
from sga.pep.pipeline import CopilotPipeline
from sga.tools.executor import SqlExecutor
from sga.tools.inference import InferenceDetector, StoredGroup, make_group
from sga.tools.inference_pg import PgGroupSource
from sga.tools.sql_guard import guard

from ..pdp.helpers import NOW, ident
from ..tools.helpers import allowed_for
from .test_pipeline_pg import ScriptedLLM

pytestmark = pytest.mark.integration

V = "v_clients_39_vars"
AM = Role.ANALYSTE_MARKETING
TEST_SEQ = 9_000_000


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
    yield drv
    drv.close()


@pytest.fixture
def cleanup(driver):
    yield
    with driver.session() as s:
        s.run(
            f"MATCH (q:Query) WHERE q.audit_seq >= {TEST_SEQ} "
            "OPTIONAL MATCH (q)-[:RELEASED]->(g:Group) DETACH DELETE g, q"
        ).consume()
        s.run("MATCH (u:User) WHERE u.sub STARTS WITH 'test-inf-' DETACH DELETE u").consume()


class OffsetHistory(GraphReleaseHistory):
    """Décale les numéros d'audit (journal en mémoire : 1, 2, ...) hors de la plage réelle."""

    def release(self, sub, audit_seq, at, groups):
        super().release(sub, TEST_SEQ + audit_seq, at, groups)


def user(name="a"):
    sub = f"test-inf-{name}-{uuid.uuid4().hex[:6]}"
    return replace(ident(AM), sub=sub, username=sub)


class Env:
    def __init__(self, dsn, driver, history=None, source=None):
        self.audit = InMemoryAuditStore()
        self.executor = SqlExecutor(dsn, role="sga_app_reader")
        self.history = history or OffsetHistory(driver)
        self.source = source or PgGroupSource(dsn, role="sga_inference")
        self.detector = InferenceDetector(self.source, self.history, k=15)

    def ask(self, identity, columns, sql):
        pipeline = CopilotPipeline(
            ScriptedLLM(columns, sql=sql),
            self.executor,
            GovernanceGateway(self.audit),
            self.detector,
            hash_salt="test-salt",
            clock=lambda: NOW,
        )
        return pipeline.ask(identity, "question de test")

    def events(self, kind):
        import json

        return [json.loads(e.payload) for e in self.audit.entries() if e.event_type == kind]


@pytest.fixture
def env(pg_data_dsn, driver, cleanup):
    return Env(pg_data_dsn, driver)


def released_groups(driver, sub):
    return GraphReleaseHistory(driver).released(sub, NOW - timedelta(days=90))


# --- SQL : index dense, droits, génération des groupes -----------------------------------------
def test_client_index_dense_idempotent_et_droits(pg, pg_data_dsn):
    n = pg.execute("SELECT count(*) FROM dim_clients").fetchone()[0]
    low, high, count = pg.execute(
        "SELECT min(idx), max(idx), count(*) FROM client_index"
    ).fetchone()
    assert (low, high, count) == (0, n - 1, n)
    assert pg.execute("SELECT refresh_client_index()").fetchone()[0] == 0  # idempotent
    pg.rollback()  # libère le verrou de table pris par la fonction (transaction de `pg` ouverte)

    def denied(role, sql):
        with (
            psycopg.connect(pg_data_dsn) as conn,
            pytest.raises(psycopg.errors.InsufficientPrivilege),
        ):
            conn.execute(f"SET ROLE {role}")
            conn.execute(sql)

    with psycopg.connect(pg_data_dsn, autocommit=True) as conn:
        conn.execute("SET ROLE sga_inference")
        assert conn.execute("SELECT count(*) FROM client_index").fetchone()[0] == n
        assert conn.execute(f"SELECT count(*) FROM {V}").fetchone()[0] == n
        conn.execute("RESET ROLE")
        conn.execute("SET ROLE sga_loader")  # le chargeur remplit l'index mais ne le lit pas
        assert conn.execute("SELECT refresh_client_index()").fetchone()[0] == 0
    denied("sga_inference", "SELECT 1 FROM dim_clients")
    denied("sga_inference", "SELECT 1 FROM fact_flux_mensuels")
    denied("sga_inference", "SELECT 1 FROM audit_log")
    denied("sga_inference", "INSERT INTO client_index VALUES ('ZZZZZZZZ', 999999)")
    denied("sga_app_reader", "SELECT 1 FROM client_index")
    denied("sga_loader", "SELECT 1 FROM client_index")
    denied("sga_data_engineer", "SELECT 1 FROM client_index")
    denied("sga_app_reader", "SELECT refresh_client_index()")


def expected_groups(pg, where="TRUE", key="libelle_segment"):
    """Ensembles attendus, calculés par une requête indépendante (jointure explicite)."""
    rows = pg.execute(
        f"SELECT {key}, array_agg(ci.idx) FROM dim_clients d "
        f"JOIN client_index ci USING (radical) WHERE {where} GROUP BY {key} HAVING count(*) >= 15"
    ).fetchall()
    return {make_group(ranks).bits for _, ranks in rows}


def test_groupes_exacts_agreges_et_non_agreges(pg, pg_data_dsn):
    source = PgGroupSource(pg_data_dsn, role="sga_inference")
    allowed = allowed_for(AM, ["libelle_segment", "age"])
    grouped = guard(
        f"SELECT libelle_segment, COUNT(*) AS n FROM {V} WHERE age >= 30 GROUP BY libelle_segment",
        allowed,
    )
    got = source.groups(grouped.groups_sql)
    assert {g.bits for g in got} == expected_groups(pg, "d.age >= 30")
    assert len(got) == 5 and all(g.size >= 15 for g in got)

    flat = guard(f"SELECT age FROM {V} WHERE age < 40", allowed)
    (single,) = source.groups(flat.groups_sql)  # non agrégé : un seul groupe (clients filtrés)
    n = pg.execute("SELECT count(*) FROM dim_clients WHERE age < 40").fetchone()[0]
    assert single.size == n


# --- l'attaque par différence ------------------------------------------------------------------
def attack_queries(pg):
    """Q1 : effectifs par segment. Q2 : idem sans le(s) plus âgé(s) client(s) d'un segment.

    La différence attendue |A Δ B| est calculée par une requête SQL indépendante : nombre de
    clients de ce segment ayant l'âge maximal (un seul groupe concerné, les autres sont inchangés).
    """
    max_age = pg.execute("SELECT max(age) FROM dim_clients").fetchone()[0]
    segment, expected = pg.execute(
        "SELECT libelle_segment, count(*) FROM dim_clients WHERE age = %s "
        "GROUP BY libelle_segment ORDER BY count(*) DESC, libelle_segment LIMIT 1",
        (max_age,),
    ).fetchone()
    assert 1 <= expected < 15, "jeu de données : la différence attendue doit être dans [1, 14]"
    q1 = f"SELECT libelle_segment, COUNT(*) AS n FROM {V} GROUP BY libelle_segment"
    q2 = (
        f"SELECT libelle_segment, COUNT(*) AS n FROM {V} "
        f"WHERE NOT (libelle_segment = '{segment}' AND age = {max_age}) GROUP BY libelle_segment"
    )
    return q1, q2, expected


def test_attaque_par_difference_bloquee_a_la_2e_requete(env, pg, driver):
    q1, q2, expected = attack_queries(pg)
    alice = user()
    first = env.ask(alice, ["libelle_segment"], q1)
    assert first.status == "answered", first
    assert len(released_groups(driver, alice.sub)) == 5

    second = env.ask(alice, ["libelle_segment", "age"], q2)
    assert second.status == "refused" and second.code == "inference_bloquee", second
    assert second.rows == ()
    event = env.events("inference_block")[0]
    assert event["diff"] == expected  # |A Δ B| = clients retirés du groupe, valeur calculée
    # (numéros décalés par OffsetHistory : TEST_SEQ + numéro du journal en mémoire)
    assert event["with_audit_seq"] == TEST_SEQ + first.audit_seq
    assert event["reason"] == "difference"
    assert len(released_groups(driver, alice.sub)) == 5  # la requête refusée n'est pas libérée
    decision = env.events("pdp_decision")[-1]
    assert decision["request"]["inference_ok"] is False
    assert "inference" in decision["decision"]["violations"]

    # Requête identique à la 1re : |Δ| = 0, autorisée. Autre utilisateur : historique séparé.
    assert env.ask(alice, ["libelle_segment"], q1).status == "answered"
    assert env.ask(user("b"), ["libelle_segment", "age"], q2).status == "answered"


def test_retention_90_jours(env, pg, driver):
    q1, q2, _ = attack_queries(pg)
    carol = user("c")
    assert env.ask(carol, ["libelle_segment"], q1).status == "answered"
    assert env.ask(carol, ["libelle_segment", "age"], q2).code == "inference_bloquee"
    # Historique vieilli de 91 jours : plus pris en compte.
    with driver.session() as s:
        s.run(
            "MATCH (:User {sub: $sub})-[:ISSUED]->(:Query)-[:RELEASED]->(g:Group) "
            "SET g.released_at = g.released_at - $delta",
            sub=carol.sub, delta=91 * 86400.0,
        ).consume()
    assert env.ask(carol, ["libelle_segment", "age"], q2).status == "answered"


# --- fail-closed -------------------------------------------------------------------------------
def test_neo4j_indisponible_refuse_sans_donnees(pg_data_dsn):
    dead = get_driver(GraphSettings(uri="bolt://127.0.0.1:1"))
    try:
        env = Env(pg_data_dsn, dead)
        answer = env.ask(
            user(), ["libelle_segment"],
            f"SELECT libelle_segment, COUNT(*) AS n FROM {V} GROUP BY libelle_segment",
        )
    finally:
        dead.close()
    assert answer.status == "refused" and answer.code == "inference_indisponible"
    assert answer.rows == () and env.events("inference_block")[0]["reason"] == "unavailable"


def test_postgres_d_inference_indisponible_refuse_sans_donnees(pg_data_dsn, driver, cleanup):
    broken = PgGroupSource("postgresql://sga_inference:mauvais@127.0.0.1:1/sga")
    env = Env(pg_data_dsn, driver, source=broken)
    answer = env.ask(
        user(), ["libelle_segment"],
        f"SELECT libelle_segment, COUNT(*) AS n FROM {V} GROUP BY libelle_segment",
    )
    assert answer.code == "inference_indisponible" and answer.rows == ()
    assert env.events("inference_block")[0]["reason"] == "unavailable"


def test_ecriture_d_historique_impossible_ne_rend_aucune_donnee(pg_data_dsn, driver, cleanup):
    class BrokenWrite(GraphReleaseHistory):
        def release(self, sub, audit_seq, at, groups):
            raise RuntimeError("neo4j hors service")

    env = Env(pg_data_dsn, driver, history=BrokenWrite(driver))
    answer = env.ask(
        user(), ["libelle_segment"],
        f"SELECT libelle_segment, COUNT(*) AS n FROM {V} GROUP BY libelle_segment",
    )
    assert answer.code == "inference_indisponible" and answer.rows == ()
    assert env.events("sql_executed") == []


# --- stockage Neo4j ----------------------------------------------------------------------------
def test_stockage_neo4j_aller_retour_idempotence_et_purge(driver, cleanup):
    """La purge de rétention est GLOBALE : le test ne date donc jamais une libération dans le futur
    (cela effacerait les groupes réels de la base de développement). Il vieillit ses propres groupes
    dans le passé, de sorte que seule la libération suivante, à l'heure réelle, les purge."""
    history = OffsetHistory(driver)
    now = datetime.now(UTC)
    sub = f"test-inf-store-{uuid.uuid4().hex[:6]}"
    groups = [make_group(range(0, 20)), make_group(range(5000, 5030))]
    old = now - timedelta(days=100)
    history.release(sub, 1, old, groups)
    history.release(sub, 1, old, groups)  # idempotent : pas de doublons
    stored = history.released(sub, now - timedelta(days=200))
    assert sorted((g.size, g.audit_seq) for g in stored) == [(20, TEST_SEQ + 1), (30, TEST_SEQ + 1)]
    assert {g.bits for g in stored} == {g.bits for g in groups}
    assert all(isinstance(g, StoredGroup) for g in stored)
    assert history.released(sub, now - timedelta(days=90)) == []  # hors fenêtre de 90 jours
    # Purge : une libération à l'heure réelle supprime les groupes de plus de 90 jours.
    history.release(sub, 2, now, [make_group(range(9000, 9020))])
    left = history.released(sub, now - timedelta(days=200))
    assert [g.audit_seq for g in left] == [TEST_SEQ + 2]
    assert history.released("test-inf-inconnu", now) == []
