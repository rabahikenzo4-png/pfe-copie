"""Service d'authentification : connexion durcie, verrou, rafraîchissement, déconnexion, démo."""

from dataclasses import replace
from datetime import timedelta

import pytest

from sga.auth import service as module_service
from sga.auth.erreurs import ErreurApi
from sga.auth.jetons import hacher_refresh
from sga.auth.limite import LimiteDebit
from sga.auth.service import AuthService

from .conftest import MOT_DE_PASSE, compte

IP = "10.0.0.7"


def echec(service, login="a.mkt", mot_de_passe="mauvais mot de passe", ip=IP) -> ErreurApi:
    with pytest.raises(ErreurApi) as exc:
        service.connexion(login, mot_de_passe, ip)
    return exc.value


def raisons(journal) -> list[str]:
    return [e[3]["raison"] for e in journal.entrees if e[2] == "auth_echec"]


# --- Connexion réussie ------------------------------------------------------------
def test_connexion_reussie(service, stockage, journal, horloge):
    jetons = service.connexion("a.mkt", MOT_DE_PASSE, IP)
    assert jetons.acces.count(".") == 2  # un JWT
    assert stockage.consommer_session(hacher_refresh(jetons.refresh), horloge()) == "u-mkt-01"
    assert journal.entrees == [("u-mkt-01", "MKT", "auth_connexion", {"login": "a.mkt", "ip": IP})]
    assert stockage.compte("u-mkt-01").derniere_connexion == horloge()


def test_le_login_est_normalise(service):
    assert service.connexion("  A.MKT ", MOT_DE_PASSE, IP)


def test_la_connexion_remet_les_echecs_a_zero(service, stockage):
    for _ in range(4):
        echec(service)
    assert stockage.compte("u-mkt-01").echecs_connexion == 4
    service.connexion("a.mkt", MOT_DE_PASSE, IP)
    assert stockage.compte("u-mkt-01").echecs_connexion == 0


# --- Réponse uniforme : pas d'énumération des comptes ----------------------------------------
def desactiver(stockage, horloge):
    stockage.desactiver("u-mkt-01", "systeme", "depart", horloge())


def expirer(stockage, horloge):
    c = stockage.compte("u-mkt-01")
    stockage.mettre_a_jour_compte(
        replace(c, valid_until=horloge() - timedelta(seconds=1)), horloge()
    )


@pytest.mark.parametrize(
    ("login", "mot_de_passe", "preparer", "raison"),
    [
        ("inconnu", MOT_DE_PASSE, None, "login_inconnu"),
        ("a.mkt", "mauvais mot de passe", None, "mot_de_passe"),
        ("a.mkt", MOT_DE_PASSE, desactiver, "compte_inactif"),
        ("a.mkt", MOT_DE_PASSE, expirer, "contrat_expire"),
    ],
    ids=["login_inconnu", "mauvais_mot_de_passe", "compte_desactive", "contrat_expire"],
)
def test_tous_les_refus_donnent_la_meme_reponse(
    service, stockage, journal, horloge, login, mot_de_passe, preparer, raison
):
    if preparer:
        preparer(stockage, horloge)
    erreur = echec(service, login, mot_de_passe)
    assert (erreur.statut, erreur.erreur) == (401, "identifiants_invalides")
    assert erreur.corps() == {
        "erreur": "identifiants_invalides", "detail": "Identifiant ou mot de passe incorrect.",
    }  # fmt: skip
    assert raisons(journal) == [raison]  # la raison réelle n'est que dans le journal


def test_compte_sans_mot_de_passe(service, stockage, journal, horloge):
    stockage.creer_compte(compte(None, sub="u-x", login="sans.mdp"), horloge())
    assert echec(service, "sans.mdp", MOT_DE_PASSE).erreur == "identifiants_invalides"
    assert raisons(journal) == ["sans_mot_de_passe"]


def test_un_calcul_argon2_complet_dans_chaque_branche(service, stockage, horloge, monkeypatch):
    appels = []
    reel = module_service.verifier_a_temps_uniforme
    monkeypatch.setattr(
        module_service, "verifier_a_temps_uniforme", lambda h, m: appels.append(h) or reel(h, m)
    )
    stockage.creer_compte(compte(None, sub="u-x", login="sans.mdp"), horloge())
    echec(service, "inconnu")
    echec(service, "sans.mdp")
    echec(service, "a.mkt")
    service.connexion("a.mkt", MOT_DE_PASSE, IP)
    assert len(appels) == 4  # exactement un par tentative, que le login existe ou non
    assert appels[0] is None and appels[1] is None and appels[2] and appels[3]


