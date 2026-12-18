import json
import re
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from sga.audit.__main__ import main
from sga.audit.chain import GENESIS, compute_hash, verify_chain
from sga.audit.store import PgAuditStore
from sga.iam.models import Role
from sga.pdp import decide_fast
from sga.pep.gateway import GovernanceGateway

from ..pdp.helpers import req

pytestmark = pytest.mark.integration


@pytest.fixture
def db(make_db):
    return make_db()


def fill(dsn, n=5):
    store = PgAuditStore(dsn)
    return [
        store.append(f"u-{i}", "Analyste_Marketing", "pdp_decision", {"i": i}) for i in range(n)
    ]


def sql(dsn, statement, params=None):
    with psycopg.connect(dsn, autocommit=True) as conn:
        return conn.execute(statement, params).fetchall() if statement.lstrip().upper().startswith(
            "SELECT"
        ) else conn.execute(statement, params)


def tamper(dsn, statement):
    """Altération par un administrateur de la base : désactive les triggers puis modifie."""
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("ALTER TABLE audit_log DISABLE TRIGGER USER")
        conn.execute(statement)
        conn.execute("ALTER TABLE audit_log ENABLE TRIGGER USER")


def verify(dsn, expect_head=None):
    return verify_chain(PgAuditStore(dsn).entries(), expect_head)


