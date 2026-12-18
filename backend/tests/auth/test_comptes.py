"""Gestion des comptes par AUD : autorisation du PDP, SoD S1, révocation, revue, journal."""

from dataclasses import replace
from datetime import timedelta

import pytest

from sga.auth.erreurs import ErreurApi
from sga.pdp.acces.modele import Principal


def aud(sub="u-aud-01", **kw) -> Principal:
    return Principal(sub, "AUD", "DPO", **kw)


def mkt() -> Principal:
    return Principal("u-mkt-01", "MKT", "RESP_CRM")


def refus(appel) -> ErreurApi:
    with pytest.raises(ErreurApi) as exc:
        appel()
    return exc.value


# --- Consultation ------------------------------------------------------------
def test_lister_les_comptes(gestion, stockage, horloge):
    fin = horloge() + timedelta(days=10)
    stockage.mettre_a_jour_compte(replace(stockage.compte("u-prd-01"), valid_until=fin), horloge())
    lignes = {c["sub"]: c for c in gestion.lister(aud())}
    assert set(lignes) == {"u-mkt-01", "u-aud-01", "u-aud-02", "u-prd-01"}
    prd = lignes["u-prd-01"]
    assert (prd["famille"], prd["produit"], prd["actif"], prd["echeance_proche"]) == (
        "PRD",
        "epargne",
        True,
        True,
    )
    assert prd["valid_until"] == fin.isoformat() and "mot_de_passe_hache" not in prd
    assert (
        lignes["u-mkt-01"]["echeance_proche"] is False and lignes["u-mkt-01"]["valid_until"] is None
    )


def test_echeance_proche_seulement_dans_les_30_jours(gestion, stockage, horloge):
    for sub, jours in (("u-mkt-01", 31), ("u-prd-01", -1)):
        c = stockage.compte(sub)
        stockage.mettre_a_jour_compte(
            replace(c, valid_until=horloge() + timedelta(days=jours)), horloge()
        )
    lignes = {c["sub"]: c["echeance_proche"] for c in gestion.lister(aud())}
    assert lignes["u-mkt-01"] is False and lignes["u-prd-01"] is False  # trop loin / déjà échu


def test_statut_verrouille(gestion, stockage, horloge):
    for _ in range(5):
        stockage.echec_connexion("u-mkt-01", horloge(), 5, 900)
    assert {c["sub"]: c["verrouille"] for c in gestion.lister(aud())}["u-mkt-01"] is True


def test_seule_la_famille_aud_consulte_les_comptes(gestion):
    for famille in ("DIR", "MKT", "PRD", "DAT"):
        e = refus(lambda f=famille: gestion.lister(Principal("u-x", f, "P")))
        assert (e.statut, e.erreur) == (403, "acces_refuse") and e.extra == {"motif": ["famille"]}


def test_un_auditeur_expire_ne_consulte_plus(gestion, horloge):
    expire = aud(valid_until=horloge() - timedelta(seconds=1))
    assert refus(lambda: gestion.lister(expire)).extra == {"motif": ["ucon"]}


# --- Révocation ------------------------------------------------------------
def test_revocation_par_un_auditeur(gestion, stockage, journal, horloge):
    sessions_avant = stockage.creer_session(
        "u-mkt-01", b"h" * 32, horloge(), horloge() + timedelta(hours=8)
    )
    assert sessions_avant is None
    resultat = gestion.revoquer(aud(), "u-mkt-01", "compte compromis")
    assert resultat == {"sub": "u-mkt-01", "revoque_le": horloge().isoformat()}
    c = stockage.compte("u-mkt-01")
    assert (c.actif, c.desactive_par, c.motif_desactivation) == (
        False,
        "u-aud-01",
        "compte compromis",
    )
    assert stockage.revoque_avant("u-mkt-01") == int(horloge().timestamp())
    assert stockage.consommer_session(b"h" * 32, horloge()) is None  # sessions supprimées
    assert journal.entrees == [
        ("u-aud-01", "AUD", "auth_revocation", {"cible": "u-mkt-01", "motif": "compte compromis"})
    ]


