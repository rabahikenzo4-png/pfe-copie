"""Routes : cookies, erreurs au format du contrat, démo réservée au développement, AUD."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from sga.auth.limite import LimiteDebit
from sga.auth.routes import _ip
from sga.auth.service import AuthService
from sga.auth.wiring import (
    cookies_securises,
    get_cles,
    get_controleur,
    get_gestion,
    get_service,
    get_stockage,
)
from sga.main import creer_app, mode_demo

from .conftest import MOT_DE_PASSE

CONNEXION = {"login": "a.mkt", "mot_de_passe": MOT_DE_PASSE}


@pytest.fixture
def api(service, controleur, gestion, stockage, cles):
    """Fabrique de clients de test branchés sur les magasins en mémoire (aucune base)."""

    def construire(*, demo=False, secure=False, svc=None) -> TestClient:
        app = creer_app(demo=demo)
        app.dependency_overrides.update(
            {
                get_service: lambda: svc or service,
                get_controleur: lambda: controleur,
                get_gestion: lambda: gestion,
                get_stockage: lambda: stockage,
                get_cles: lambda: cles,
                cookies_securises: lambda: secure,
            }
        )
        return TestClient(app)

    return construire


def en_tete(emetteur, stockage, horloge, sub) -> dict:
    jeton = emetteur.jetons(stockage.compte(sub), horloge())[0].acces
    return {"Authorization": f"Bearer {jeton}"}


# --- Connexion et cookies ------------------------------------------------------------
def test_connexion_pose_deux_cookies_httponly_samesite_strict(api):
    r = api().post("/auth/connexion", json=CONNEXION)
    assert r.status_code == 204 and r.content == b""
    acces, session = r.headers.get_list("set-cookie")
    assert acces.startswith("sga_acces=") and session.startswith("sga_session=")
    for cookie in (acces, session):
        assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Secure" not in cookie
    assert "Path=/;" in acces and "Max-Age=900" in acces
    assert "Path=/auth" in session and "Max-Age=28800" in session


def test_cookies_secure_hors_developpement(api):
    r = api(secure=True).post("/auth/connexion", json=CONNEXION)
    assert all("Secure" in c for c in r.headers.get_list("set-cookie"))


def test_identifiants_invalides_au_format_du_contrat(api):
    r = api().post("/auth/connexion", json={"login": "a.mkt", "mot_de_passe": "faux"})
    assert r.status_code == 401 and r.headers["content-type"].startswith("application/json")
    assert r.json() == {
        "erreur": "identifiants_invalides", "detail": "Identifiant ou mot de passe incorrect.",
    }  # fmt: skip
    assert "set-cookie" not in r.headers


def test_une_requete_mal_formee_ne_renvoie_jamais_la_valeur_saisie(api):
    secret = "x" * 300  # dépasse la longueur maximale
    r = api().post("/auth/connexion", json={"login": "a.mkt", "mot_de_passe": secret})
    assert r.status_code == 422
    assert r.json() == {"erreur": "requete_invalide", "detail": "Champs invalides : mot_de_passe."}
    assert "xxx" not in r.text and "input" not in r.text
    sans_champ = api().post("/auth/connexion", json={"login": "a.mkt"})
    assert sans_champ.json()["detail"] == "Champs invalides : mot_de_passe."
    corps_absent = api().post("/auth/connexion", content=b"pas du json")
    assert corps_absent.status_code == 422 and "pas du json" not in corps_absent.text


def test_limite_de_debit_par_adresse(api, stockage, emetteur, journal, horloge):
    svc = AuthService(stockage, emetteur, journal, horloge=horloge, limite=LimiteDebit(2, 60.0))
    client = api(svc=svc)
    assert [
        client.post("/auth/connexion", json={"login": "x", "mot_de_passe": "y"}).status_code
        for _ in range(3)
    ] == [401, 401, 429]
    corps = client.post("/auth/connexion", json=CONNEXION).json()
    assert corps["erreur"] == "trop_de_requetes"


def test_adresse_inconnue_quand_il_n_y_a_pas_de_client():
    assert _ip(SimpleNamespace(client=None)) == "inconnue"
    assert _ip(SimpleNamespace(client=SimpleNamespace(host="10.1.2.3"))) == "10.1.2.3"


# --- /moi : cookie, en-tête, refus -----------------------------------------------------------
def test_moi_avec_le_cookie_de_session(api):
    client = api()
    client.post("/auth/connexion", json=CONNEXION)
    r = client.get("/moi")
    assert r.status_code == 200
    assert r.json() == {
        "sub": "u-mkt-01", "login": "a.mkt", "nom": "Haddad", "prenom": "Amel", "famille": "MKT",
        "poste": "RESP_CRM", "produit": None, "valid_until": None,
    }  # fmt: skip
    assert "hache" not in r.text and "argon2" not in r.text


def test_moi_avec_un_jeton_bearer(api, emetteur, stockage, horloge):
    r = api().get("/moi", headers=en_tete(emetteur, stockage, horloge, "u-prd-01"))
    assert (r.status_code, r.json()["produit"]) == (200, "epargne")


def test_moi_sans_jeton_ou_avec_un_jeton_invalide(api):
    r = api().get("/moi")
    assert (r.status_code, r.json()["erreur"]) == (401, "jeton_absent")
    assert r.headers["www-authenticate"] == "Bearer"
    r = api().get("/moi", headers={"Authorization": "Bearer ceci.n-est-pas.un-jeton"})
    assert r.json()["erreur"] == "jeton_invalide"
    r = api().get("/moi", headers={"Authorization": "Bearer "})
    assert r.json()["erreur"] == "jeton_absent"
    r = api().get("/moi", headers={"Authorization": "Basic YTpi"})
    assert r.json()["erreur"] == "jeton_absent"


def test_moi_quand_le_compte_disparait_entre_le_controle_et_la_lecture(
    api, emetteur, stockage, horloge, controleur, monkeypatch
):
    entete = en_tete(emetteur, stockage, horloge, "u-mkt-01")
    client = api()
    controleur.authentifier(entete["Authorization"][7:])  # remplit le cache du compte
    monkeypatch.setattr(stockage, "compte", lambda sub: None)
    r = client.get("/moi", headers=entete)
    assert (r.status_code, r.json()["erreur"]) == (401, "compte_inactif")


# --- Rafraîchissement et déconnexion ---------------------------------------------------------
def test_rafraichissement(api):
    client = api()
    client.post("/auth/connexion", json=CONNEXION)
    ancien = client.cookies.get("sga_session")
    r = client.post("/auth/rafraichir")
    assert r.status_code == 204 and len(r.headers.get_list("set-cookie")) == 2
    assert client.cookies.get("sga_session") != ancien
    assert client.get("/moi").status_code == 200


def test_rafraichissement_sans_cookie_ou_avec_un_cookie_inconnu(api):
    assert api().post("/auth/rafraichir").json()["erreur"] == "session_invalide"
    client = api()
    client.cookies.set("sga_session", "inconnu", path="/auth")
    r = client.post("/auth/rafraichir")
    assert (r.status_code, r.json()["erreur"]) == (401, "session_invalide")


def test_deconnexion_efface_les_cookies_et_revoque_le_jeton(api, horloge):
    client = api()
    client.post("/auth/connexion", json=CONNEXION)
    jeton = client.cookies.get("sga_acces")
    r = client.post("/auth/deconnexion")
    assert r.status_code == 204
    assert all("Max-Age=0" in c for c in r.headers.get_list("set-cookie"))
    assert client.get("/moi").json()["erreur"] == "jeton_absent"
    revoque = api().get("/moi", headers={"Authorization": f"Bearer {jeton}"})
    assert revoque.json()["erreur"] == "jeton_revoque"  # le jeton volé ne sert plus
    assert api().post("/auth/rafraichir").status_code == 401


def test_deconnexion_possible_avec_un_jeton_d_acces_perime(api):
    client = api()
    client.post("/auth/connexion", json=CONNEXION)
    client.cookies.set("sga_acces", "perime.ou.casse", path="/")
    assert client.post("/auth/deconnexion").status_code == 204
    assert client.post("/auth/rafraichir").status_code == 401  # la session a bien été fermée


def test_deconnexion_sans_rien_est_inoffensive(api):
    assert api().post("/auth/deconnexion").status_code == 204


# --- Clés publiques ------------------------------------------------------------
def test_jwks_public(api, cles):
    r = api().get("/.well-known/jwks.json")
    assert r.status_code == 200 and r.headers["cache-control"] == "public, max-age=300"
    assert r.json() == cles.jwks() and "d" not in r.json()["keys"][0]


# --- Profils de démonstration : développement uniquement -------------------------------------
def test_hors_developpement_les_routes_de_demo_n_existent_pas(api):
    client = api(demo=False)
    assert client.get("/auth/demo/profils").status_code == 404
    assert client.post("/auth/demo/session", json={"sub": "u-aud-01"}).status_code == 404


def test_en_developpement_on_choisit_un_profil_sans_mot_de_passe(
    api, stockage, emetteur, journal, horloge
):
    svc = AuthService(stockage, emetteur, journal, horloge=horloge, demo=True)
    client = api(demo=True, svc=svc)
    profils = client.get("/auth/demo/profils").json()
    assert {p["sub"] for p in profils} == {"u-mkt-01", "u-aud-01", "u-aud-02", "u-prd-01"}
    assert set(profils[0]) == {"sub", "nom", "prenom", "famille", "poste", "produit"}
    assert client.post("/auth/demo/session", json={"sub": "u-prd-01"}).status_code == 204
    assert client.get("/moi").json()["produit"] == "epargne"
    assert journal.evenements() == ["auth_demo_session"]  # chaque ouverture est journalisée


def test_routes_de_demo_enregistrees_mais_service_ferme_donne_404(api):
    client = api(demo=True)  # défense en profondeur : le service refuse aussi
    assert client.get("/auth/demo/profils").json()["erreur"] == "introuvable"
    assert client.post("/auth/demo/session", json={"sub": "u-aud-01"}).status_code == 404


def test_mode_demo_exige_dev_et_selecteur_actif():
    assert mode_demo({"SGA_ENV": "dev", "SGA_DEMO_SELECTOR": "1"})
    assert not mode_demo({"SGA_ENV": "dev", "SGA_DEMO_SELECTOR": "0"})
    assert not mode_demo({"SGA_ENV": "dev"})
    assert not mode_demo({"SGA_ENV": "prod", "SGA_DEMO_SELECTOR": "1"})
    assert not mode_demo({"SGA_ENV": "test", "SGA_DEMO_SELECTOR": "1"})
    assert not mode_demo({})


def test_une_application_construite_hors_developpement_n_expose_pas_la_demo():
    for env in ({}, {"SGA_ENV": "prod", "SGA_DEMO_SELECTOR": "1"}, {"SGA_ENV": "dev"}):
        assert "/auth/demo/profils" not in creer_app(demo=mode_demo(env)).openapi()["paths"]
    dev = {"SGA_ENV": "dev", "SGA_DEMO_SELECTOR": "1"}
    assert "/auth/demo/profils" in creer_app(demo=mode_demo(dev)).openapi()["paths"]


# --- AUD : comptes et revue des accès --------------------------------------------------------
def test_aud_liste_les_comptes_les_autres_familles_sont_refusees(api, emetteur, stockage, horloge):
    client = api()
    r = client.get("/aud/comptes", headers=en_tete(emetteur, stockage, horloge, "u-aud-01"))
    assert r.status_code == 200 and len(r.json()) == 4
    r = client.get("/aud/comptes", headers=en_tete(emetteur, stockage, horloge, "u-mkt-01"))
    assert r.status_code == 403
    assert r.json() == {
        "erreur": "acces_refuse", "detail": "Action non autorisée.", "motif": ["famille"],
    }  # fmt: skip
    assert client.get("/aud/comptes").status_code == 401


def test_revocation_par_aud_puis_refus_du_jeton_de_la_cible(
    api, emetteur, stockage, horloge, journal
):
    client = api()
    aud = en_tete(emetteur, stockage, horloge, "u-aud-01")
    cible = en_tete(emetteur, stockage, horloge, "u-mkt-01")
    assert client.get("/moi", headers=cible).status_code == 200
    r = client.post(
        "/aud/comptes/u-mkt-01/revocation", json={"motif": "compte compromis"}, headers=aud
    )
    assert r.status_code == 200 and r.json()["sub"] == "u-mkt-01"
    assert client.get("/moi", headers=cible).json()["erreur"] == "jeton_revoque"  # immédiat
    assert journal.evenements() == ["auth_revocation"]
    avec_mot_de_passe = client.post("/auth/connexion", json=CONNEXION)
    assert avec_mot_de_passe.status_code == 401  # et le compte est bloqué


def test_s1_un_auditeur_ne_se_revoque_pas_lui_meme_par_l_api(api, emetteur, stockage, horloge):
    client = api()
    aud = en_tete(emetteur, stockage, horloge, "u-aud-01")
    r = client.post("/aud/comptes/u-aud-01/revocation", json={"motif": "test"}, headers=aud)
    assert (r.status_code, r.json()["motif"]) == (403, ["sod_violation"])
    assert stockage.compte("u-aud-01").actif


def test_revocation_requete_invalide_ou_cible_inconnue(api, emetteur, stockage, horloge):
    client = api()
    aud = en_tete(emetteur, stockage, horloge, "u-aud-01")
    court = client.post("/aud/comptes/u-mkt-01/revocation", json={"motif": "x"}, headers=aud)
    assert (court.status_code, court.json()["erreur"]) == (422, "requete_invalide")
    inconnu = client.post("/aud/comptes/u-fantome/revocation", json={"motif": "motif"}, headers=aud)
    assert (inconnu.status_code, inconnu.json()["erreur"]) == (404, "compte_inconnu")


def test_revue_des_acces_par_l_api(api, emetteur, stockage, horloge):
    client = api()
    aud = en_tete(emetteur, stockage, horloge, "u-aud-01")
    corps = {"decision": "confirme", "commentaire": "RAS"}
    r = client.post("/aud/revues/2027-T1/u-mkt-01", json=corps, headers=aud)
    assert (r.status_code, r.json()) == (
        200, {"campagne": "2027-T1", "sub": "u-mkt-01", "decision": "confirme"}
    )  # fmt: skip
    lignes = {c["sub"]: c for c in client.get("/aud/revues/2027-T1", headers=aud).json()}
    assert lignes["u-mkt-01"]["decision"] == "confirme" and lignes["u-prd-01"]["decision"] is None
    assert client.post("/aud/revues/2027-T1/u-aud-01", json=corps, headers=aud).status_code == 403
    mauvaise = client.post("/aud/revues/2027-T1/u-mkt-01", json={"decision": "oui"}, headers=aud)
    assert (mauvaise.status_code, mauvaise.json()["erreur"]) == (422, "requete_invalide")


@pytest.mark.parametrize("campagne", ["2027", "2027-T5", "T1-2027", "x", "2027-T1; DROP TABLE"])
def test_le_nom_d_une_campagne_est_borne(api, emetteur, stockage, horloge, campagne):
    aud = en_tete(emetteur, stockage, horloge, "u-aud-01")
    r = api().get(f"/aud/revues/{campagne}", headers=aud)
    assert r.status_code in (404, 422) and "DROP" not in r.text


# --- Les routes de l'ancien pipeline restent en place jusqu'à P6 -----------------------------
def test_health_reste_public(api):
    assert api().get("/health").json() == {"status": "ok"}
