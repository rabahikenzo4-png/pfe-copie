"""Compilateur SQL (P6.4) : texte, paramètres liés, jointures, garde-fous. Sans base de données."""

import re
from dataclasses import replace

import pytest

from sga.pdp.acces import Mode
from sga.semantique.compilateur import COLONNE_EFFECTIF, ErreurCompilation, compiler
from sga.semantique.validation import valider

K = 15


def compiler_requete(contexte, modele, famille="DIR", k=K, modes=None, chemin=None, **req):
    validee = valider({"outil": "donnees", **req}, contexte(famille), modele)
    return compiler(validee, modele, k, modes=modes, chemin=chemin)


def nb_par(dimension="segment", **extra):
    return {"indicateurs": [{"nom": "nb_clients"}], "dimensions": [dimension], **extra}


# --- structure du SQL ------------------------------------------------------------------------
def test_requete_simple(contexte, modele):
    c = compiler_requete(contexte, modele, **nb_par())
    assert c.sql == (
        "SELECT j1.libelle AS segment, COUNT(DISTINCT c.id_client) AS nb_clients, "
        "COUNT(DISTINCT c.id_client) AS n FROM core.client AS c "
        "LEFT JOIN ref.segment AS j1 ON j1.id_segment = c.id_segment "
        "GROUP BY j1.libelle HAVING COUNT(DISTINCT c.id_client) >= %(p0)s "
        "ORDER BY segment LIMIT %(p1)s"
    )
    assert c.params == {"p0": K, "p1": 50}
    assert c.colonnes == ("segment", "nb_clients", COLONNE_EFFECTIF)
    assert c.relations == ("core.client", "ref.segment", "securite.client_index")


def test_aucune_valeur_n_est_concatenee(contexte, modele):
    """Toute valeur venue de la question est un paramètre lié, jamais du texte SQL."""
    piege = "x'; DROP TABLE core.client; --"
    c = compiler_requete(
        contexte, modele, **nb_par(filtres=[{"champ": "wilaya", "op": "=", "valeur": piege}])
    )
    for texte in (c.sql, c.groupes_sql, c.masques_sql):
        assert piege not in texte and "DROP" not in texte
    assert piege in c.params.values()


def test_aucun_min_max_dans_le_sql_compile(contexte, modele):
    c = compiler_requete(
        contexte, modele,
        indicateurs=[
            {"nom": "score_attrition_moyen"},
            {"nom": "score_appetence_moyen", "produit": "ppi"},
        ],
        dimensions=["segment"],
    )  # fmt: skip
    for texte in (c.sql, c.groupes_sql, c.masques_sql):
        assert not re.search(r"\b(MIN|MAX)\s*\(", texte.upper())


def test_le_seuil_k_est_un_parametre_dans_les_trois_textes(contexte, modele):
    c = compiler_requete(contexte, modele, k=7, **nb_par())
    assert c.params["p0"] == 7
    assert ">= %(p0)s" in c.sql and ">= %(p0)s" in c.groupes_sql and "< %(p0)s" in c.masques_sql


def test_groupes_et_masques_partagent_les_jointures_filtres_et_groupes(contexte, modele):
    c = compiler_requete(
        contexte, modele,
        **nb_par(filtres=[{"champ": "top_csm", "op": "=", "valeur": False}]),
    )  # fmt: skip
    coeur = "FROM core.client AS c LEFT JOIN ref.segment AS j1 ON j1.id_segment = c.id_segment"
    for texte in (c.sql, c.groupes_sql, c.masques_sql):
        assert coeur in texte and "WHERE c.top_csm = %(p0)s" in texte
        assert "GROUP BY j1.libelle" in texte
    assert "JOIN securite.client_index AS x ON x.id_client = c.id_client" in c.groupes_sql
    assert c.groupes_sql.startswith("SELECT array_agg(DISTINCT x.idx)")
    assert c.masques_sql.startswith("SELECT COUNT(*) FROM (SELECT 1 FROM")


def test_sans_axe_pas_de_group_by_ni_tri_par_axe(contexte, modele):
    c = compiler_requete(
        contexte, modele,
        indicateurs=[{"nom": "nb_clients"}],
        filtres=[{"champ": "wilaya", "op": "=", "valeur": "Alger"}],
    )  # fmt: skip
    assert "GROUP BY" not in c.sql and "ORDER BY n DESC" in c.sql


