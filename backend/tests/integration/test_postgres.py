import psycopg
import pytest

from sga.synthetic.columns import COLUMN_NAMES

from .conftest import N

pytestmark = pytest.mark.integration


def _view_columns(pg):
    rows = pg.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'v_clients_39_vars' ORDER BY ordinal_position"
    ).fetchall()
    return [r[0] for r in rows]


def _as_role(pg, role, sql):
    pg.rollback()
    try:
        pg.execute(f"SET ROLE {role}")
        cur = pg.execute(sql)
        return cur.fetchall() if cur.description else []
    finally:
        pg.rollback()


def _denied(pg, role, sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        _as_role(pg, role, sql)


def test_vue_39_colonnes_et_effectifs(pg):
    assert _view_columns(pg) == COLUMN_NAMES
    assert pg.execute("SELECT count(*) FROM v_clients_39_vars").fetchone()[0] == N
    assert pg.execute("SELECT count(*) FROM fact_flux_mensuels").fetchone()[0] == N * 12


def test_pivot_t1_coherent_avec_table_longue(pg):
    row = pg.execute(
        "SELECT v.radical, v.debit_fev, v.freq_credit_mars FROM v_clients_39_vars v LIMIT 1"
    ).fetchone()
    deb = pg.execute(
        "SELECT debit FROM fact_flux_mensuels WHERE radical=%s AND mois=2", (row[0],)
    ).fetchone()[0]
    fc = pg.execute(
        "SELECT freq_credit FROM fact_flux_mensuels WHERE radical=%s AND mois=3", (row[0],)
    ).fetchone()[0]
    assert (row[1], row[2]) == (deb, fc)


def test_ref_colonnes_39_lignes(pg):
    assert pg.execute("SELECT count(*) FROM ref_colonnes").fetchone()[0] == 39


def test_app_reader_lit_la_vue_mais_pas_les_tables(pg):
    assert len(_as_role(pg, "sga_app_reader", "SELECT * FROM v_clients_39_vars")) == N
    _denied(pg, "sga_app_reader", "SELECT * FROM dim_clients")
    _denied(pg, "sga_app_reader", "SELECT * FROM fact_flux_mensuels")
    _denied(pg, "sga_app_reader", "DELETE FROM dim_clients")


def test_data_engineer_sans_donnees_clients(pg):
    assert len(_as_role(pg, "sga_data_engineer", "SELECT * FROM v_qualite_donnees")) == 2
    assert len(_as_role(pg, "sga_data_engineer", "SELECT * FROM ref_colonnes")) == 39
    _denied(pg, "sga_data_engineer", "SELECT * FROM dim_clients")
    _denied(pg, "sga_data_engineer", "SELECT * FROM v_clients_39_vars")
    _as_role(pg, "sga_data_engineer", "CREATE TABLE eng.t_test (x int)")


def test_auditeur_sans_acces_commercial(pg):
    _denied(pg, "sga_auditor", "SELECT * FROM v_clients_39_vars")
    _denied(pg, "sga_auditor", "SELECT * FROM dim_clients")


def test_loader_ecriture_seule(pg):
    _denied(pg, "sga_loader", "SELECT * FROM dim_clients")
