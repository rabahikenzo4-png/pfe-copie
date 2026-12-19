"""Contrôle du SQL compilé (P6.5) : le compilateur passe, toute dérive est refusée."""

import itertools
from dataclasses import replace

import pytest

from sga.semantique.compilateur import compiler
from sga.semantique.controle import ControleRefuse, controler
from sga.semantique.validation import valider

K = 15
REQ = {
    "outil": "donnees",
    "indicateurs": [
        {"nom": "taux_detention", "produit": "epargne"},
        {"nom": "score_attrition_moyen"},
    ],
    "dimensions": ["segment"],
    "filtres": [{"champ": "top_csm", "op": "=", "valeur": False}],
}


@pytest.fixture(scope="module")
def base(contexte, modele):
    return compiler(valider(REQ, contexte("DIR"), modele), modele, K)


def muter(c, ancien, nouveau, *, seulement=None):
    """Remplace `ancien` par `nouveau` dans le(s) texte(s) SQL ; échoue s'il est introuvable."""
    champs = (seulement,) if seulement else ("sql", "groupes_sql", "masques_sql")
    assert any(ancien in getattr(c, f) for f in champs), ancien
    return replace(c, **{f: getattr(c, f).replace(ancien, nouveau) for f in champs})


def refus(c, modele, code, k=K):
    with pytest.raises(ControleRefuse) as e:
        controler(c, modele, k)
    assert e.value.code == code, e.value
    return e.value


# --- ce que le compilateur produit est toujours accepté --------------------------------------
def test_la_compilation_de_reference_est_acceptee(base, modele):
    controler(base, modele, K)


def test_tout_le_modele_compile_puis_passe_le_controle(contexte, modele):
    """Chaque indicateur x produit x axe, et chaque filtre, pour chaque famille qui les voit."""
    exemples = {"texte": "Alger", "entier": 30, "decimal": 0.5, "booleen": True}
    vus = 0
    for famille in ("DIR", "MKT", "PRD", "DAT"):
        ctx = contexte(famille)
        for nom, produits in ctx.indicateurs.items():
            for produit, axe in itertools.product(produits or (None,), sorted(ctx.dimensions)):
                ind = {"nom": nom, **({"produit": produit} if produit else {})}
                brut = {"outil": "donnees", "indicateurs": [ind], "dimensions": [axe]}
                try:
                    validee = valider(brut, ctx, modele)
                except Exception:  # noqa: BLE001 - combinaisons refusées par la règle de grain
                    continue
                controler(compiler(validee, modele, K), modele, K)
                vus += 1
        for nom in ctx.filtres:
            type_ = modele.champs[modele.filtres[nom].champ].type
            for op, valeur in (("=", exemples[type_]), ("dans", [exemples[type_]])):
                if op == "dans" and type_ in ("booleen", "decimal"):
                    continue
                filtre = {"champ": nom, "op": op, "valeur": valeur}
                brut = {
                    "outil": "donnees", "indicateurs": [{"nom": "nb_clients"}],
                    "dimensions": ["segment"], "filtres": [filtre],
                }  # fmt: skip
                try:
                    validee = valider(brut, ctx, modele)
                except Exception:  # noqa: BLE001
                    continue
                controler(compiler(validee, modele, K), modele, K)
                vus += 1
    assert vus > 300


def test_requete_sans_axe_ni_filtre_de_jointure(contexte, modele):
    brut = {
        "outil": "donnees", "indicateurs": [{"nom": "nb_clients"}],
        "filtres": [{"champ": "wilaya", "op": "=", "valeur": "Alger"}],
    }  # fmt: skip
    controler(compiler(valider(brut, contexte("DIR"), modele), modele, K), modele, K)


# --- forme générale ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("texte", "code"),
    [
        ("", "sql_invalide"),
        ("   ", "sql_invalide"),
        ("SELECT FROM WHERE (", "sql_invalide"),
        ("DROP TABLE core.client", "sql_invalide"),
        ("SELECT 1 UNION SELECT 2", "sql_invalide"),
    ],
)
def test_texte_invalide(base, modele, texte, code):
    refus(replace(base, sql=texte), modele, code)


def test_trop_long_commentaire_instructions_multiples(base, modele):
    refus(replace(base, sql=base.sql + " " * 25_000), modele, "sql_invalide")
    refus(muter(base, "ORDER BY", "-- x\nORDER BY", seulement="sql"), modele, "commentaire")
    refus(muter(base, "ORDER BY", "/* x */ ORDER BY", seulement="sql"), modele, "commentaire")
    refus(replace(base, sql=base.sql + "; SELECT 1"), modele, "instructions_multiples")
    refus(replace(base, sql=";"), modele, "sql_invalide")


