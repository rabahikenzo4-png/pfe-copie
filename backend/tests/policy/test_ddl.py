"""Scripts SQL du schéma normalisé : fichiers générés à jour, droits minimaux, cohérence."""

import re

import pytest

from sga.policy.catalogue import charger_catalogue
from sga.policy.ddl import INIT, REF_SQL, VUE_SQL, client_360_sql, ref_donnees_sql
from sga.synthetic.domains import (
    AGENCE_CODES,
    MODELES_SCORE,
    PRODUITS,
    PROFILS,
    SEGMENTS,
    WILAYAS,
)
from sga.synthetic.generate import generate
from sga.synthetic.normalise import TABLES, normaliser

SCHEMA_SQL = INIT / "09_schema_normalise.sql"


def lire(chemin) -> str:
    return chemin.read_text(encoding="utf-8").replace("\r\n", "\n")


def colonnes_de_table(sql: str, table: str) -> list[str]:
    corps = re.search(rf"CREATE TABLE {re.escape(table)} \((.*?)\n\);", sql, re.S).group(1)
    noms = []
    for ligne in corps.splitlines():
        jetons = ligne.strip().split()
        if jetons and not jetons[0].startswith("--") and jetons[0] not in (
            "PRIMARY", "CHECK", "FOREIGN", "UNIQUE", "CONSTRAINT",
        ):  # fmt: skip
            noms.append(jetons[0])
    return noms


def lignes_inserees(sql: str, table: str) -> int:
    corps = sql.split(f"INSERT INTO {table} (")[1].split(";\n")[0]
    return len(re.findall(r"^  \(", corps, re.M))


# --- Fichiers générés ---------------------------------------------------------------------------
def test_ref_donnees_genere_a_jour():
    assert lire(REF_SQL) == ref_donnees_sql()


def test_client_360_genere_a_jour():
    assert lire(VUE_SQL) == client_360_sql()


def test_fichiers_sql_en_lf():  # un script .sh ou .sql en CRLF casse l'init de Docker
    for f in (SCHEMA_SQL, REF_SQL, VUE_SQL):
        assert b"\r\n" not in f.read_bytes(), f.name


def test_la_vue_expose_exactement_les_colonnes_du_catalogue_dans_l_ordre():
    sql = lire(VUE_SQL)
    selection = sql.split("\nSELECT ")[1].split("\n  FROM core.client c")[0]
    noms = []
    for ligne in ("c.id_client" + selection.removeprefix("c.id_client")).splitlines():
        m = re.search(r"(?:\bAS (\w+)|\b[a-z]+\.(\w+))\s*,?\s*$", ligne.strip())
        assert m, ligne
        noms.append(m.group(1) or m.group(2))
    assert noms == charger_catalogue().noms_de_la_vue()


def test_aucun_nombre_de_colonnes_en_dur_dans_les_scripts_normalises():  # incohérence I3
    for f in (SCHEMA_SQL, VUE_SQL):
        assert not re.search(r"\b39\b", lire(f)), f.name
    assert "v_clients_39_vars" not in lire(VUE_SQL)


def test_vue_materialisee_rafraichissable_sans_bloquer_les_lecteurs():
    sql = lire(VUE_SQL)
    assert "CREATE MATERIALIZED VIEW copilot.client_360" in sql
    assert "CREATE UNIQUE INDEX client_360_id_client ON copilot.client_360 (id_client)" in sql
    assert "REFRESH MATERIALIZED VIEW CONCURRENTLY copilot.client_360" in sql
    for colonne in ("wilaya", "segment", "code_agence"):
        assert f"ON copilot.client_360 ({colonne})" in sql


# --- Droits : moindre privilège ----------------------------------------------------------------
def test_droits_du_chargeur_et_du_lecteur():
    base, vue = lire(SCHEMA_SQL), lire(VUE_SQL)
    grants = [ln for ln in (base + vue).splitlines() if ln.startswith("GRANT")]
    assert not any("SELECT" in g and "sga_loader" in g for g in grants)  # écriture seule
    assert "GRANT SELECT ON copilot.client_360 TO sga_app_reader;" in grants
    assert "GRANT EXECUTE ON FUNCTION copilot.rafraichir_client_360() TO sga_loader;" in grants
    # sga_app_reader ne reçoit rien sur ref ni core
    lecteur = [g for g in grants if "sga_app_reader" in g]
    assert not any(re.search(r"\b(ref|core)\.", g) for g in lecteur)
    assert "REVOKE ALL ON SCHEMA ref, core, copilot FROM PUBLIC;" in base


def test_fonction_de_rafraichissement_securisee():
    sql = lire(VUE_SQL)
    assert "SECURITY DEFINER SET search_path = pg_catalog, copilot" in sql
    assert "REVOKE ALL ON FUNCTION copilot.rafraichir_client_360() FROM PUBLIC;" in sql


def test_roles_utilises_existent_dans_03_roles():
    roles = lire(INIT / "03_roles.sql")
    for role in ("sga_loader", "sga_app_reader"):
        assert f"'{role}'" in roles


# --- Référentiels --------------------------------------------------------------------------------
def test_effectifs_des_referentiels():
    sql = lire(REF_SQL)
    assert lignes_inserees(sql, "ref.wilaya") == len(WILAYAS) == 58
    assert lignes_inserees(sql, "ref.agence") == len(AGENCE_CODES)
    assert lignes_inserees(sql, "ref.segment") == len(SEGMENTS)
    assert lignes_inserees(sql, "ref.categorie_client") == len(PROFILS)
    assert lignes_inserees(sql, "ref.produit") == len(PRODUITS)
    assert lignes_inserees(sql, "ref.modele_score") == len(MODELES_SCORE)


def test_apostrophes_echappees_dans_les_referentiels():
    sql = lire(REF_SQL)
    assert "M''Sila" in sql and "Aïn Defla" in sql and "Score d''attrition" in sql


# --- Structure et jeu de données ---------------------------------------------------------------
@pytest.fixture(scope="module")
def jeu():
    return normaliser(generate(300, 42))


def test_colonnes_des_tables_core_conformes_au_jeu_genere(jeu):
    sql = lire(SCHEMA_SQL)
    for table, donnees in jeu.tables().items():
        assert colonnes_de_table(sql, table) == list(donnees), table


def test_toutes_les_tables_core_sont_chargees_et_accordees(jeu):
    sql = lire(SCHEMA_SQL)
    assert set(jeu.tables()) == set(TABLES.values())
    for table in TABLES.values():
        assert re.search(rf"CREATE TABLE {re.escape(table)} \(", sql)
        assert table in sql.split("GRANT INSERT, TRUNCATE ON")[1]