# --- jointures et restrictions -----------------------------------------------------------------
def test_la_restriction_est_dans_le_on_et_pas_dans_le_where(contexte, modele):
    c = compiler_requete(
        contexte, modele,
        indicateurs=[{"nom": "taux_detention", "produit": "epargne"}], dimensions=["segment"],
    )  # fmt: skip
    assert "LEFT JOIN core.client_produit AS j2 ON j2.id_client = c.id_client AND " in c.sql
    assert "j2.code_produit = %(p0)s" in c.sql and "WHERE" not in c.sql
    assert c.params["p0"] == "epargne"
    assert (
        "AVG(CASE WHEN (j2.id_client IS NOT NULL) THEN 1.0 ELSE 0.0 END) AS taux_detention_epargne"
        in c.sql
    )


def test_deux_produits_deux_alias_un_meme_produit_un_seul(contexte, modele):
    c = compiler_requete(
        contexte, modele,
        indicateurs=[
            {"nom": "taux_detention", "produit": "epargne"},
            {"nom": "nb_detenteurs", "produit": "epargne"},
            {"nom": "taux_detention", "produit": "carte"},
        ],
        dimensions=["segment"],
        filtres=[{"champ": "detient_carte", "op": "=", "valeur": True}],
    )  # fmt: skip
    assert c.sql.count("LEFT JOIN core.client_produit") == 2
    assert (
        list(c.params.values()).count("carte") == 1
        and list(c.params.values()).count("epargne") == 1
    )


def test_dernier_calcul_sans_max(contexte, modele):
    c = compiler_requete(
        contexte, modele, indicateurs=[{"nom": "score_attrition_moyen"}], dimensions=["segment"]
    )  # fmt: skip
    assert "j2.code_modele = %(p0)s" in c.sql and c.params["p0"] == "attrition"
    assert (
        "NOT EXISTS (SELECT 1 FROM core.client_score AS r1 WHERE r1.id_client = j2.id_client "
        "AND r1.code_modele = j2.code_modele AND r1.date_calcul > j2.date_calcul)"
    ) in c.sql


def test_modele_de_score_du_produit(contexte, modele):
    c = compiler_requete(
        contexte, modele,
        indicateurs=[{"nom": "score_appetence_moyen", "produit": "ppi"}], dimensions=["segment"],
    )  # fmt: skip
    assert "app_ppi" in c.params.values()


def test_deux_modeles_de_score_deux_sous_requetes(contexte, modele):
    c = compiler_requete(
        contexte, modele,
        indicateurs=[
            {"nom": "score_attrition_moyen"},
            {"nom": "score_appetence_moyen", "produit": "ppi"},
        ],
        dimensions=["segment"],
    )  # fmt: skip
    assert c.sql.count("NOT EXISTS") == 2 and "r1." in c.sql and "r2." in c.sql


def test_mouvements_sans_restriction(contexte, modele):
    c = compiler_requete(
        contexte, modele,
        indicateurs=[{"nom": "debit_moyen"}], dimensions=["mois"],
    )  # fmt: skip
    assert "LEFT JOIN core.mouvement_mensuel AS j1 ON j1.id_client = c.id_client " in c.sql
    assert "NOT EXISTS" not in c.sql and "to_char(j1.mois, 'YYYY-MM') AS mois" in c.sql
    assert "AVG(j1.debit_montant) AS debit_moyen" in c.sql


def test_expression_generalisee_et_alias_non_ambigu(contexte, modele):
    c = compiler_requete(contexte, modele, "DAT", **nb_par("age"))
    assert "AS tranche_age" in c.sql and "GROUP BY (((c.age / 10) * 10)::text" in c.sql


# --- filtres ----------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("op", "attendu"),
    [("=", "="), ("!=", "<>"), (">", ">"), (">=", ">="), ("<", "<"), ("<=", "<=")],
)
def test_operateurs(contexte, modele, op, attendu):
    c = compiler_requete(
        contexte, modele, **nb_par(filtres=[{"champ": "age", "op": op, "valeur": 40}])
    )
    assert f"WHERE c.age {attendu} %(p0)s" in c.sql and c.params["p0"] == 40


def test_filtre_dans_une_liste(contexte, modele):
    c = compiler_requete(
        contexte, modele,
        **nb_par(filtres=[{"champ": "wilaya", "op": "dans", "valeur": ["Alger", "Oran", "Blida"]}]),
    )  # fmt: skip
    assert "j2.libelle IN (%(p0)s, %(p1)s, %(p2)s)" in c.sql
    assert [c.params[f"p{i}"] for i in range(3)] == ["Alger", "Oran", "Blida"]


def test_plusieurs_filtres_sont_combines_par_and(contexte, modele):
    c = compiler_requete(
        contexte, modele,
        **nb_par(filtres=[{"champ": "age", "op": ">", "valeur": 30},
                          {"champ": "top_csm", "op": "=", "valeur": True}]),
    )  # fmt: skip
    assert "WHERE c.age > %(p0)s AND c.top_csm = %(p1)s" in c.sql