def test_s1_un_auditeur_ne_se_revoque_pas_lui_meme(gestion, stockage, journal):
    e = refus(lambda: gestion.revoquer(aud(), "u-aud-01", "test"))
    assert (e.statut, e.erreur) == (403, "acces_refuse") and e.extra == {"motif": ["sod_violation"]}
    assert stockage.compte("u-aud-01").actif and journal.entrees == []


def test_un_auditeur_peut_revoquer_un_collegue(gestion, stockage):
    gestion.revoquer(aud(), "u-aud-02", "départ")
    assert not stockage.compte("u-aud-02").actif


def test_revocation_refusee_hors_aud(gestion, stockage):
    e = refus(lambda: gestion.revoquer(mkt(), "u-prd-01", "pour voir"))
    assert e.extra == {"motif": ["famille"]} and stockage.compte("u-prd-01").actif


def test_revocation_d_un_compte_inconnu(gestion):
    e = refus(lambda: gestion.revoquer(aud(), "u-fantome", "motif"))
    assert (e.statut, e.erreur) == (404, "compte_inconnu")


def test_la_revocation_reste_acquise_si_le_journal_est_en_panne(gestion, stockage, journal):
    journal.panne = True
    e = refus(lambda: gestion.revoquer(aud(), "u-mkt-01", "compte compromis"))
    assert (e.statut, e.erreur) == (503, "audit_indisponible")
    assert not stockage.compte("u-mkt-01").actif  # restrictive : on ne la défait pas


# --- Revue des accès ------------------------------------------------------------
def test_revue_vide_puis_decisions(gestion, journal, horloge):
    assert {c["decision"] for c in gestion.revue(aud(), "2027-T1")} == {None}
    gestion.decider_revue(aud(), "2027-T1", "u-mkt-01", "confirme", "RAS")
    gestion.decider_revue(aud(), "2027-T1", "u-prd-01", "a_revoquer", None)
    lignes = {c["sub"]: c for c in gestion.revue(aud("u-aud-02"), "2027-T1")}
    assert (lignes["u-mkt-01"]["decision"], lignes["u-mkt-01"]["commentaire"]) == (
        "confirme",
        "RAS",
    )
    assert lignes["u-mkt-01"]["revu_par"] == "u-aud-01" and lignes["u-mkt-01"]["revu_le"]
    assert lignes["u-prd-01"]["decision"] == "a_revoquer" and lignes["u-aud-02"]["decision"] is None
    assert journal.evenements() == ["revue_acces", "revue_acces"]
    assert gestion.revue(aud(), "2027-T2")[0]["decision"] is None  # une autre campagne


def test_une_decision_peut_etre_revisee(gestion, stockage):
    gestion.decider_revue(aud(), "2027-T1", "u-mkt-01", "confirme", None)
    gestion.decider_revue(aud("u-aud-02"), "2027-T1", "u-mkt-01", "a_revoquer", "doute")
    (revue,) = stockage.revues("2027-T1")
    assert (revue.decision, revue.revu_par) == ("a_revoquer", "u-aud-02")


def test_s1_on_ne_revise_pas_son_propre_compte(gestion, stockage):
    e = refus(lambda: gestion.decider_revue(aud(), "2027-T1", "u-aud-01", "confirme", None))
    assert e.extra == {"motif": ["sod_violation"]} and stockage.revues("2027-T1") == []


def test_revue_refusee_hors_aud_decision_invalide_compte_inconnu(gestion):
    assert refus(lambda: gestion.revue(mkt(), "2027-T1")).extra == {"motif": ["famille"]}
    assert (
        refus(lambda: gestion.decider_revue(mkt(), "2027-T1", "u-prd-01", "confirme", None)).statut
        == 403
    )
    e = refus(lambda: gestion.decider_revue(aud(), "2027-T1", "u-prd-01", "peut-etre", None))
    assert (e.statut, e.erreur) == (422, "requete_invalide")
    assert (
        refus(lambda: gestion.decider_revue(aud(), "2027-T1", "u-fantome", "confirme", None)).statut
        == 404
    )


def test_la_revue_n_est_pas_perdue_si_le_journal_est_en_panne(gestion, stockage, journal):
    journal.panne = True
    assert (
        refus(lambda: gestion.decider_revue(aud(), "2027-T1", "u-mkt-01", "confirme", None)).statut
        == 503
    )
    assert len(stockage.revues("2027-T1")) == 1