# --- MIN et MAX, nœuds interdits ----------------------------------------------------------------
@pytest.mark.parametrize("fonction", ["MIN", "MAX"])
def test_min_et_max_sont_refuses_partout(base, modele, fonction):
    e = refus(muter(base, "AVG(j3.valeur)", f"{fonction}(j3.valeur)"), modele, "extremum_interdit")
    assert "MIN et MAX" in e.detail


@pytest.mark.parametrize(
    ("ancien", "nouveau", "detail"),
    [
        (
            "COUNT(DISTINCT c.id_client) AS n",
            "COALESCE(COUNT(DISTINCT c.id_client), 0) AS n",
            "Coalesce",
        ),
        ("SELECT j1.libelle", "SELECT *, j1.libelle", "Star"),
        ("SELECT j1.libelle", "SELECT DISTINCT j1.libelle", "Distinct"),
        ("LIMIT %(p4)s", "LIMIT ALL", "Var"),
        ("c.top_csm = %(p2)s", "c.top_csm = %(p2)s AND c.age::date = %(p0)s", "type"),
        ("c.top_csm = %(p2)s", "c.top_csm = %(p2)s AND c.age = %s", "positionnel"),
    ],
)
def test_noeuds_hors_liste_blanche(base, modele, ancien, nouveau, detail):
    c = muter(base, ancien, nouveau, seulement="sql")
    e = ControleRefuse
    with pytest.raises(e) as err:
        controler(c, modele, K)
    assert err.value.code in {"noeud_interdit", "parametre_inconnu"}
    assert detail in err.value.detail


def test_une_fonction_inconnue_est_refusee(base, modele):
    refus(
        muter(base, "AVG(j3.valeur)", "pg_sleep(j3.valeur)", seulement="sql"),
        modele,
        "noeud_interdit",
    )


# --- paramètres et littéraux -------------------------------------------------------------------
def test_parametres(base, modele):
    refus(replace(base, params={**base.params, "p0": ["a"]}), modele, "parametre_invalide")
    refus(replace(base, params={**base.params, "p0": None}), modele, "parametre_invalide")
    refus(muter(base, "%(p2)s", "%(zz)s", seulement="sql"), modele, "parametre_inconnu")
    params = {k: v for k, v in base.params.items() if k != "p0"}
    refus(replace(base, params=params), modele, "parametre_inconnu")


def test_une_valeur_ecrite_dans_le_sql_est_refusee(base, modele):
    refus(
        muter(base, "c.top_csm = %(p2)s", "c.top_csm = %(p2)s AND c.age > 777"),
        modele,
        "litteral_interdit",
    )
    refus(muter(base, "c.top_csm = %(p2)s", "c.top_csm = 'x'"), modele, "litteral_interdit")


def test_rang_positionnel_refuse(base, modele):
    refus(muter(base, "GROUP BY j1.libelle", "GROUP BY 1"), modele, "groupement_invalide")
    refus(
        muter(base, "ORDER BY segment", "ORDER BY 1", seulement="sql"),
        modele,
        "groupement_invalide",
    )


# --- relations, alias, colonnes ----------------------------------------------------------------
def test_relation_non_declaree(base, modele):
    refus(muter(base, "ref.segment", "core.client_identite"), modele, "relation_non_declaree")
    refus(muter(base, "ref.segment", "public.table_inconnue"), modele, "relation_non_declaree")
    sans = tuple(r for r in base.relations if r != "ref.segment")
    e = refus(replace(base, relations=sans), modele, "relation_non_declaree")
    assert "hors de la compilation" in e.detail


def test_la_racine_doit_etre_core_client(base, modele):
    e = refus(
        muter(base, "FROM core.client AS c", "FROM ref.segment AS c"),
        modele,
        "relation_non_declaree",
    )
    assert "racine" in e.detail
    refus(
        muter(base, "FROM core.client AS c", "FROM (SELECT 1) AS c", seulement="sql"),
        modele, "structure_invalide",
    )  # fmt: skip


def test_alias(base, modele):
    refus(muter(base, "ref.segment AS j1", "ref.segment AS c"), modele, "alias_invalide")
    refus(muter(base, "core.client AS c", "core.client"), modele, "alias_invalide")
    refus(muter(base, "j1.libelle", "zz.libelle"), modele, "alias_inconnu")


def test_colonnes(base, modele):
    refus(muter(base, "j1.libelle", "c.radical"), modele, "radical_interdit")
    refus(muter(base, "GROUP BY j1.libelle", "GROUP BY libelle"), modele, "colonne_non_qualifiee")
    refus(
        muter(base, "ORDER BY segment", "ORDER BY zzz", seulement="sql"),
        modele,
        "colonne_non_qualifiee",
    )


