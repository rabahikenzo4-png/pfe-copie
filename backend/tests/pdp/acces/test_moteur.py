"""Moteur du PDP par famille : chaque règle, chaque refus fail-closed, chaque cas limite."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from sga.pdp.acces import Demande, Mode, Moteur, Principal, Verdict

from .conftest import NOW, demande, principal

PASSE = NOW - timedelta(microseconds=1)


def violations(decision, colonne):
    return next(c.violations for c in decision.colonnes if c.colonne == colonne)


# --- Demandes mal formées : fail-closed ------------------------------------------------------
def test_famille_inconnue_refusee(moteur):
    d = moteur.decider(
        Demande(Principal("u", "ADM", "RH"), ("segment",), True, NOW, True, taille_groupe=40)
    )
    assert d.verdict is Verdict.REFUSE and d.violations == ("famille_inconnue",)
    assert d.mode("segment") is Mode.REFUSE


def test_aucune_colonne_refusee(moteur):
    d = moteur.decider(demande("DIR", ()))
    assert d.verdict is Verdict.REFUSE and d.violations == ("aucune_colonne",) and d.colonnes == ()


def test_colonne_inconnue_refusee_meme_avec_une_colonne_valide(moteur):
    d = moteur.decider(demande("DIR", ("segment", "mot_de_passe")))
    assert d.verdict is Verdict.REFUSE and d.violations == ("colonne_inconnue",)
    assert violations(d, "mot_de_passe") == ("colonne_inconnue",)
    assert violations(d, "segment") == () and d.mode("segment") is Mode.REFUSE


def test_demande_exige_un_fuseau_horaire_et_une_inference_explicite():
    with pytest.raises(ValueError, match="maintenant"):
        demande("DIR", ("segment",), maintenant=datetime(2026, 12, 18))
    with pytest.raises(TypeError, match="inference_ok"):
        demande("DIR", ("segment",), inference_ok=None)
    with pytest.raises(ValueError, match="valid_until"):
        principal("DIR", valid_until=datetime(2027, 1, 1))


# --- Décision accordée ------------------------------------------------------------
def test_direction_agregee_accordee(moteur):
    d = moteur.decider(demande("DIR", ("segment", "score_attrition", "debit_janv")))
    assert d.verdict is Verdict.ACCORDE and d.accordee and d.violations == ()
    assert [c.mode for c in d.colonnes] == [Mode.AGREGE] * 3


def test_decision_serialisable_pour_l_audit(moteur):
    d = moteur.decider(demande("DIR", ("segment",)))
    assert d.to_dict() == {
        "verdict": "ACCORDE", "version": "matrice-v1", "violations": [],
        "colonnes": [{"colonne": "segment", "mode": "AGREGE", "violations": []}],
    }  # fmt: skip


def test_une_colonne_refusee_refuse_la_demande_et_garde_les_autres_accordees(moteur):
    d = moteur.decider(demande("MKT", ("segment", "debit_janv")))
    assert d.verdict is Verdict.REFUSE and not d.accordee
    assert d.mode("segment") is Mode.AGREGE and d.mode("debit_janv") is Mode.REFUSE
    assert "rbac" in violations(d, "debit_janv")


# --- RBAC, MLS ------------------------------------------------------------
def test_rbac_refuse_les_flux_au_marketing_et_aux_produits(moteur):
    for famille in ("MKT", "PRD"):
        assert not moteur.decider(demande(famille, ("debit_janv",))).accordee


def test_aud_ne_voit_aucune_donnee_rbac_et_mls(moteur, catalogue):
    for c in catalogue.colonnes:
        d = moteur.decider(demande("AUD", (c.nom,)))
        assert not d.accordee
        assert {"rbac", "mls"} <= set(violations(d, c.nom))


def test_mls_seul_quand_la_matrice_depasse_l_habilitation(variante, catalogue):
    matrice = variante(lambda data: data["acces"]["MKT"].update(FLUX="CLAIR"))  # rang 4 > 3
    d = Moteur(matrice, catalogue).decider(
        demande("MKT", ("debit_janv",), agrege=False, finalite="pilotage")
    )
    assert violations(d, "debit_janv") == ("mls",) and not d.accordee


def test_agreger_ou_pseudonymiser_abaisse_le_rang_effectif(moteur):
    # FLUX (rang 4) : DIR, habilitation 4, l'obtient agrégé (rang effectif 3) comme en clair (4)
    assert moteur.decider(demande("DIR", ("debit_janv",))).accordee
    # identifiant (hors rang) pseudonymisé pour DAT
    d = moteur.decider(demande("DAT", ("radical",), agrege=False, finalite="etude"))
    assert d.accordee and d.mode("radical") is Mode.PSEUDONYMISE


# --- Mode agrégé ------------------------------------------------------------
def test_mode_agrege_exige_une_requete_agregee(moteur):
    d = moteur.decider(
        demande("DIR", ("segment", "score_attrition"), agrege=False, finalite="pilotage")
    )
    assert not d.accordee
    assert violations(d, "segment") == ("agregat",)


def test_dat_en_detail_clair_sans_agregat(moteur):
    d = moteur.decider(
        demande("DAT", ("segment", "debit_janv", "age"), agrege=False, finalite="etude")
    )
    assert d.accordee
    assert [c.mode for c in d.colonnes] == [Mode.CLAIR, Mode.CLAIR, Mode.GENERALISE]


# --- ABAC : portée par produit ------------------------------------------------------------
def test_prd_ne_voit_que_le_score_de_son_produit(moteur):
    assert moteur.decider(demande("PRD", ("score_appetence_epargne",))).accordee
    d = moteur.decider(demande("PRD", ("score_appetence_ppi",)))
    assert not d.accordee and violations(d, "score_appetence_ppi") == ("portee",)


def test_prd_voit_tous_les_produits_et_le_score_d_attrition(moteur):
    assert moteur.decider(demande("PRD", ("top_credit_ppi", "pack", "score_attrition"))).accordee


def test_changer_de_poste_change_la_portee(moteur):
    assert moteur.decider(demande("PRD", ("score_appetence_ppi",), produit="ppi")).accordee
    assert not moteur.decider(demande("PRD", ("score_appetence_epargne",), produit="ppi")).accordee


def test_prd_sans_produit_ou_avec_produit_inconnu_ne_voit_aucun_score_par_produit(moteur):
    for produit in (None, "crypto"):
        d = moteur.decider(demande("PRD", ("score_appetence_epargne",), produit=produit))
        assert violations(d, "score_appetence_epargne") == ("portee",)


def test_portee_sur_une_colonne_sans_produit_ne_compare_pas_none_a_none(variante, catalogue):
    matrice = variante(
        lambda data: data["acces"]["PRD"].update(
            SCORE_ATTRITION={"mode": "AGREGE", "portee": "produit_du_poste"}
        )
    )
    d = Moteur(matrice, catalogue).decider(demande("PRD", ("score_attrition",), produit=None))
    assert violations(d, "score_attrition") == ("portee",)


# --- Export ------------------------------------------------------------
def export(colonnes, famille="MKT", **kw):
    base = {"agrege": False, "export": True, "finalite": "campagne", "limite": 100,
            "taille_groupe": None}  # fmt: skip
    base.update(kw)
    return demande(famille, colonnes, **base)


def test_export_de_ciblage_marketing(moteur):
    colonnes = ("radical", "age", "wilaya", "score_attrition", "score_appetence_ppi")
    d = moteur.decider(export(colonnes))
    assert d.accordee
    assert {c.mode for c in d.colonnes} == {Mode.EXPORT_FINALISE}


def test_export_refuse_une_colonne_non_exportable(moteur):
    d = moteur.decider(export(("radical", "top_epargne")))  # PRODUITS : agrégat seul pour MKT
    assert not d.accordee
    assert violations(d, "top_epargne") == ("export",) and violations(d, "radical") == ()


def test_identifiant_jamais_affiche_hors_export(moteur):
    d = moteur.decider(demande("MKT", ("radical",), agrege=False, finalite="campagne"))
    assert not d.accordee and violations(d, "radical") == ("export",)


def test_export_exige_la_finalite_campagne(moteur):
    d = moteur.decider(export(("radical",), finalite="pilotage"))
    assert not d.accordee and d.violations == ("finalite",)
    assert not moteur.decider(export(("radical",), finalite=None)).accordee


def test_export_plafonne(moteur):
    for limite, accorde in ((None, False), (0, False), (1, True), (5000, True), (5001, False)):
        assert moteur.decider(export(("radical",), limite=limite)).accordee is accorde, limite
    d = moteur.decider(export(("radical",), limite=5001))
    assert d.violations == ("plafond_export",)


def test_un_export_n_est_pas_agrege(moteur):
    d = moteur.decider(export(("radical",), agrege=True))
    assert not d.accordee and d.violations == ("export",)


def test_aucune_autre_famille_n_exporte(moteur):
    for famille in ("DIR", "PRD", "DAT", "AUD"):
        d = moteur.decider(export(("segment",), famille=famille))
        assert not d.accordee, famille
        assert "finalite" in d.violations  # campagne n'est pas autorisée à cette famille


def test_dat_n_exporte_rien_meme_avec_la_finalite_campagne(variante, catalogue):
    def modif(data):
        data["familles"]["DAT"]["finalites"] = ["etude", "campagne"]

    d = Moteur(variante(modif), catalogue).decider(export(("segment",), famille="DAT"))
    assert not d.accordee and violations(d, "segment") == ("export",)  # la matrice ne l'ouvre pas


# --- UCON ------------------------------------------------------------
@pytest.mark.parametrize(
    ("fin", "accorde"),
    [(None, True), (NOW + timedelta(days=30), True), (NOW, True), (PASSE, False)],
    ids=["cdi", "cdd_en_cours", "borne_incluse", "expire"],
)
def test_ucon_fin_de_contrat(moteur, fin, accorde):
    d = moteur.decider(demande("DIR", ("segment",), fin=fin))
    assert d.accordee is accorde
    assert d.violations == (() if accorde else ("ucon",))


# --- Anti-inférence ------------------------------------------------------------
def test_inference_detectee_refuse_tout(moteur):
    d = moteur.decider(demande("DIR", ("segment", "age"), inference_ok=False))
    assert d.violations == ("inference",) and all(c.mode is Mode.REFUSE for c in d.colonnes)


# --- k-anonymat ------------------------------------------------------------
@pytest.mark.parametrize(
    ("taille", "accorde"), [(None, False), (0, False), (14, False), (15, True), (10_000, True)]
)
def test_k_anonymat_sur_les_clients_distincts(moteur, taille, accorde):
    d = moteur.decider(demande("DIR", ("segment",), taille_groupe=taille))
    assert d.accordee is accorde
    assert d.violations == (() if accorde else ("k_anonymat",))


def test_k_anonymat_s_applique_aux_classes_generalisees(moteur):
    detail = {"agrege": False, "finalite": "etude"}
    d = moteur.decider(demande("DAT", ("age",), taille_groupe=14, **detail))
    assert d.violations == ("k_anonymat",)
    assert moteur.decider(demande("DAT", ("age",), taille_groupe=15, **detail)).accordee


def test_k_n_est_pas_exige_pour_le_clair_le_pseudonyme_ni_l_export(moteur):
    detail = demande(
        "DAT", ("segment", "radical"), agrege=False, finalite="etude", taille_groupe=None
    )
    assert moteur.decider(detail).accordee
    assert moteur.decider(export(("radical", "score_attrition"), taille_groupe=3)).accordee


# --- Finalité ------------------------------------------------------------
def test_acces_nominatif_exige_une_finalite_autorisee(moteur):
    colonnes = ("segment",)
    base = {"agrege": False}
    assert not moteur.decider(demande("DAT", colonnes, finalite=None, **base)).accordee
    assert not moteur.decider(demande("DAT", colonnes, finalite="pilotage", **base)).accordee
    assert not moteur.decider(demande("DAT", colonnes, finalite="inconnue", **base)).accordee
    assert moteur.decider(demande("DAT", colonnes, finalite="etude", **base)).accordee


def test_requete_agregee_sans_finalite_mais_une_finalite_donnee_doit_etre_valide(moteur):
    assert moteur.decider(demande("DIR", ("segment",), finalite=None)).accordee
    assert moteur.decider(demande("DIR", ("segment",), finalite="pilotage")).accordee
    d = moteur.decider(demande("DIR", ("segment",), finalite="campagne"))
    assert d.violations == ("finalite",)


# --- Violation globale : plus rien n'est accordé ---------------------------------------------
def test_une_violation_globale_refuse_aussi_les_colonnes_valides(moteur):
    d = moteur.decider(demande("DIR", ("segment", "score_attrition"), taille_groupe=3))
    assert [c.mode for c in d.colonnes] == [Mode.REFUSE, Mode.REFUSE]
    assert all(c.violations == () for c in d.colonnes)  # les colonnes sont valides seules


def test_les_violations_se_cumulent(moteur):
    d = moteur.decider(
        demande("DIR", ("segment",), taille_groupe=3, inference_ok=False, fin=PASSE)
    )
    assert d.violations == ("ucon", "inference", "k_anonymat")


def test_la_decision_ne_depend_pas_de_la_valeur_de_taille_quand_elle_est_inutile(moteur):
    base = demande("DAT", ("segment",), agrege=False, finalite="etude")
    sans_taille = moteur.decider(replace(base, taille_groupe=None))
    assert sans_taille == moteur.decider(replace(base, taille_groupe=1))


def test_horloge_utc_et_fuseaux_equivalents(moteur):
    fin_locale = datetime(2026, 12, 18, 13, 0, tzinfo=timezone(timedelta(hours=1)))  # = NOW (UTC)
    assert moteur.decider(demande("DIR", ("segment",), fin=fin_locale)).accordee
    avant = fin_locale - timedelta(seconds=1)
    assert not moteur.decider(demande("DIR", ("segment",), fin=avant)).accordee