# --- tri, limite ------------------------------------------------------------------------------
def test_tri_explicite_puis_axes(contexte, modele):
    c = compiler_requete(
        contexte, modele,
        indicateurs=[{"nom": "nb_clients"}], dimensions=["segment", "wilaya"],
        tri={"champ": "nb_clients", "sens": "desc"}, limite=7,
    )  # fmt: skip
    assert "ORDER BY nb_clients DESC, segment, wilaya LIMIT %(p1)s" in c.sql
    assert c.params["p1"] == 7


def test_tri_sur_un_axe_n_est_pas_repete(contexte, modele):
    c = compiler_requete(contexte, modele, **nb_par(tri={"champ": "segment", "sens": "asc"}))
    assert "ORDER BY segment ASC LIMIT" in c.sql


# --- chemins ----------------------------------------------------------------------------------
def test_le_chemin_peut_venir_de_neo4j(contexte, modele):
    appels = []

    def chemin(cible):
        appels.append(cible)
        return modele.chemin(cible)

    compiler_requete(contexte, modele, chemin=chemin, **nb_par())
    assert appels == ["segment"]


def test_aucun_chemin_refuse(contexte, modele):
    def chemin(cible):
        raise ValueError(f"aucun chemin de jointure vers {cible!r}")

    with pytest.raises(ErreurCompilation) as e:
        compiler_requete(contexte, modele, chemin=chemin, **nb_par())
    assert e.value.motif == "chemin_introuvable"


def test_chemin_a_plusieurs_etapes_reutilise_les_tables_intermediaires(contexte, modele):
    """Aucune jointure réelle n'a deux étapes : on en fabrique une (agence -> wilaya)."""
    from sga.semantique.modele import Jointure

    agence = next(j for j in modele.jointures if j.vers == "agence")
    wilaya_via_agence = Jointure("agence", "wilaya", "code_wilaya", "code_wilaya", "N-1")

    def chemin(cible):
        return {"agence": (agence,), "wilaya": (agence, wilaya_via_agence)}[cible]

    c = compiler_requete(
        contexte, modele, chemin=chemin,
        indicateurs=[{"nom": "nb_clients"}], dimensions=["agence", "wilaya"],
    )  # fmt: skip
    assert c.sql.count("LEFT JOIN ref.agence") == 1  # l'étape commune n'est jointe qu'une fois
    assert "LEFT JOIN ref.wilaya AS j2 ON j2.code_wilaya = j1.code_wilaya" in c.sql


# --- modes accordés et refus ------------------------------------------------------------------
def test_modes_absents_ou_refuses(contexte, modele):
    req = nb_par()
    with pytest.raises(ErreurCompilation) as e:
        compiler_requete(contexte, modele, modes={}, **req)
    assert e.value.motif == "mode_absent"
    with pytest.raises(ErreurCompilation) as e:
        compiler_requete(contexte, modele, modes={"segment": Mode.REFUSE}, **req)
    assert e.value.motif == "mode_absent"


def test_forme_exacte_sur_colonne_generalisee_refusee(contexte, modele):
    with pytest.raises(ErreurCompilation) as e:
        compiler_requete(contexte, modele, modes={"segment": Mode.GENERALISE}, **nb_par())
    assert e.value.motif == "mode_incompatible"


def test_forme_generalisee_sur_colonne_generalisee_acceptee(contexte, modele):
    c = compiler_requete(contexte, modele, "DAT", modes={"age": Mode.GENERALISE}, **nb_par("age"))
    assert "tranche_age" in c.colonnes


def test_modes_complets_acceptes(contexte, modele):
    compiler_requete(contexte, modele, modes={"segment": Mode.AGREGE}, **nb_par())


def test_k_invalide(contexte, modele):
    with pytest.raises(ErreurCompilation) as e:
        compiler_requete(contexte, modele, k=0, **nb_par())
    assert e.value.motif == "k_invalide"


def test_formule_avec_champ_non_declare(contexte, modele):
    mauvais = replace(
        modele.indicateurs["score_attrition_moyen"], formule="AVG({score_attrition}) + {age}"
    )
    variante = replace(modele, indicateurs={**modele.indicateurs, mauvais.nom: mauvais})
    validee = valider(
        {"outil": "donnees", "indicateurs": [{"nom": mauvais.nom}], "dimensions": ["segment"]},
        contexte("DIR"), modele,
    )  # fmt: skip
    with pytest.raises(ErreurCompilation) as e:
        compiler(validee, variante, K)
    assert e.value.motif == "formule_invalide"