# --- jointures ----------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("ancien", "nouveau"),
    [
        ("j1.id_segment = c.id_segment", "j1.id_segment = c.code_agence"),  # clé non déclarée
        ("LEFT JOIN ref.segment", "JOIN ref.segment"),  # jointure interne
        ("LEFT JOIN ref.segment", "RIGHT JOIN ref.segment"),
        ("LEFT JOIN ref.segment", "LEFT OUTER JOIN ref.segment"),
        (
            "LEFT JOIN ref.segment AS j1 ON j1.id_segment = c.id_segment",
            "CROSS JOIN ref.segment AS j1",
        ),
        ("j1.id_segment = c.id_segment", "j1.id_segment > c.id_segment"),  # pas une égalité
        ("j1.id_segment = c.id_segment", "c.id_segment = j1.id_segment"),  # mal orientée
        ("j1.id_segment = c.id_segment", "j1.id_segment = 1"),  # côté droit inconnu
        ("j1.id_segment = c.id_segment", "j1.id_segment = %(p2)s"),  # pas de parent
    ],
)
def test_jointures_non_declarees(base, modele, ancien, nouveau):
    refus(muter(base, ancien, nouveau), modele, "jointure_non_declaree")


def test_restrictions_de_jointure(base, modele):
    refus(
        muter(base, "j2.code_produit = %(p0)s", "j2.date_souscription = %(p0)s"),
        modele, "jointure_non_declaree",
    )  # fmt: skip
    refus(
        muter(base, "j2.code_produit = %(p0)s", "j2.code_produit = c.age"),
        modele,
        "jointure_non_declaree",
    )
    refus(
        muter(base, "j2.code_produit = %(p0)s", "j2.code_produit > %(p0)s"),
        modele,
        "jointure_non_declaree",
    )
    refus(
        muter(base, "j2.code_produit = %(p0)s", "%(p0)s = j2.code_produit"),
        modele,
        "jointure_non_declaree",
    )


NE = "NOT EXISTS (SELECT 1 FROM core.client_score AS r1 WHERE "
FIN = "r1.date_calcul > j3.date_calcul)"
JOINTURE_DERNIER = NE + "r1.id_client = j3.id_client AND r1.code_modele = j3.code_modele AND " + FIN


@pytest.mark.parametrize(
    "remplacement",
    [
        "NOT j3.valeur = %(p1)s",  # pas un EXISTS
        "NOT EXISTS (SELECT 1 FROM core.client_score AS r1 JOIN ref.segment AS q "
        "ON q.id_segment = r1.id_client WHERE r1.id_client = j3.id_client AND " + FIN,  # jointure
        "NOT EXISTS (SELECT 1 FROM core.client_produit AS r1 WHERE " + FIN,  # autre relation
        NE + "r1.id_client = j3.id_client AND r1.date_calcul < j3.date_calcul)",  # comparaison LT
        NE + "r1.id_client = c.id_client AND " + FIN,  # mauvais alias
        NE + "r1.id_client = j3.code_modele AND " + FIN,  # colonnes différentes
        NE + "r1.id_client > j3.id_client AND " + FIN,  # GT sur une clé
        NE + "r1.valeur = j3.valeur AND " + FIN,  # colonne non déclarée
        NE + "r1.id_client = j3.id_client)",  # aucune comparaison de date
        "NOT EXISTS (SELECT 1 FROM core.client_score AS r1)",  # aucune condition
    ],
)
def test_dernier_calcul_hors_forme(base, modele, remplacement):
    c = muter(base, JOINTURE_DERNIER, remplacement)
    c = replace(c, relations=(*c.relations, "ref.segment"))
    refus(c, modele, "jointure_non_declaree")


def test_dernier_calcul_sans_alias_dans_la_sous_requete(base, modele):
    c = muter(base, "FROM core.client_score AS r1", "FROM core.client_score")
    refus(c, modele, "alias_invalide")


# --- rangs et groupes écartés -------------------------------------------------------------------
def test_les_rangs_ne_se_lisent_que_dans_les_groupes(base, modele):
    jointure = "JOIN securite.client_index AS x ON x.id_client = c.id_client"
    sql = base.sql.replace(" WHERE c.top_csm", f" {jointure} WHERE c.top_csm")
    refus(replace(base, sql=sql), modele, "relation_non_declaree")
    masques = base.masques_sql.replace(" WHERE c.top_csm", f" {jointure} WHERE c.top_csm")
    refus(replace(base, masques_sql=masques), modele, "jointure_non_declaree")


@pytest.mark.parametrize(
    ("ancien", "nouveau"),
    [
        ("JOIN securite.client_index AS x ON", "LEFT JOIN securite.client_index AS x ON"),
        ("x.id_client = c.id_client", "x.idx = c.id_client"),
        ("x.id_client = c.id_client", "x.id_client = c.age"),
        ("x.id_client = c.id_client", "x.id_client = c.id_client AND x.idx = %(p3)s"),
    ],
)
def test_jointure_des_rangs_invalide(base, modele, ancien, nouveau):
    refus(muter(base, ancien, nouveau, seulement="groupes_sql"), modele, "jointure_non_declaree")


