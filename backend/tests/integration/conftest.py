"""Tests d'intégration PostgreSQL : nécessitent SGA_TEST_DSN (DSN superuser), sinon ignorés."""

import os
import uuid
from pathlib import Path

import pytest

INIT = Path(__file__).resolve().parents[3] / "infra" / "postgres" / "init"
SQL_FILES = ["01_schema.sql", "02_view.sql", "03_roles.sql", "04_ref_colonnes.sql"]
N = 300


@pytest.fixture(scope="session")
def pg():
    dsn = os.environ.get("SGA_TEST_DSN")
    if not dsn:
        pytest.skip("SGA_TEST_DSN non défini (tests d'intégration PostgreSQL ignorés)")
    psycopg = pytest.importorskip("psycopg")
    from psycopg.conninfo import make_conninfo

    from sga.synthetic.generate import generate, load

    try:
        admin = psycopg.connect(dsn, autocommit=True)
    except psycopg.OperationalError as exc:
        pytest.skip(f"PostgreSQL injoignable : {exc}")

    name = f"sga_test_{uuid.uuid4().hex[:8]}"
    admin.execute(f'CREATE DATABASE "{name}"')
    test_dsn = make_conninfo(dsn, dbname=name)
    try:
        with psycopg.connect(test_dsn, autocommit=True) as conn:
            for f in SQL_FILES:
                conn.execute((INIT / f).read_text(encoding="utf-8"))
        assert load(generate(N, 42), test_dsn)
        conn = psycopg.connect(test_dsn)
        yield conn
        conn.close()
    finally:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.close()
