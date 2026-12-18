"""Actions de gestion et séparation des tâches dynamique (S1, S2)."""

from datetime import datetime, timedelta

import pytest

from sga.pdp.acces import ACTIONS, decider_action

from .conftest import FAMILLES, NOW, principal

PASSE = NOW - timedelta(microseconds=1)


def decide(famille, action, **kw):
    fin = kw.pop("fin", None)
    return decider_action(principal(famille, valid_until=fin), action, NOW, **kw)


@pytest.mark.parametrize("action", sorted(ACTIONS))
@pytest.mark.parametrize("famille", FAMILLES)
def test_chaque_action_est_reservee_a_sa_famille(famille, action):
    d = decide(famille, action, cible="u-autre", demandeur="u-autre")
    assert d.autorisee is (famille in ACTIONS[action].familles)
    assert d.action == action
    assert d.violations == (() if d.autorisee else ("famille",))


# --- S1 : on n'agit pas sur son propre compte ------------------------------------------------
@pytest.mark.parametrize("action", ["comptes.revoquer", "revue.decider"])
def test_s1_personne_ne_revoque_ni_ne_revise_son_propre_compte(action):
    soi = principal("AUD").sub
    d = decide("AUD", action, cible=soi)
    assert not d.autorisee and d.violations == ("sod_violation",)
    assert decide("AUD", action, cible="u-mkt-01").autorisee


@pytest.mark.parametrize("action", ["comptes.revoquer", "revue.decider"])
def test_s1_sans_cible_connue_refuse(action):
    d = decide("AUD", action)
    assert not d.autorisee and d.violations == ("cible_manquante",)


def test_consulter_les_comptes_n_exige_pas_de_cible():
    assert decide("AUD", "comptes.consulter").autorisee


# --- S2 : on ne valide pas son propre export -------------------------------------------------
def test_s2_le_demandeur_ne_valide_pas_son_propre_export():
    soi = principal("MKT").sub
    d = decide("MKT", "export.valider", demandeur=soi)
    assert not d.autorisee and d.violations == ("sod_violation",)
    assert decide("MKT", "export.valider", demandeur="u-mkt-02").autorisee


def test_s2_sans_demandeur_connu_refuse():
    d = decide("MKT", "export.valider")
    assert not d.autorisee and d.violations == ("demandeur_manquant",)


def test_demander_un_export_n_exige_pas_de_second_acteur():
    assert decide("MKT", "export.demander").autorisee


# --- Fail-closed ------------------------------------------------------------
def test_action_inconnue_refusee():
    d = decide("AUD", "matrice.fusionner")
    assert not d.autorisee and d.violations == ("action_inconnue",)


def test_fin_de_contrat_bloque_les_actions():
    d = decide("AUD", "journal.consulter", fin=PASSE)
    assert not d.autorisee and d.violations == ("ucon",)
    assert decide("AUD", "journal.consulter", fin=NOW).autorisee  # borne incluse


def test_les_violations_se_cumulent():
    soi = principal("AUD").sub
    d = decide("AUD", "comptes.revoquer", cible=soi, fin=PASSE)
    assert d.violations == ("ucon", "sod_violation")
    assert decide("DIR", "comptes.revoquer", cible="u-x").violations == ("famille",)


def test_fuseau_horaire_obligatoire():
    with pytest.raises(ValueError, match="maintenant"):
        decider_action(principal("AUD"), "journal.consulter", datetime(2026, 12, 18))


# --- SoD structurelle : qui gère les comptes ne voit aucune donnée ---------------------------
def test_la_gestion_des_comptes_n_est_ouverte_qu_aux_familles_sans_donnee(matrice):
    domaines = ("comptes", "revue", "journal", "optimiseur")
    gestion = [a for a in ACTIONS if a.split(".")[0] in domaines]
    assert gestion
    for action in gestion:
        for famille in ACTIONS[action].familles:
            assert matrice.familles[famille].habilitation == 0, (action, famille)


def test_les_actions_marketing_sont_ouvertes_a_une_famille_autorisee_a_la_campagne(matrice):
    for action in ("campagne.creer", "export.demander", "export.valider"):
        for famille in ACTIONS[action].familles:
            assert "campagne" in matrice.familles[famille].finalites


def test_aucune_famille_ne_cumule_controle_et_donnees(matrice):
    controle = {f for a in ACTIONS.values() if not a.familles & {"MKT"} for f in a.familles}
    donnees = {f for f, x in matrice.familles.items() if x.habilitation > 0}
    assert controle == {"AUD"} and not controle & donnees
