"""Graphe sémantique généré (P6.2) : cohérence avec les YAML, PostgreSQL et le PDP.

Nécessite SGA_TEST_NEO4J_URI (et SGA_TEST_DSN pour les tests PostgreSQL). L'amorçage regénère
les nœuds sémantiques du Neo4j de test ; il ne touche pas aux autres étiquettes.
"""

import os

import psycopg
import pytest

from sga.graph.client import GraphSettings, get_driver
from sga.graph.semantique import GrapheIndisponible, GrapheSemantique, amorcer, lignes
from sga.pdp.acces.matrice import charger_matrice
from sga.semantique.modele import charger_modele

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def modele():
    return charger_modele()


@pytest.fixture(scope="module")
def matrice():
    return charger_matrice()


@pytest.fixture(scope="module")
def driver(modele, matrice):
    uri = os.environ.get("SGA_TEST_NEO4J_URI")
    if not uri:
        pytest.skip("SGA_TEST_NEO4J_URI non défini")
    drv = get_driver(GraphSettings(uri=uri))
    try:
        drv.verify_connectivity()
    except Exception as exc:
        drv.close()
        pytest.skip(f"Neo4j injoignable : {exc}")
    amorcer(drv, modele, matrice)
    yield drv
    drv.close()


def lire(driver, requete, **p):
    with driver.session() as s:
        return [r.data() for r in s.run(requete, **p)]


def test_amorcage_idempotent_et_version(driver, modele, matrice):
    marque = amorcer(driver, modele, matrice)
    assert GrapheSemantique(driver).version() == marque
    (n,) = lire(driver, "MATCH (t:Table) RETURN count(t) AS n")
    assert n["n"] == len(modele.tables)
    (c,) = lire(driver, "MATCH (c:Colonne) RETURN count(c) AS n")
    assert c["n"] == len(modele.catalogue.colonnes)


def test_aucune_personne_dans_le_graphe(driver):
    requete = "MATCH (n) WHERE n:User OR n:Utilisateur OR n:Compte RETURN n LIMIT 1"
    assert lire(driver, requete) == []


def test_peut_voir_egal_a_la_matrice(driver, matrice):
    graphe = {
        (r["f"], r["g"]): (r["m"], r["e"], r["p"])
        for r in lire(
            driver,
            "MATCH (f:Famille)-[a:PEUT_VOIR]->(g:Groupe) "
            "RETURN f.code AS f, g.nom AS g, a.mode AS m, a.export AS e, a.portee AS p",
        )
    }
    attendu = {
        (f, g): (r.mode.value, r.export, r.portee)
        for f, regles in matrice.acces.items()
        for g, r in regles.items()
    }
    assert graphe == attendu


def test_postes_et_portee_produit(driver, matrice):
    graphe = {
        r["p"]: (r["f"], r["pr"])
        for r in lire(
            driver,
            "MATCH (p:Poste)-[:RATTACHE_A]->(f:Famille) "
            "OPTIONAL MATCH (p)-[:LIMITE_A]->(pr:Produit) "
            "RETURN p.code AS p, f.code AS f, pr.code AS pr",
        )
    }
    assert graphe == {p.code: (p.famille, p.produit) for p in matrice.postes.values()}


def test_postes_egaux_a_iam_poste(driver, matrice, make_db):
    from sga.auth.stockage_pg import StockagePg

    dsn = make_db(False)
    StockagePg(dsn).enregistrer_postes(list(matrice.postes.values()))
    with psycopg.connect(dsn) as c:
        iam = {code: (fam, prod) for code, fam, prod in
               c.execute("SELECT code, famille, produit FROM iam.poste").fetchall()}  # fmt: skip
    graphe = {
        r["p"]: (r["f"], r["pr"])
        for r in lire(
            driver,
            "MATCH (p:Poste)-[:RATTACHE_A]->(f:Famille) "
            "OPTIONAL MATCH (p)-[:LIMITE_A]->(pr:Produit) "
            "RETURN p.code AS p, f.code AS f, pr.code AS pr",
        )
    }
    assert graphe == iam


def test_jointures_et_plus_courts_chemins_egaux_au_modele(driver, modele):
    g = GrapheSemantique(driver)
    for table in modele.tables:
        assert g.chemin(modele.racine, table) == modele.chemin(table), table
    with pytest.raises(ValueError, match="aucun chemin"):
        g.chemin("wilaya", "client")  # les jointures sont orientées depuis la racine