# --- Verrouillage ------------------------------------------------------------
def test_cinq_echecs_verrouillent_le_compte_quinze_minutes(service, stockage, journal, horloge):
    for _ in range(5):
        echec(service)
    assert journal.evenements() == ["auth_echec"] * 5 + ["auth_verrouillage"]
    assert stockage.compte("u-mkt-01").verrouille(horloge())
    assert raisons(journal) == ["mot_de_passe"] * 5

    # Même avec le bon mot de passe, le compte reste fermé, et le verrou ne se prolonge pas.
    echec(service, "a.mkt", MOT_DE_PASSE)
    assert raisons(journal)[-1] == "verrouille"
    horloge.avancer(minutes=14, seconds=59)
    echec(service, "a.mkt", MOT_DE_PASSE)
    horloge.avancer(seconds=1)
    assert service.connexion("a.mkt", MOT_DE_PASSE, IP)  # le verrou a expiré


def test_apres_le_verrou_cinq_nouvelles_tentatives_sont_permises(service, stockage, horloge):
    for _ in range(5):
        echec(service)
    horloge.avancer(minutes=15)
    for _ in range(4):
        echec(service)
    assert not stockage.compte("u-mkt-01").verrouille(
        horloge()
    )  # 4 échecs : pas encore reverrouillé
    assert service.connexion("a.mkt", MOT_DE_PASSE, IP)


def test_le_verrou_est_par_compte_pas_par_adresse(service, stockage, horloge):
    for _ in range(5):
        echec(service, ip="10.0.0.1")
    assert service.connexion("d.aud", MOT_DE_PASSE, "10.0.0.1")  # un autre compte, même adresse


# --- Limite par adresse IP ------------------------------------------------------------
def test_limite_par_adresse_ip(stockage, emetteur, journal, horloge):
    service = AuthService(stockage, emetteur, journal, horloge=horloge, limite=LimiteDebit(3, 60.0))
    for _ in range(3):
        echec(service, "inconnu")
    refus = echec(service, "a.mkt", MOT_DE_PASSE)  # même le bon mot de passe est refusé
    assert (refus.statut, refus.erreur) == (429, "trop_de_requetes")
    assert service.connexion("a.mkt", MOT_DE_PASSE, "10.9.9.9")  # une autre adresse n'est pas gênée
    horloge.avancer(seconds=61)
    assert service.connexion("a.mkt", MOT_DE_PASSE, IP)  # la fenêtre est écoulée


def test_un_refus_429_n_amplifie_pas_le_journal(stockage, emetteur, journal, horloge):
    service = AuthService(stockage, emetteur, journal, horloge=horloge, limite=LimiteDebit(1, 60.0))
    echec(service, "inconnu")
    for _ in range(5):
        assert echec(service, "inconnu").statut == 429
    assert journal.evenements() == ["auth_echec"]


# --- Journal indisponible : fail-closed ------------------------------------------------------
def test_sans_journal_pas_de_connexion_et_pas_de_session(service, stockage, journal):
    journal.panne = True
    erreur = echec(service, "a.mkt", MOT_DE_PASSE)
    assert (erreur.statut, erreur.erreur) == (503, "audit_indisponible")
    assert stockage._sessions == {} and stockage.compte("u-mkt-01").derniere_connexion is None


def test_sans_journal_un_echec_reste_un_refus(service, journal):
    journal.panne = True
    assert echec(service).erreur == "audit_indisponible"


# --- Rafraîchissement ------------------------------------------------------------
def test_le_rafraichissement_renouvelle_les_deux_jetons_et_invalide_l_ancien(service):
    premiers = service.connexion("a.mkt", MOT_DE_PASSE, IP)
    suivants = service.rafraichir(premiers.refresh)
    assert suivants.refresh != premiers.refresh and suivants.acces
    with pytest.raises(ErreurApi) as exc:
        service.rafraichir(premiers.refresh)  # un jeton de rafraîchissement ne sert qu'une fois
    assert exc.value.erreur == "session_invalide"
    assert service.rafraichir(suivants.refresh)


