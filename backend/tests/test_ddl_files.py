"""Cohérence des scripts SQL d'initialisation de PostgreSQL."""

from pathlib import Path

INIT = Path(__file__).resolve().parents[2] / "infra" / "postgres" / "init"


def test_scripts_d_init_connus_et_ordonnes():
    """Un script ajouté ou retiré doit l'être aussi de la fabrique de bases de test."""
    from tests.integration.conftest import SQL_FILES

    sur_disque = sorted(p.name for p in INIT.iterdir() if p.suffix == ".sql")
    assert sur_disque == SQL_FILES == sorted(SQL_FILES)


def test_roles_sans_droit_sur_les_donnees_clients_en_public():
    sql = (INIT / "03_roles.sql").read_text(encoding="utf-8")
    grants = [ln for ln in sql.splitlines() if ln.startswith("GRANT")]
    assert not any("SELECT" in g for g in grants)
    assert "sga_auditor" not in " ".join(grants)
    for ancien in ("dim_clients", "fact_flux_mensuels", "v_clients_39_vars", "ref_colonnes"):
        assert ancien not in sql


def test_extensions_requises_par_core():
    sql = (INIT / "00_extensions.sql").read_text(encoding="utf-8")
    assert "pgcrypto" in sql and "vector" in sql
