"""PostgreSQL : rôle `sga_mkt`, stockage des campagnes, SQL d'export."""

import pytest

from sga.pep.copilote.execution import ErreurExecution
from sga.pep.copilote.lecteur_pg import LecteurPg
from sga.pep.mkt_depot import DepotPg
from sga.policy.catalogue import charger_catalogue
from sga.semantique.export import compiler_export
from sga.semantique.modele import charger_modele
from sga.semantique.validation import Filtre

pytestmark = pytest.mark.integration


def test_sql_d_export_avec_le_role_mkt(pg_data_dsn):
    modele = charger_modele(catalogue=charger_catalogue())
    filtres = [Filtre("score_appetence_epargne", ">=", 0.5), Filtre("tranche_age", "=", "30-39")]
    export = compiler_export(filtres, modele, 5001)
    ((noms, lignes),) = LecteurPg(pg_data_dsn, role="sga_mkt").lire([(export.sql, export.params)])
    assert noms == export.colonnes and lignes
    assert len({ligne[0] for ligne in lignes}) == len(lignes)  # un client par ligne
    assert {ligne[1] for ligne in lignes} == {"30-39"} and min(x[3] for x in lignes) >= 0.5


@pytest.mark.parametrize("table", ["core.client_produit", "core.mouvement_mensuel"])
def test_le_role_mkt_ne_lit_ni_detention_ni_flux(pg_data_dsn, table):
    with pytest.raises(ErreurExecution, match="InsufficientPrivilege"):
        LecteurPg(pg_data_dsn, role="sga_mkt").lire([(f"SELECT 1 FROM {table}", {})])


def test_depot_et_double_validation(pg_data_dsn):
    import psycopg
    from psycopg.conninfo import make_conninfo

    depot = DepotPg(make_conninfo(pg_data_dsn, options="-c role=sga_mkt"))
    c = depot.creer_campagne("Test", "u-mkt-01")
    e = depot.creer_export(c.id_campagne, 20, {"outil": "donnees"}, "u-mkt-01", 1)
    with pytest.raises(psycopg.errors.CheckViolation):
        depot.valider(e.id_export, "u-mkt-01")
    assert depot.valider(e.id_export, "u-mkt-02")
    assert not depot.valider(e.id_export, "u-mkt-03")
    assert depot.exports()[-1].valide_par == "u-mkt-02" and depot.campagnes()[-1].nom == "Test"
