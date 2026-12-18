"""Tests d'intégration PostgreSQL : nécessitent SGA_TEST_DSN (DSN superuser), sinon ignorés."""

import os
import uuid
from pathlib import Path

import pytest

INIT = Path(__file__).resolve().parents[3] / "infra" / "postgres" / "init"
SQL_FILES = [
    "01_schema.sql", "02_view.sql", "03_roles.sql", "04_ref_colonnes.sql", "06_audit.sql",
    "07_rag_inference.sql", "09_schema_normalise.sql", "10_ref_donnees.sql", "11_client_360.sql",
    "12_iam.sql", "13_securite.sql", "14_lecture_semantique.sql",
]  # fmt: skip
N = 300


@pytest.fixture(scope="session")
def pg_admin_dsn():
    dsn = os.environ.get("SGA_TEST_DSN")
    if not dsn:
        pytest.skip("SGA_TEST_DSN non défini (tests d'intégration PostgreSQL ignorés)")
    psycopg = pytest.importorskip("psycopg")
    try:
        psycopg.connect(dsn, connect_timeout=5).close()
    except psycopg.OperationalError as exc:
        pytest.skip(f"PostgreSQL injoignable : {exc}")
    return dsn


def _create_db(admin_dsn: str, load_data: bool):
    import psycopg
    from psycopg.conninfo import make_conninfo

    name = f"sga_test_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    test_dsn = make_conninfo(admin_dsn, dbname=name)
    with psycopg.connect(test_dsn, autocommit=True) as conn:
        for f in SQL_FILES:
            conn.execute((INIT / f).read_text(encoding="utf-8"))
    if load_data:
        from sga.synthetic.generate import generate, load
        from sga.synthetic.normalise import load_normalise, normaliser

        ds = generate(N, 42)
        assert load(ds, test_dsn)
        assert load_normalise(normaliser(ds), test_dsn)
    return name, test_dsn


def _drop_db(admin_dsn: str, name: str) -> None:
    import psycopg

    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture(scope="session")
def pg_data_dsn(pg_admin_dsn):
    """DSN d'une base jetable partagée, avec 300 clients synthétiques."""
    name, dsn = _create_db(pg_admin_dsn, load_data=True)
    try:
        yield dsn
    finally:
        _drop_db(pg_admin_dsn, name)


@pytest.fixture(scope="session")
def pg(pg_data_dsn):
    import psycopg

    conn = psycopg.connect(pg_data_dsn)
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def make_db(pg_admin_dsn):
    """Fabrique de bases jetables (schéma seul), supprimées en fin de test."""
    created = []

    def make(load_data: bool = False) -> str:
        name, dsn = _create_db(pg_admin_dsn, load_data)
        created.append(name)
        return dsn

    yield make
    from sga.connexions import fermer_tout

    fermer_tout()  # les pools de ces bases doivent être fermés avant leur suppression
    for name in created:
        _drop_db(pg_admin_dsn, name)