def test_append_et_verification(db):
    results = fill(db)
    entries = list(PgAuditStore(db).entries())
    assert [e.seq for e in entries] == [1, 2, 3, 4, 5]
    assert entries[0].prev_hash == GENESIS
    r = verify(db)
    assert r.ok and r.entries == 5 and r.head == results[-1].hash
    assert all(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z", e.ts) for e in entries)


def test_formule_sql_identique_a_python(db):
    ts = "2026-11-28T12:00:00.123456Z"
    fields = (GENESIS, 7, ts, "u-é", "Data_Scientist", "evt—", '{"é":"—"}')
    (row,) = sql(db, "SELECT audit_hash(%s, %s, %s, %s, %s, %s, %s)", fields)
    assert row[0] == compute_hash(*fields)


def test_alteration_du_contenu_detectee(db):
    fill(db)
    tamper(db, "UPDATE audit_log SET payload = '{\"i\":99}' WHERE seq = 3")
    r = verify(db)
    assert (r.ok, r.error, r.broken_seq) == (False, "hash_mismatch", 3)


def test_suppression_d_une_entree_detectee(db):
    fill(db)
    tamper(db, "DELETE FROM audit_log WHERE seq = 3")
    r = verify(db)
    assert not r.ok and r.error.startswith("seq_gap") and r.broken_seq == 4


def test_troncature_detectee_avec_la_tete_connue(db):
    head = fill(db)[-1].hash
    tamper(db, "DELETE FROM audit_log WHERE seq > 3")
    assert verify(db).ok
    assert verify(db, expect_head=head).error == "head_mismatch"


def test_triggers_interdisent_modification_et_suppression(db):
    fill(db, 2)
    for statement in (
        "UPDATE audit_log SET payload = 'x' WHERE seq = 1",
        "DELETE FROM audit_log WHERE seq = 1",
        "TRUNCATE audit_log",
    ):
        with pytest.raises(psycopg.errors.RaiseException, match="ajout seul"):
            sql(db, statement)
    assert verify(db).ok


def test_insertion_directe_doit_prolonger_la_chaine(db):
    fill(db, 2)
    insert = (
        "INSERT INTO audit_log VALUES (%s, 't', 'pirate', 'Data_Engineer', 'e', '{}', %s, %s)"
    )
    with pytest.raises(psycopg.errors.RaiseException, match="prolongée"):
        sql(db, insert, (7, "a" * 64, "b" * 64))  # seq non contigu
    last = list(PgAuditStore(db).entries())[-1]
    with pytest.raises(psycopg.errors.RaiseException, match="prolongée"):
        sql(db, insert, (3, "a" * 64, "b" * 64))  # mauvais prev_hash (bifurcation)
    sql(db, insert, (3, last.hash, "c" * 64))  # continuité respectée mais hash forgé
    r = verify(db)
    assert (r.ok, r.error, r.broken_seq) == (False, "hash_mismatch", 3)


def as_role(dsn, role, statement):
    with psycopg.connect(dsn, autocommit=True) as conn, conn.transaction():
        conn.execute(f"SET LOCAL ROLE {role}")
        cur = conn.execute(statement)
        return cur.fetchall() if cur.description else []


DENIED = psycopg.errors.InsufficientPrivilege


def test_droits_du_redacteur_audit_uniquement_via_la_fonction(db):
    rows = as_role(db, "sga_audit_writer", "SELECT * FROM audit_append('s', 'r', 'e', '{}')")
    assert rows[0][0] == 1
    for statement in (
        "SELECT * FROM audit_log",
        "INSERT INTO audit_log VALUES (2, 't', 's', 'r', 'e', '{}', 'a', 'b')",
        "DELETE FROM audit_log",
        "SELECT audit_hash('a', 1, 't', 's', 'r', 'e', 'p')",
    ):
        with pytest.raises(DENIED):
            as_role(db, "sga_audit_writer", statement)
    assert verify(db).ok


def test_droits_de_l_auditeur_lecture_seule(db):
    fill(db, 2)
    assert len(as_role(db, "sga_auditor", "SELECT * FROM audit_log")) == 2
    for statement in (
        "INSERT INTO audit_log VALUES (3, 't', 's', 'r', 'e', '{}', 'a', 'b')",
        "SELECT * FROM audit_append('s', 'r', 'e', '{}')",
        "DELETE FROM audit_log",
        "UPDATE audit_log SET payload = 'x'",
    ):
        with pytest.raises(DENIED):
            as_role(db, "sga_auditor", statement)


@pytest.mark.parametrize("role", ["sga_data_engineer", "sga_app_reader", "sga_loader"])
def test_aucun_droit_sur_le_journal_pour_les_autres_roles(db, role):
    fill(db, 1)
    for statement in (
        "SELECT * FROM audit_log",
        "INSERT INTO audit_log VALUES (2, 't', 's', 'r', 'e', '{}', 'a', 'b')",
        "UPDATE audit_log SET payload = 'x'",
        "DELETE FROM audit_log",
        "TRUNCATE audit_log",
        "SELECT * FROM audit_append('s', 'r', 'e', '{}')",
    ):
        with pytest.raises(DENIED):
            as_role(db, role, statement)
    assert verify(db).ok


def test_ecritures_concurrentes_sans_bifurcation(db):
    store = PgAuditStore(db)

    def worker(w):
        return [store.append(f"w{w}", "Data_Scientist", "pdp_decision", {"n": n}).seq
                for n in range(5)]  # fmt: skip

    with ThreadPoolExecutor(8) as pool:
        seqs = sorted(s for batch in pool.map(worker, range(8)) for s in batch)
    assert seqs == list(range(1, 41))
    r = verify(db)
    assert r.ok and r.entries == 40


def test_passerelle_une_decision_une_entree_chainee_en_base(db):
    gw = GovernanceGateway(PgAuditStore(db), decider=decide_fast)
    am, ds = Role.ANALYSTE_MARKETING, Role.DATA_SCIENTIST
    results = [
        gw.evaluate(req(am, ["libelle_segment"])),
        gw.evaluate(req(ds, ["radical", "age"], aggregated=False)),
        gw.evaluate(req(am, ["debit_janv"], aggregated=False)),
        gw.evaluate(req(Role.DATA_ENGINEER, ["age"])),
    ]
    entries = list(PgAuditStore(db).entries())
    assert len(entries) == 4 and [e.seq for e in entries] == [g.audit_seq for g in results]
    assert [json.loads(e.payload)["decision"]["verdict"] for e in entries] == [
        "GRANTED", "GRANTED_WITH_MASKING", "DENIED", "DENIED",
    ]  # fmt: skip
    assert verify(db).ok


def test_commande_audit_verify(db, capsys):
    fill(db, 3)
    assert main(["verify", "--dsn", db]) == 0
    assert "OK : 3 entrées" in capsys.readouterr().out
    head = verify(db).head
    assert main(["verify", "--dsn", db, "--expect-head", head]) == 0
    tamper(db, "UPDATE audit_log SET actor_sub = 'autre' WHERE seq = 2")
    assert main(["verify", "--dsn", db]) == 1
    assert "ALTÉRATION détectée à seq=2 : hash_mismatch" in capsys.readouterr().out
