"""Cohérence entre le dictionnaire Python (columns.py) et les scripts SQL d'init."""

import re
from pathlib import Path

from sga.synthetic.columns import COLUMN_NAMES, DIM_NAMES
from sga.synthetic.ddl import ref_colonnes_sql

INIT = Path(__file__).resolve().parents[2] / "infra" / "postgres" / "init"
SKIP = ("PRIMARY", "CONSTRAINT", "CHECK", "FOREIGN", "UNIQUE")


def _table_columns(sql: str, table: str) -> list[str]:
    block = re.search(rf"CREATE TABLE {table} \((.*?)\n\);", sql, re.S).group(1)
    names = []
    for line in block.splitlines():
        tok = line.strip().split()
        if tok and tok[0] not in SKIP:
            names.append(tok[0])
    return names


def test_schema_dim_clients_suit_le_dictionnaire():
    sql = (INIT / "01_schema.sql").read_text(encoding="utf-8")
    assert _table_columns(sql, "dim_clients") == DIM_NAMES
    assert _table_columns(sql, "fact_flux_mensuels") == [
        "radical", "mois", "debit", "freq_debit", "credit", "freq_credit",
    ]  # fmt: skip


def test_vue_expose_exactement_les_39_colonnes_dans_l_ordre():
    sql = (INIT / "02_view.sql").read_text(encoding="utf-8")
    body = sql.split("CREATE VIEW v_clients_39_vars AS")[1].split("FROM dim_clients c")[0]
    names = []
    for line in body.splitlines():
        m = re.search(r"(?:\bc\.(\w+)|\bAS (\w+))\s*,?\s*$", line.strip())
        if m:
            names.append(m.group(1) or m.group(2))
    assert names == COLUMN_NAMES


def test_ref_colonnes_genere_a_jour():
    actual = (INIT / "04_ref_colonnes.sql").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert actual == ref_colonnes_sql()


def test_roles_sod_sans_select_donnees_clients():
    sql = (INIT / "03_roles.sql").read_text(encoding="utf-8")
    grants = [ln for ln in sql.splitlines() if ln.startswith("GRANT SELECT")]
    for g in grants:
        assert "dim_clients" not in g and "fact_flux_mensuels" not in g
    assert "sga_auditor" not in " ".join(g for g in sql.splitlines() if g.startswith("GRANT"))


def test_inference_sql_droits_minimaux_et_idempotent():
    sql = (INIT / "07_rag_inference.sql").read_text(encoding="utf-8")
    grants = [ln for ln in sql.splitlines() if ln.startswith("GRANT")]
    # sga_inference : la vue et client_index uniquement, jamais les tables de base
    assert "GRANT SELECT ON v_clients_39_vars, client_index TO sga_inference;" in grants
    assert not any("dim_clients" in g or "fact_flux" in g for g in grants)
    # le chargeur n'a que EXECUTE sur la fonction de remplissage (aucun SELECT)
    assert "GRANT EXECUTE ON FUNCTION refresh_client_index() TO sga_loader;" in grants
    assert not any("SELECT" in g and "sga_loader" in g for g in grants)
    assert "SECURITY DEFINER" in sql and "CREATE TABLE IF NOT EXISTS client_index" in sql
    # le rôle existe dès 03 (05_passwords.sh s'exécute avant 07)
    assert "'sga_inference'" in (INIT / "03_roles.sql").read_text(encoding="utf-8")
    assert "sga_inference" in (INIT / "05_passwords.sh").read_text(encoding="utf-8")
