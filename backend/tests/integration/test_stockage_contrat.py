"""Contrat du magasin des comptes : une même suite pour la version mémoire et pour PostgreSQL.

La version mémoire est la référence ; la version PostgreSQL (schéma `iam`, contraintes SoD
comprises) doit se comporter à l'identique. Sans base de test, seule la version mémoire s'exécute.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from sga.auth.modele import Compte, Revue
from sga.auth.stockage import StockageMemoire
from sga.pdp.acces.matrice import Poste, charger_matrice

T0 = datetime(2026, 12, 18, 12, 0, 0, tzinfo=UTC)
MKT = Compte("u-mkt-01", "a.mkt", "Haddad", "Amel", "RESP_CRM", "MKT", version_source="v1")
PRD = Compte(
    "u-prd-01", "k.prd", "Saidi", "Karim", "CDP_EPARGNE", "PRD", produit="epargne",
    valid_until=T0 + timedelta(days=90), version_source="v1",
)  # fmt: skip
AUD = Compte("u-aud-01", "d.aud", "Benali", "Karim", "DPO", "AUD", version_source="v1")


@pytest.fixture(params=["memoire", "pg"])
def stockage(request):
    if request.param == "memoire":
        s = StockageMemoire()
    else:
        from sga.auth.stockage_pg import StockagePg

        s = StockagePg(request.getfixturevalue("make_db")(False))
    s.enregistrer_postes(list(charger_matrice().postes.values()))
    for c in (MKT, PRD, AUD):
        s.creer_compte(c, T0)
    return s


# --- Lecture ------------------------------------------------------------
def test_lecture_par_sub_et_par_login(stockage):
    assert stockage.compte("u-mkt-01") == MKT
    assert stockage.compte_par_login("k.prd") == PRD
    assert stockage.compte("u-fantome") is None and stockage.compte_par_login("fantome") is None


def test_comptes_tries_par_sub(stockage):
    assert [c.sub for c in stockage.comptes()] == ["u-aud-01", "u-mkt-01", "u-prd-01"]


def test_creation_refusee_pour_un_sub_ou_un_login_deja_pris(stockage):
    with pytest.raises(ValueError):
        stockage.creer_compte(replace(AUD, login="autre"), T0)
    with pytest.raises(ValueError):
        stockage.creer_compte(replace(AUD, sub="u-aud-99"), T0)


# --- Mise à jour du compte ------------------------------------------------------------
def test_mise_a_jour_conserve_l_etat_d_execution(stockage):
    stockage.definir_mot_de_passe("u-mkt-01", "hache", T0)
    stockage.echec_connexion("u-mkt-01", T0, 5, 900)
    nouveau = replace(MKT, nom="Nouveau", poste="RESP_SEGMENTATION", version_source="v2",
                      valid_until=T0 + timedelta(days=5))  # fmt: skip
    stockage.mettre_a_jour_compte(nouveau, T0)
    c = stockage.compte("u-mkt-01")
    assert (c.nom, c.poste, c.version_source, c.valid_until) == (
        "Nouveau",
        "RESP_SEGMENTATION",
        "v2",
        T0 + timedelta(days=5),
    )
    assert (c.mot_de_passe_hache, c.echecs_connexion) == ("hache", 1)


def test_desactiver_puis_reactiver(stockage):
    stockage.desactiver("u-mkt-01", "u-aud-01", "incident", T0)
    c = stockage.compte("u-mkt-01")
    assert (c.actif, c.desactive_par, c.motif_desactivation) == (False, "u-aud-01", "incident")
    stockage.reactiver("u-mkt-01")
    c = stockage.compte("u-mkt-01")
    assert (c.actif, c.desactive_par, c.motif_desactivation) == (True, None, None)


# --- Connexion ------------------------------------------------------------
def test_echecs_de_connexion_et_verrouillage(stockage):
    assert [stockage.echec_connexion("u-mkt-01", T0, 3, 900) for _ in range(3)] == [
        False,
        False,
        True,
    ]
    c = stockage.compte("u-mkt-01")
    assert c.echecs_connexion == 0 and c.verrouille_jusqua == T0 + timedelta(minutes=15)
    assert c.verrouille(T0 + timedelta(minutes=14)) and not c.verrouille(T0 + timedelta(minutes=15))


def test_succes_de_connexion(stockage):
    stockage.echec_connexion("u-mkt-01", T0, 5, 900)
    stockage.succes_connexion("u-mkt-01", T0 + timedelta(hours=1))
    c = stockage.compte("u-mkt-01")
    assert (c.echecs_connexion, c.verrouille_jusqua) == (0, None)
    assert c.derniere_connexion == T0 + timedelta(hours=1)


# --- Sessions ------------------------------------------------------------
def test_une_session_ne_sert_qu_une_fois(stockage):
    stockage.creer_session("u-mkt-01", b"a" * 32, T0, T0 + timedelta(hours=8))
    assert stockage.consommer_session(b"a" * 32, T0 + timedelta(minutes=1)) == "u-mkt-01"
    assert stockage.consommer_session(b"a" * 32, T0 + timedelta(minutes=1)) is None
    assert stockage.consommer_session(b"inconnue" * 4, T0) is None


def test_une_session_expiree_est_refusee_et_supprimee(stockage):
    stockage.creer_session("u-mkt-01", b"a" * 32, T0, T0 + timedelta(hours=8))
    assert stockage.consommer_session(b"a" * 32, T0 + timedelta(hours=8)) is None
    assert stockage.consommer_session(b"a" * 32, T0) is None  # déjà consommée par le refus


def test_creer_une_session_purge_les_sessions_echues(stockage):
    stockage.creer_session("u-mkt-01", b"a" * 32, T0, T0 + timedelta(hours=1))
    stockage.creer_session("u-prd-01", b"b" * 32, T0 + timedelta(hours=2), T0 + timedelta(hours=10))
    assert stockage.supprimer_sessions("u-mkt-01") == 0  # la première a été purgée
    assert stockage.supprimer_sessions("u-prd-01") == 1


def test_supprimer_les_sessions_d_un_compte(stockage):
    for i in range(3):
        stockage.creer_session("u-mkt-01", bytes([i]) * 32, T0, T0 + timedelta(hours=8))
    stockage.creer_session("u-prd-01", b"z" * 32, T0, T0 + timedelta(hours=8))
    assert stockage.supprimer_sessions("u-mkt-01") == 3
    assert stockage.consommer_session(b"z" * 32, T0) == "u-prd-01"


# --- Révocation ------------------------------------------------------------
def test_pas_de_revocation_par_defaut(stockage):
    assert stockage.revoque_avant("u-mkt-01") is None


def test_revoquer_invalide_les_jetons_et_supprime_les_sessions(stockage):
    stockage.creer_session("u-mkt-01", b"a" * 32, T0, T0 + timedelta(hours=8))
    stockage.revoquer("u-mkt-01", "deconnexion", "systeme", T0 + timedelta(milliseconds=900), False)
    assert stockage.revoque_avant("u-mkt-01") == int(T0.timestamp())  # arrondi à la seconde
    assert stockage.consommer_session(b"a" * 32, T0) is None
    assert stockage.compte("u-mkt-01").actif  # sans `desactiver`, le compte reste ouvert


def test_revoquer_avec_desactivation(stockage):
    stockage.revoquer("u-mkt-01", "compte compromis", "u-aud-01", T0, True)
    c = stockage.compte("u-mkt-01")
    assert (c.actif, c.desactive_par, c.motif_desactivation) == (
        False,
        "u-aud-01",
        "compte compromis",
    )


def test_le_seuil_de_revocation_ne_recule_jamais(stockage):
    stockage.revoquer("u-mkt-01", "x", "systeme", T0 + timedelta(hours=1), False)
    stockage.revoquer("u-mkt-01", "y", "systeme", T0, False)
    assert stockage.revoque_avant("u-mkt-01") == int((T0 + timedelta(hours=1)).timestamp())


def test_s1_personne_ne_se_revoque_soi_meme(stockage):
    with pytest.raises(ValueError):
        stockage.revoquer("u-aud-01", "test", "u-aud-01", T0, True)
    assert stockage.revoque_avant("u-aud-01") is None and stockage.compte("u-aud-01").actif


def test_definir_un_mot_de_passe_revoque_et_ferme_les_sessions(stockage):
    stockage.creer_session("u-mkt-01", b"a" * 32, T0, T0 + timedelta(hours=8))
    for _ in range(5):
        stockage.echec_connexion("u-mkt-01", T0, 5, 900)
    stockage.definir_mot_de_passe("u-mkt-01", "nouveau-hache", T0 + timedelta(minutes=1))
    c = stockage.compte("u-mkt-01")
    assert (c.mot_de_passe_hache, c.echecs_connexion, c.verrouille_jusqua) == (
        "nouveau-hache",
        0,
        None,
    )
    assert stockage.revoque_avant("u-mkt-01") == int((T0 + timedelta(minutes=1)).timestamp())
    assert stockage.consommer_session(b"a" * 32, T0) is None


# --- Revue des accès ------------------------------------------------------------
def test_revues_par_campagne_et_mise_a_jour(stockage):
    r1 = Revue("2027-T1", "u-mkt-01", "confirme", "RAS", "u-aud-01", T0)
    stockage.enregistrer_revue(r1)
    stockage.enregistrer_revue(Revue("2027-T2", "u-mkt-01", "a_revoquer", None, "u-aud-01", T0))
    assert stockage.revues("2027-T1") == [r1]
    stockage.enregistrer_revue(replace(r1, decision="a_revoquer", commentaire="doute"))
    (r,) = stockage.revues("2027-T1")
    assert (r.decision, r.commentaire) == ("a_revoquer", "doute")
    assert stockage.revues("2099-T1") == []


def test_s1_personne_ne_revise_son_propre_compte(stockage):
    with pytest.raises(ValueError):
        stockage.enregistrer_revue(Revue("2027-T1", "u-aud-01", "confirme", None, "u-aud-01", T0))


# --- Postes ------------------------------------------------------------
def test_postes_enregistres_et_retires(stockage):
    tous = list(charger_matrice().postes.values())
    assert {p.code for p in stockage.postes()} == {p.code for p in tous}
    reste = [p for p in tous if p.code not in ("DIR_RETAIL", "RESP_CRM")]
    stockage.enregistrer_postes(reste)
    codes = {p.code for p in stockage.postes()}
    assert "DIR_RETAIL" not in codes  # retiré : personne ne le porte
    assert "RESP_CRM" in codes  # conservé : u-mkt-01 le porte encore


def test_un_libelle_de_poste_est_mis_a_jour(stockage):
    tous = list(charger_matrice().postes.values())
    modifie = [replace(p, libelle="Nouveau libellé") if p.code == "DPO" else p for p in tous]
    stockage.enregistrer_postes(modifie)
    assert next(p for p in stockage.postes() if p.code == "DPO") == Poste(
        "DPO", "Nouveau libellé", "AUD", None
    )
