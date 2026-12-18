"""Schéma normalisé (ref, core, copilot) sur PostgreSQL : structure, fidélité, droits."""

import psycopg
import pytest

from sga.policy.catalogue import GENERALISATIONS, charger_catalogue
from sga.synthetic.generate import generate
from sga.synthetic.normalise import load_normalise, normaliser

from .conftest import N

pytestmark = pytest.mark.integration

TYPES = {
    "entier": lambda t: t in ("smallint", "integer", "bigint"),
    "decimal": lambda t: t.startswith("numeric"),
    "texte": lambda t: t == "text" or t.startswith("character"),
    "date": lambda t: t == "date",
    "booleen": lambda t: t == "boolean",
}


@pytest.fixture(scope="module")
def cat():
    return charger_catalogue()


def un(pg, sql, params=None):
    return pg.execute(sql, params).fetchone()[0]


def en_tant_que(pg, role, *requetes):
    pg.rollback()
    try:
        pg.execute(f"SET ROLE {role}")
        for sql in requetes:
            cur = pg.execute(sql)
        return cur.fetchall() if cur.description else []
    finally:
        pg.rollback()


def refuse(pg, role, sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        en_tant_que(pg, role, sql)


# --- Structure ------------------------------------------------------------
def test_la_vue_expose_exactement_les_colonnes_du_catalogue_dans_l_ordre(pg, cat):
    lignes = pg.execute(
        "SELECT a.attname, format_type(a.atttypid, a.atttypmod) FROM pg_attribute a "
        "WHERE a.attrelid = 'copilot.client_360'::regclass AND a.attnum > 0 AND NOT a.attisdropped "
        "ORDER BY a.attnum"
    ).fetchall()
    assert [nom for nom, _ in lignes] == cat.noms_de_la_vue()
    types = dict(lignes)
    for c in cat.colonnes_de_la_vue:
        assert TYPES[c.type](types[c.nom]), (c.nom, c.type, types[c.nom])
        if c.generalisation:
            _, sql_type, _ = GENERALISATIONS[c.generalisation]
            assert types[c.colonne_derivee] == sql_type


def test_vue_materialisee_avec_index_unique_pour_le_rafraichissement_concurrent(pg):
    assert un(pg, "SELECT relkind FROM pg_class WHERE oid = 'copilot.client_360'::regclass") == "m"
    unique = pg.execute(
        "SELECT indexdef FROM pg_indexes WHERE schemaname = 'copilot' AND "
        "indexname = 'client_360_id_client'"
    ).fetchone()
    assert unique and "UNIQUE" in unique[0]


def test_chaque_colonne_du_catalogue_a_sa_source_dans_le_schema(pg, cat):
    def colonnes(table):
        schema, nom = table.split(".")
        rows = pg.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s",
            (schema, nom),
        ).fetchall()
        return {r[0] for r in rows}

    produits = {r[0] for r in pg.execute("SELECT code_produit FROM ref.produit")}
    modeles = {r[0] for r in pg.execute("SELECT code_modele FROM ref.modele_score")}
    for c in cat.colonnes:
        if c.groupe == "IDENTIFIANT":
            assert c.nom in colonnes(c.table)
        elif c.source == "core.client":
            assert c.nom in colonnes("core.client"), c.nom
        elif c.source in ("ref.wilaya", "ref.segment", "ref.categorie_client"):
            assert "libelle" in colonnes(c.source), c.nom
        elif c.source == "core.client_produit":
            assert c.produit in produits, c.nom
        elif c.source == "core.client_score":
            assert ("attrition" if c.groupe == "SCORE_ATTRITION" else f"app_{c.produit}") in modeles
        else:
            assert c.mesure in colonnes("core.mouvement_mensuel"), c.nom


def test_effectifs(pg):
    assert un(pg, "SELECT count(*) FROM core.client_identite") == N
    assert un(pg, "SELECT count(*) FROM core.client") == N
    assert un(pg, "SELECT count(*) FROM core.client_score") == N * 6
    assert un(pg, "SELECT count(*) FROM core.mouvement_mensuel") == N * 12
    assert un(pg, "SELECT count(*) FROM copilot.client_360") == N
    assert un(pg, "SELECT count(*) FROM ref.wilaya") == 58
    assert un(pg, "SELECT count(*) FROM ref.produit") == 11


# --- Fidélité à l'ancien schéma ------------------------------------------------------------
def test_la_nouvelle_vue_reproduit_l_ancienne_ligne_a_ligne(pg):
    ecarts = pg.execute(
        """SELECT count(*) FILTER (WHERE v.age <> n.age OR v.code_agence <> n.code_agence
                                   OR v.date_entree_relation <> n.date_entree_relation),
                  count(*) FILTER (WHERE v.libelle_segment <> n.segment
                                   OR v.libelle_profil_sga <> n.categorie_client),
                  count(*) FILTER (WHERE (v.top_client_actif = 1) <> n.top_client_actif
                                   OR (v.top_csm = 1) <> n.top_csm
                                   OR (v.top_engagement = 1) <> n.top_engagement),
                  count(*) FILTER (WHERE (v.top_epargne = 1) <> n.top_epargne
                                   OR (v.pack = 1) <> n.pack OR (v.appli = 1) <> n.appli
                                   OR (v.credit_moto = 1) <> n.credit_moto
                                   OR (v.cpt_ccp_128 = 1) <> n.cpt_ccp_128),
                  count(*) FILTER (WHERE v.score_attrition <> n.score_attrition
                                   OR v.score_appetence_ppo <> n.score_appetence_ppo),
                  count(*) FILTER (WHERE v.debit_janv <> n.debit_janv
                                   OR v.freq_debit_fev <> n.freq_debit_fev
                                   OR v.credit_mars <> n.credit_mars
                                   OR v.freq_credit_mars <> n.freq_credit_mars),
                  count(*)
             FROM v_clients_39_vars v
             JOIN core.client_identite i USING (radical)
             JOIN copilot.client_360 n USING (id_client)"""
    ).fetchone()
    assert ecarts == (0, 0, 0, 0, 0, 0, N)


