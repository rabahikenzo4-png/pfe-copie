"""Validation de la requête du LLM (P6.3) : rien n'est cru, tout est connu, visible et cohérent."""

from dataclasses import replace

import pytest

from sga.semantique.validation import Indicateur, Rejet, valider


def req(**kw):
    return {"outil": "donnees", **kw}


def ok(contexte, modele, famille="DIR", **kw):
    return valider(req(**kw), contexte(famille), modele)


_AUCUN = object()


def motif(contexte, modele, famille="DIR", brut=_AUCUN, **kw):
    with pytest.raises(Rejet) as e:
        valider(req(**kw) if brut is _AUCUN else brut, contexte(famille), modele)
    return e.value.motif


# --- requêtes acceptées -----------------------------------------------------------------------
def test_requete_complete_acceptee(contexte, modele):
    r = ok(
        contexte, modele,
        indicateurs=[{"nom": "taux_detention", "produit": "epargne"}, {"nom": "nb_clients"}],
        dimensions=["wilaya", "segment"],
        filtres=[{"champ": "score_attrition", "op": ">", "valeur": 0.7}],
        tri={"champ": "taux_detention_epargne", "sens": "desc"}, limite=20, graphique="barres",
    )  # fmt: skip
    assert [i.cle for i in r.indicateurs] == ["taux_detention_epargne", "nb_clients"]
    assert r.dimensions == ("wilaya", "segment") and r.limite == 20 and r.graphique == "barres"
    assert r.tri == ("taux_detention_epargne", "desc") and r.equivalences == ()
    assert "top_epargne" in r.colonnes_catalogue(modele) and "wilaya" in r.colonnes_catalogue(
        modele
    )
    assert ("detention", "epargne") in r.champs(modele)


def test_valeurs_par_defaut(contexte, modele):
    r = ok(contexte, modele, indicateurs=[{"nom": "nb_clients"}], dimensions=["segment"])
    assert (r.limite, r.graphique, r.tri) == (50, "tableau", None)
    assert Indicateur("nb_clients").cle == "nb_clients"


def test_la_requete_compte_ses_colonnes_une_seule_fois(contexte, modele):
    r = ok(contexte, modele, indicateurs=[{"nom": "nb_clients"}], dimensions=["wilaya"],
           filtres=[{"champ": "wilaya", "op": "=", "valeur": "Alger"}])  # fmt: skip
    assert r.colonnes_catalogue(modele).count("wilaya") == 1


def test_equivalence_age_vers_tranche_age_pour_dat(contexte, modele):
    r = ok(contexte, modele, "DAT", indicateurs=[{"nom": "nb_clients"}], dimensions=["age"])
    assert r.dimensions == ("tranche_age",)
    assert [(e.de, e.vers) for e in r.equivalences] == [("age", "tranche_age")]


def test_mouvements_par_mois(contexte, modele):
    r = ok(contexte, modele, indicateurs=[{"nom": "debit_moyen"}, {"nom": "nb_clients"}],
           dimensions=["mois"])  # fmt: skip
    assert r.dimensions == ("mois",)


# --- orientation et forme -----------------------------------------------------------------------
@pytest.mark.parametrize(
    "brut",
    [
        None,
        [],
        "x",
        {},
        {"outil": "sql"},
        {"outil": "donnees", "x": 1},
        {"outil": "donnees", "limite": 0},
    ],
)
def test_requete_invalide(contexte, modele, brut):
    assert motif(contexte, modele, brut=brut) == "requete_invalide"


def test_hors_perimetre_et_document(contexte, modele):
    assert motif(contexte, modele, outil="hors_perimetre", brut={"outil": "hors_perimetre"}) == (
        "hors_perimetre"
    )
    assert motif(contexte, modele, brut={"outil": "document", "question_documentaire": "x"}) == (
        "document_indisponible"
    )


def test_question_documentaire_extraite_du_schema():
    from sga.semantique.validation import question_documentaire

    assert question_documentaire({"outil": "document", "question_documentaire": " Quoi ? "}) == (
        "Quoi ?"
    )
    assert question_documentaire({"outil": "document"}) is None  # pas de question
    assert question_documentaire({"outil": "document", "question_documentaire": "  "}) is None
    assert question_documentaire({"outil": "donnees", "question_documentaire": "x"}) is None
    assert question_documentaire({"outil": "document", "extra": 1}) is None  # hors schéma
    assert question_documentaire("pas un objet") is None