def test_forme_des_groupes_et_des_ecartes(base, modele):
    en_comptage = base.groupes_sql.replace("array_agg(DISTINCT x.idx)", "COUNT(*)")
    refus(replace(base, groupes_sql=en_comptage), modele, "structure_invalide")
    sans_rangs = base.groupes_sql.replace(
        " JOIN securite.client_index AS x ON x.id_client = c.id_client", ""
    )
    sans_rangs = sans_rangs.replace("array_agg(DISTINCT x.idx)", "array_agg(DISTINCT c.id_client)")
    e = refus(replace(base, groupes_sql=sans_rangs), modele, "structure_invalide")
    assert "rangs absents" in e.detail
    refus(
        replace(base, masques_sql="SELECT COUNT(*) FROM core.client AS c"),
        modele,
        "structure_invalide",
    )
    refus(
        replace(base, masques_sql="SELECT 1 FROM (SELECT 1 FROM core.client AS c) AS e"),
        modele,
        "structure_invalide",
    )


def test_colonnes_du_resultat(base, modele):
    refus(replace(base, colonnes=("segment", "n")), modele, "structure_invalide")
    sans_alias = muter(
        base, "COUNT(DISTINCT c.id_client) AS n", "COUNT(DISTINCT c.id_client)", seulement="sql"
    )
    refus(sans_alias, modele, "structure_invalide")


# --- k-anonymat, agrégation, limite -------------------------------------------------------------
@pytest.mark.parametrize(
    "ancien_nouveau",
    [
        (" HAVING COUNT(DISTINCT c.id_client) >= %(p3)s", ""),
        ("COUNT(DISTINCT c.id_client) >= %(p3)s", "COUNT(DISTINCT c.id_client) > %(p3)s"),
        ("COUNT(DISTINCT c.id_client) >= %(p3)s", "COUNT(c.id_client) >= %(p3)s"),
        ("COUNT(DISTINCT c.id_client) >= %(p3)s", "COUNT(DISTINCT c.age) >= %(p3)s"),
        ("COUNT(DISTINCT c.id_client) >= %(p3)s", "COUNT(DISTINCT j1.libelle) >= %(p3)s"),
    ],
)
def test_le_seuil_de_k_anonymat_est_obligatoire(base, modele, ancien_nouveau):
    refus(muter(base, *ancien_nouveau, seulement="sql"), modele, "seuil_absent")


def test_un_seuil_ecrit_en_dur_est_refuse(base, modele):
    c = muter(base, "COUNT(DISTINCT c.id_client) >= %(p3)s", "COUNT(DISTINCT c.id_client) >= 15")
    refus(c, modele, "litteral_interdit")  # la valeur 15 n'est pas un littéral du modèle


def test_seuil_exact(base, modele):
    refus(replace(base, params={**base.params, "p3": 1}), modele, "seuil_invalide")
    refus(replace(base, params={**base.params, "p3": True}), modele, "seuil_invalide")
    refus(base, modele, "seuil_invalide", k=20)  # le k de la politique n'est jamais déduit du SQL


def test_les_groupes_et_les_ecartes_gardent_leur_seuil(base, modele):
    refus(muter(base, " HAVING COUNT(DISTINCT c.id_client) >= %(p3)s", "", seulement="groupes_sql"),
          modele, "seuil_absent")  # fmt: skip
    refus(muter(base, "< %(p3)s", ">= %(p3)s", seulement="masques_sql"), modele, "seuil_absent")


def test_aucune_ligne_individuelle(base, modele):
    refus(muter(base, "SELECT j1.libelle AS segment", "SELECT c.age AS segment", seulement="sql"),
          modele, "groupement_invalide")  # fmt: skip


@pytest.mark.parametrize(
    ("nouveau", "valeur"),
    [
        ("LIMIT 10", None),
        ("", None),
        ("LIMIT %(p4)s", 0),
        ("LIMIT %(p4)s", 5000),
        ("LIMIT %(p4)s", True),
    ],
)
def test_limite(base, modele, nouveau, valeur):
    c = muter(base, "LIMIT %(p4)s", nouveau, seulement="sql")
    if valeur is not None:
        c = replace(c, params={**c.params, "p4": valeur})
    refus(c, modele, "limite_invalide")


def test_plafond_de_lignes_configurable(base, modele):
    controler(base, modele, K, max_lignes=50)
    with pytest.raises(ControleRefuse) as e:
        controler(base, modele, K, max_lignes=10)
    assert e.value.code == "limite_invalide"


def test_message_du_refus():
    e = ControleRefuse("code", "détail")
    assert str(e) == "code: détail" and str(ControleRefuse("seul")) == "seul"