def test_rafraichissement_refuse_pour_un_jeton_inconnu(service):
    with pytest.raises(ErreurApi) as exc:
        service.rafraichir("jeton-que-personne-n-a-emis")
    assert (exc.value.statut, exc.value.erreur) == (401, "session_invalide")


def test_la_session_expire_apres_huit_heures(service, horloge):
    jetons = service.connexion("a.mkt", MOT_DE_PASSE, IP)
    horloge.avancer(hours=8)
    with pytest.raises(ErreurApi):
        service.rafraichir(jetons.refresh)


def test_pas_de_rafraichissement_pour_un_compte_desactive_ou_expire(service, stockage, horloge):
    jetons = service.connexion("a.mkt", MOT_DE_PASSE, IP)
    desactiver(stockage, horloge)
    with pytest.raises(ErreurApi):
        service.rafraichir(jetons.refresh)
    stockage.reactiver("u-mkt-01")
    jetons = service.connexion("a.mkt", MOT_DE_PASSE, IP)
    expirer(stockage, horloge)
    with pytest.raises(ErreurApi):
        service.rafraichir(jetons.refresh)


# --- Déconnexion ------------------------------------------------------------
def test_deconnexion_par_le_jeton_de_rafraichissement(service, stockage, journal, horloge):
    jetons = service.connexion("a.mkt", MOT_DE_PASSE, IP)
    horloge.avancer(seconds=2)
    service.deconnexion(jetons.refresh)
    assert journal.evenements()[-1] == "auth_deconnexion"
    assert stockage.revoque_avant("u-mkt-01") == int(
        horloge().timestamp()
    )  # jetons d'accès révoqués
    with pytest.raises(ErreurApi):
        service.rafraichir(jetons.refresh)
    assert stockage.compte("u-mkt-01").actif  # se déconnecter ne bloque pas le compte


def test_deconnexion_sans_session_mais_avec_le_sub_d_un_jeton_d_acces(service, stockage):
    service.deconnexion(None, "u-mkt-01")
    assert stockage.revoque_avant("u-mkt-01") is not None


def test_deconnexion_sans_rien_ou_avec_un_inconnu_ne_fait_rien(service, stockage, journal):
    service.deconnexion(None)
    service.deconnexion("jeton-inconnu")
    service.deconnexion(None, "u-fantome")
    assert journal.entrees == [] and stockage.revoque_avant("u-mkt-01") is None


# --- Profils de démonstration ------------------------------------------------------------
@pytest.fixture
def service_demo(stockage, emetteur, journal, horloge):
    return AuthService(stockage, emetteur, journal, horloge=horloge, demo=True)


def test_la_demo_est_refusee_quand_elle_n_est_pas_activee(service):
    for appel in (service.profils_demo, lambda: service.session_demo("u-mkt-01")):
        with pytest.raises(ErreurApi) as exc:
            appel()
        assert (exc.value.statut, exc.value.erreur) == (404, "introuvable")


def test_profils_demo_sans_les_comptes_inactifs_ou_expires(service_demo, stockage, horloge):
    assert {c.sub for c in service_demo.profils_demo()} == {
        "u-mkt-01",
        "u-aud-01",
        "u-aud-02",
        "u-prd-01",
    }
    desactiver(stockage, horloge)
    stockage.mettre_a_jour_compte(
        replace(stockage.compte("u-aud-01"), valid_until=horloge() - timedelta(seconds=1)),
        horloge(),
    )
    assert {c.sub for c in service_demo.profils_demo()} == {"u-aud-02", "u-prd-01"}


def test_session_de_demo_sans_mot_de_passe_mais_journalisee(
    service_demo, journal, stockage, horloge
):
    jetons = service_demo.session_demo("u-prd-01")
    assert stockage.consommer_session(hacher_refresh(jetons.refresh), horloge()) == "u-prd-01"
    assert journal.entrees == [("u-prd-01", "PRD", "auth_demo_session", {"login": "k.prd"})]


def test_session_de_demo_refusee_pour_un_profil_inconnu_ou_inactif(service_demo, stockage, horloge):
    with pytest.raises(ErreurApi) as exc:
        service_demo.session_demo("u-fantome")
    assert (exc.value.statut, exc.value.erreur) == (404, "profil_inconnu")
    desactiver(stockage, horloge)
    with pytest.raises(ErreurApi) as exc:
        service_demo.session_demo("u-mkt-01")
    assert (exc.value.statut, exc.value.erreur) == (403, "compte_inactif")