# --- indicateurs --------------------------------------------------------------------------------
def test_indicateur_requis(contexte, modele):
    assert motif(contexte, modele, dimensions=["wilaya"]) == "indicateur_requis"


def test_indicateur_inconnu_ou_hors_profil(contexte, modele):
    assert motif(contexte, modele, indicateurs=[{"nom": "chiffre_affaires"}]) == (
        "indicateur_inconnu"
    )
    cas = {"indicateurs": [{"nom": "debit_moyen"}], "dimensions": ["mois"]}
    assert motif(contexte, modele, "MKT", **cas) == "indicateur_inconnu"
    assert motif(contexte, modele, "AUD", **cas) == "indicateur_inconnu"


def test_produit_invalide(contexte, modele):
    for ind in (
        {"nom": "taux_detention"},  # produit manquant
        {"nom": "taux_detention", "produit": "inconnu"},
        {"nom": "nb_clients", "produit": "epargne"},  # produit sur un indicateur non paramétré
    ):
        assert motif(contexte, modele, indicateurs=[ind], dimensions=["segment"]) == (
            "produit_invalide"
        )


def test_un_chef_de_produit_ne_sort_pas_de_son_produit(contexte, modele):
    cas = {"dimensions": ["segment"]}
    assert (
        motif(
            contexte,
            modele,
            "PRD",
            indicateurs=[{"nom": "score_appetence_moyen", "produit": "carte"}],
            **cas,
        )
        == "produit_invalide"
    )
    ok(
        contexte,
        modele,
        "PRD",
        indicateurs=[{"nom": "score_appetence_moyen", "produit": "epargne"}],
        **cas,
    )


def test_indicateur_en_double(contexte, modele):
    ind = {"nom": "taux_detention", "produit": "carte"}
    assert motif(contexte, modele, indicateurs=[ind, ind], dimensions=["segment"]) == (
        "requete_invalide"
    )
    # deux produits différents : permis
    ok(contexte, modele, indicateurs=[ind, {"nom": "taux_detention", "produit": "ppi"}],
       dimensions=["segment"])  # fmt: skip


# --- dimensions ---------------------------------------------------------------------------------
def test_dimension_inconnue_ou_hors_profil(contexte, modele):
    ind = [{"nom": "nb_clients"}]
    assert motif(contexte, modele, indicateurs=ind, dimensions=["couleur"]) == (
        "dimension_inconnue"
    )
    assert motif(contexte, modele, "DAT", indicateurs=ind, dimensions=["wilaya"]) == (
        "dimension_inconnue"
    )


def test_dimension_en_double_par_equivalence(contexte, modele):
    ind = [{"nom": "nb_clients"}]
    assert motif(contexte, modele, "DAT", indicateurs=ind, dimensions=["age", "tranche_age"]) == (
        "requete_invalide"
    )


# --- filtres ------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "filtre",
    [
        {"champ": "wilaya", "op": "=", "valeur": "Alger"},
        {"champ": "wilaya", "op": "dans", "valeur": ["Alger", "Oran"]},
        {"champ": "age", "op": ">=", "valeur": 30},
        {"champ": "age", "op": "dans", "valeur": [30, 31]},
        {"champ": "score_attrition", "op": "<", "valeur": 0.4},
        {"champ": "score_attrition", "op": "<=", "valeur": 1},
        {"champ": "top_csm", "op": "=", "valeur": True},
        {"champ": "detient_epargne", "op": "!=", "valeur": False},
    ],
)
def test_filtres_valides(contexte, modele, filtre):
    r = ok(contexte, modele, indicateurs=[{"nom": "nb_clients"}], dimensions=["segment"],
           filtres=[filtre])  # fmt: skip
    assert r.filtres[0].nom == filtre["champ"] and r.filtres[0].valeur == filtre["valeur"]