def test_indicateurs_utilisent_les_colonnes_du_modele(driver, modele, matrice):
    attendu = {i["nom"]: set(i["colonnes"]) for i in lignes(modele, matrice)["indicateurs"]}
    graphe: dict[str, set[str]] = {}
    for r in lire(driver, "MATCH (i:Indicateur) OPTIONAL MATCH (i)-[:UTILISE]->(c:Colonne) "
                          "RETURN i.nom AS i, c.nom AS c"):  # fmt: skip
        graphe.setdefault(r["i"], set()).update({r["c"]} - {None})
    assert graphe == attendu


def test_synonymes_relies_a_leur_cible(driver, modele):
    g = GrapheSemantique(driver)
    assert sorted(g.synonymes()) == sorted((s.texte, s.cible, s.valeur) for s in modele.synonymes)


def test_candidats_suivent_peut_voir(driver):
    g = GrapheSemantique(driver)
    mkt, dir_, aud = g.candidats("MKT"), g.candidats("DIR"), g.candidats("AUD")
    assert "debit_moyen" in dir_["Indicateur"] and "debit_moyen" not in mkt["Indicateur"]
    assert "mois" not in mkt["Dimension"]  # FLUX refusé au marketing
    assert aud["Dimension"] == set() and aud["Filtre"] == set()
    assert aud["Indicateur"] == {"nb_clients"}  # aucune colonne : le PDP tranchera
    assert g.candidats("INCONNUE") == {"Indicateur": set(), "Dimension": set(), "Filtre": set()}


def test_graphe_indisponible():
    drv = get_driver(GraphSettings(uri="bolt://127.0.0.1:1", password="x" * 20))
    try:
        with pytest.raises(GrapheIndisponible):
            GrapheSemantique(drv).version()
    finally:
        drv.close()


def test_graphe_vide_signale(driver, modele, matrice):
    with driver.session() as s:
        s.run("MATCH (v:VersionSemantique) DETACH DELETE v").consume()
    try:
        with pytest.raises(GrapheIndisponible, match="seed"):
            GrapheSemantique(driver).version()
    finally:
        amorcer(driver, modele, matrice)


# --- modèle <-> information_schema (P6.1/P6.2) --------------------------------------------------
def test_chaque_table_cle_et_expression_existe_dans_postgresql(modele, make_db):
    dsn = make_db(False)
    with psycopg.connect(dsn) as c:
        for t in modele.tables.values():
            c.execute(f"SELECT 1 FROM {t.relation} LIMIT 0")
        for j in modele.jointures:
            de, vers = modele.tables[j.de].relation, modele.tables[j.vers].relation
            c.execute(f"SELECT a.{j.cle_de}, b.{j.cle_vers} FROM {de} a, {vers} b LIMIT 0")
        for champ in modele.champs.values():
            relation = modele.tables[champ.table].relation
            expr = champ.expression.replace("{t}", "t")
            colonnes = [expr]
            if champ.restriction:
                colonnes.append(f"t.{champ.restriction.colonne}")
                if champ.restriction.dernier:
                    colonnes.append(f"t.{champ.restriction.dernier}")
            c.execute(f"SELECT {', '.join(colonnes)} FROM {relation} t LIMIT 0")


@pytest.mark.parametrize("famille", ["DIR", "MKT", "PRD", "DAT", "AUD"])
def test_contexte_neo4j_equivalent_au_calcul_pur(driver, modele, matrice, famille):
    """Neo4j ne doit ni ajouter ni retirer d'élément visible par rapport au PDP seul."""
    from datetime import UTC, datetime

    from sga.pdp.acces import Moteur, Principal
    from sga.semantique.contexte import calculer_contexte

    poste, produit = {
        "DIR": ("DIR_RETAIL", None), "MKT": ("RESP_CRM", None), "PRD": ("CDP_EPARGNE", "epargne"),
        "DAT": ("DATA_ANALYST", None), "AUD": ("DPO", None),
    }[famille]  # fmt: skip
    moteur = Moteur(matrice, modele.catalogue)
    qui = Principal(f"u-{famille.lower()}", famille, poste, produit=produit)
    now = datetime(2026, 12, 18, 12, tzinfo=UTC)
    graphe = GrapheSemantique(driver)
    pur = calculer_contexte(modele, moteur, qui, now)
    avec_graphe = calculer_contexte(
        modele, moteur, qui, now, candidats=graphe.candidats(famille), synonymes=graphe.synonymes()
    )
    assert avec_graphe == pur