def test_wilaya_du_client_differe_parfois_de_celle_de_l_agence(pg):
    differents = un(
        pg,
        "SELECT count(*) FROM core.client c JOIN ref.agence a USING (code_agence) "
        "WHERE c.code_wilaya <> a.code_wilaya",
    )
    assert 0 < differents < N * 0.25  # « majoritairement » identique (Q3), jamais toujours


def test_tranches_d_age_et_annee_d_entree(pg):
    bad = un(
        pg,
        "SELECT count(*) FROM copilot.client_360 WHERE "
        "tranche_age <> (age / 10 * 10) || '-' || (age / 10 * 10 + 9) "
        "OR annee_entree <> EXTRACT(YEAR FROM date_entree_relation)",
    )
    assert bad == 0


# --- Contraintes ------------------------------------------------------------
@pytest.mark.parametrize(
    ("sql", "erreur"),
    [
        ("INSERT INTO core.mouvement_mensuel VALUES (1, '2025-01-15', 0, 0, 0, 0)",
         psycopg.errors.CheckViolation),
        ("INSERT INTO core.client_score VALUES (1, 'attrition', '2026-01-01', 1.5)",
         psycopg.errors.CheckViolation),
        ("INSERT INTO ref.modele_score VALUES ('x', 'x', 'attrition', 'epargne')",
         psycopg.errors.CheckViolation),
        ("INSERT INTO core.client_produit VALUES (1, 'crypto', NULL)",
         psycopg.errors.ForeignKeyViolation),
        ("INSERT INTO core.client_identite VALUES (777777, '00000001'), (777778, '00000001')",
         psycopg.errors.UniqueViolation),
    ],
    ids=["mois_pas_le_1er", "score_hors_0_1", "attrition_avec_produit", "produit_inconnu",
         "radical_en_double"],
)  # fmt: skip
def test_contraintes_du_schema(pg, sql, erreur):
    pg.rollback()
    try:
        with pytest.raises(erreur):
            pg.execute(sql)
    finally:
        pg.rollback()


# --- Droits ------------------------------------------------------------
def test_le_lecteur_lit_la_vue_et_les_tables_du_modele_mais_jamais_le_radical(pg):
    """P6.4 : le compilateur lit core.* et ref.* ; core.client_identite reste fermé (ADR 0014)."""
    assert len(en_tant_que(pg, "sga_app_reader", "SELECT 1 FROM copilot.client_360")) == N
    for table in ("core.client", "core.client_score", "ref.wilaya", "core.mouvement_mensuel"):
        assert en_tant_que(pg, "sga_app_reader", f"SELECT 1 FROM {table} LIMIT 1")
    refuse(pg, "sga_app_reader", "SELECT * FROM core.client_identite")
    refuse(pg, "sga_app_reader", "SELECT radical FROM core.client_identite")
    for role in ("sga_app_reader", "sga_inference"):
        refuse(pg, role, "INSERT INTO ref.wilaya VALUES (999, 'x')")
        refuse(pg, role, "UPDATE core.client SET age = 30")


def test_le_chargeur_ecrit_sans_lire_et_rafraichit_sans_acceder(pg):
    for table in ("core.client", "copilot.client_360", "ref.wilaya"):
        refuse(pg, "sga_loader", f"SELECT * FROM {table}")
    en_tant_que(pg, "sga_loader", "INSERT INTO core.client_identite VALUES (999999, '99999999')")
    en_tant_que(pg, "sga_loader", "SELECT copilot.rafraichir_client_360()")
    refuse(pg, "sga_app_reader", "SELECT copilot.rafraichir_client_360()")


def test_le_rafraichissement_prend_en_compte_les_nouvelles_donnees(pg):
    pg.rollback()
    try:
        avant = un(pg, "SELECT top_csm FROM copilot.client_360 WHERE id_client = 1")
        pg.execute("UPDATE core.client SET top_csm = NOT top_csm WHERE id_client = 1")
        assert un(pg, "SELECT top_csm FROM copilot.client_360 WHERE id_client = 1") == avant
        pg.execute("SELECT copilot.rafraichir_client_360()")
        assert un(pg, "SELECT top_csm FROM copilot.client_360 WHERE id_client = 1") != avant
    finally:
        pg.rollback()  # le rafraîchissement est transactionnel : la vue retrouve son état


# --- Chargement ------------------------------------------------------------
def test_chargement_idempotent_et_rechargement(make_db):
    dsn = make_db(load_data=False)
    jeu = normaliser(generate(120, 42))
    assert load_normalise(jeu, dsn) is True
    assert load_normalise(jeu, dsn) is False  # déjà peuplée : aucune ligne dupliquée
    assert load_normalise(jeu, dsn, truncate=True) is True
    with psycopg.connect(dsn) as conn:
        assert conn.execute("SELECT count(*) FROM core.client").fetchone()[0] == 120
        assert conn.execute("SELECT count(*) FROM copilot.client_360").fetchone()[0] == 120