@pytest.mark.parametrize(
    "filtre",
    [
        {"champ": "wilaya", "op": ">", "valeur": "Alger"},  # opérateur d'ordre sur du texte
        {"champ": "wilaya", "op": "=", "valeur": 12},
        {"champ": "wilaya", "op": "dans", "valeur": "Alger"},  # pas une liste
        {"champ": "wilaya", "op": "dans", "valeur": [1, 2]},
        {"champ": "age", "op": "=", "valeur": 30.5},  # entier attendu
        {"champ": "age", "op": "=", "valeur": True},  # un booléen n'est pas un nombre
        {"champ": "age", "op": "dans", "valeur": ["30"]},
        {"champ": "score_attrition", "op": "dans", "valeur": [0.1]},  # `dans` interdit en décimal
        {"champ": "score_attrition", "op": "=", "valeur": "haut"},
        {"champ": "top_csm", "op": ">", "valeur": True},
        {"champ": "top_csm", "op": "=", "valeur": 1},
    ],
)
def test_filtres_invalides(contexte, modele, filtre):
    assert motif(contexte, modele, indicateurs=[{"nom": "nb_clients"}], dimensions=["segment"],
                 filtres=[filtre]) == "filtre_invalide"  # fmt: skip


def test_liste_vide_refusee(contexte, modele):
    f = {"champ": "wilaya", "op": "dans", "valeur": []}
    assert motif(contexte, modele, indicateurs=[{"nom": "nb_clients"}], dimensions=["segment"],
                 filtres=[f]) == "filtre_invalide"  # fmt: skip


def test_filtre_inconnu_ou_hors_profil(contexte, modele):
    ind = [{"nom": "nb_clients"}]
    f = {"champ": "revenu", "op": "=", "valeur": 1}
    assert motif(contexte, modele, indicateurs=ind, dimensions=["segment"], filtres=[f]) == (
        "filtre_inconnu"
    )
    f = {"champ": "wilaya", "op": "=", "valeur": "Alger"}
    assert motif(contexte, modele, "DAT", indicateurs=ind, dimensions=["segment"], filtres=[f]) == (
        "filtre_inconnu"
    )


# --- tri, axe, grain ------------------------------------------------------------------------------
def test_tri_hors_requete(contexte, modele):
    assert motif(contexte, modele, indicateurs=[{"nom": "nb_clients"}], dimensions=["segment"],
                 tri={"champ": "wilaya", "sens": "asc"}) == "tri_invalide"  # fmt: skip
    ok(contexte, modele, indicateurs=[{"nom": "nb_clients"}], dimensions=["segment"],
       tri={"champ": "segment", "sens": "asc"})  # fmt: skip


def test_axe_requis_sans_colonne_du_catalogue(contexte, modele):
    assert motif(contexte, modele, indicateurs=[{"nom": "nb_clients"}]) == "axe_requis"


def test_grain_mouvements_avec_indicateur_par_client_refuse(contexte, modele):
    assert motif(contexte, modele, indicateurs=[{"nom": "debit_moyen"}, {"nom": "part_actifs"}],
                 dimensions=["mois"]) == "grains_incompatibles"  # fmt: skip
    assert motif(contexte, modele, indicateurs=[{"nom": "debit_moyen"}, {"nom": "part_actifs"}],
                 dimensions=["segment"]) == "grains_incompatibles"  # fmt: skip


def test_deux_tables_fines_non_restreintes_refusees(contexte, modele):
    """Le modèle réel n'en a qu'une ; on lève la restriction des scores pour atteindre la règle."""
    champs = dict(modele.champs)
    champs["score_attrition"] = replace(champs["score_attrition"], restriction=None)
    variante = replace(modele, champs=champs)
    brut = req(indicateurs=[{"nom": "debit_moyen"}, {"nom": "score_attrition_moyen"}],
               dimensions=["mois"])  # fmt: skip
    with pytest.raises(Rejet) as e:
        valider(brut, contexte("DIR"), variante)
    assert e.value.motif == "grains_incompatibles"
    assert "multiplierait" in e.value.explication


def test_rejet_est_une_exception_lisible():
    r = Rejet("m", "phrase")
    assert (r.motif, r.explication) == ("m", "phrase") and str(r) == "m : phrase"
