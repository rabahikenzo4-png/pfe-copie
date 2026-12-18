"""PEP d'entrée : chaque contrôle du jeton, dans l'ordre du contrat (docs/contrats/jeton.md, 4)."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import jwt as pyjwt
import pytest

from sga.auth.controle import Controleur
from sga.auth.erreurs import ErreurApi
from sga.auth.jetons import Emetteur
from sga.iam.jwt import AuthUnavailable, JwtVerifier, OidcSettings

from .conftest import KID, MOT_DE_PASSE, autre_cle, claims_valides, fabriquer_jeton

TOUTES = {"DIR", "MKT", "PRD", "DAT", "AUD"}


def jeton_pour(emetteur, stockage, horloge, sub="u-mkt-01") -> str:
    return emetteur.jetons(stockage.compte(sub), horloge())[0].acces


def refus(controleur, jeton) -> ErreurApi:
    with pytest.raises(ErreurApi) as exc:
        controleur.authentifier(jeton)
    return exc.value


# --- Jeton valide ------------------------------------------------------------
def test_jeton_valide_donne_le_principal_de_la_base(controleur, emetteur, stockage, horloge):
    p = controleur.authentifier(jeton_pour(emetteur, stockage, horloge))
    assert (p.sub, p.famille, p.poste, p.produit, p.valid_until) == (
        "u-mkt-01",
        "MKT",
        "RESP_CRM",
        None,
        None,
    )


def test_principal_prd_avec_produit_et_fin_de_contrat(controleur, emetteur, stockage, horloge):
    fin = horloge() + timedelta(days=30)
    stockage.mettre_a_jour_compte(replace(stockage.compte("u-prd-01"), valid_until=fin), horloge())
    p = controleur.authentifier(jeton_pour(emetteur, stockage, horloge, "u-prd-01"))
    assert (p.famille, p.produit, p.valid_until) == ("PRD", "epargne", fin)


# --- 1 : jeton présent ------------------------------------------------------------
@pytest.mark.parametrize("jeton", [None, ""])
def test_jeton_absent(controleur, jeton):
    e = refus(controleur, jeton)
    assert (e.statut, e.erreur) == (401, "jeton_absent")
    assert e.entetes == {"WWW-Authenticate": "Bearer"}


# --- 2 et 3 : en-tête, signature, claims standard --------------------------------------------
def test_jeton_illisible(controleur):
    assert refus(controleur, "ceci.n-est-pas.un-jeton").erreur == "jeton_invalide"


def test_algorithmes_interdits(controleur, cles, emetteur, stockage, horloge):
    claims = claims_valides(emetteur, stockage.compte("u-mkt-01"), horloge)
    assert (
        refus(controleur, pyjwt.encode(claims, None, algorithm="none")).erreur == "jeton_invalide"
    )
    hs256 = pyjwt.encode(claims, "secret-partage-de-test-assez-long", "HS256", headers={"kid": KID})
    assert refus(controleur, hs256).erreur == "jeton_invalide"


def test_signature_d_une_autre_cle(controleur, cles, emetteur, stockage, horloge):
    claims = claims_valides(emetteur, stockage.compte("u-mkt-01"), horloge)
    faux = fabriquer_jeton(cles, claims, cle=autre_cle())
    assert refus(controleur, faux).erreur == "jeton_invalide"


@pytest.mark.parametrize("kid", ["inconnu", None], ids=["kid_inconnu", "sans_kid"])
def test_kid_inconnu_ou_absent(controleur, cles, emetteur, stockage, horloge, kid):
    claims = claims_valides(emetteur, stockage.compte("u-mkt-01"), horloge)
    assert refus(controleur, fabriquer_jeton(cles, claims, kid=kid)).erreur == "jeton_invalide"


@pytest.mark.parametrize("surcharge", [{"iss": "autre"}, {"aud": "autre"}], ids=["iss", "aud"])
def test_emetteur_et_audience_attendus(controleur, cles, emetteur, stockage, horloge, surcharge):
    claims = claims_valides(emetteur, stockage.compte("u-mkt-01"), horloge, **surcharge)
    assert refus(controleur, fabriquer_jeton(cles, claims)).erreur == "jeton_invalide"


def test_jeton_expire(controleur, cles, emetteur, stockage, horloge):
    maintenant = int(datetime.now(UTC).timestamp())
    claims = claims_valides(
        emetteur, stockage.compte("u-mkt-01"), horloge, iat=maintenant - 1000, exp=maintenant - 100
    )
    assert refus(controleur, fabriquer_jeton(cles, claims)).erreur == "jeton_expire"


def test_claim_obligatoire_manquant(controleur, cles, emetteur, stockage, horloge):
    claims = claims_valides(emetteur, stockage.compte("u-mkt-01"), horloge, exp=...)
    assert refus(controleur, fabriquer_jeton(cles, claims)).erreur == "jeton_invalide"


def test_le_verificateur_est_injoignable_503(stockage, horloge, emetteur):
    def provider(_):
        raise AuthUnavailable("jwks_unreachable")

    c = Controleur(JwtVerifier(OidcSettings("sga-api", "sga"), provider), stockage, TOUTES,
                   horloge=horloge)  # fmt: skip
    e = refus(c, jeton_pour(emetteur, stockage, horloge))
    assert (e.statut, e.erreur) == (503, "authentification_indisponible")


# --- 4 : claims métier ------------------------------------------------------------
@pytest.mark.parametrize(
    "surcharge",
    [
        {"famille": ...}, {"poste": ...}, {"famille": "ADM"}, {"famille": ""}, {"poste": ""},
        {"sub": ""}, {"produit": "epargne"},  # produit hors PRD
        {"iat": ...}, {"iat": True},
        {"valid_until": "pas une date"}, {"valid_until": 20270405},
    ],
    ids=[
        "sans_famille", "sans_poste", "famille_inconnue", "famille_vide", "poste_vide",
        "sub_vide", "produit_hors_prd", "sans_iat", "iat_booleen", "fin_illisible", "fin_numerique",
    ],
)  # fmt: skip
def test_claims_metier_invalides(controleur, cles, emetteur, stockage, horloge, surcharge):
    claims = claims_valides(emetteur, stockage.compte("u-mkt-01"), horloge, **surcharge)
    assert refus(controleur, fabriquer_jeton(cles, claims)).erreur == "claims_invalides"


@pytest.mark.parametrize(
    "produit", [None, "", 42], ids=["prd_sans_produit", "produit_vide", "numerique"]
)
def test_produit_de_prd_obligatoire_et_bien_forme(
    controleur, cles, emetteur, stockage, horloge, produit
):
    claims = claims_valides(emetteur, stockage.compte("u-prd-01"), horloge, produit=produit)
    claims = {k: v for k, v in claims.items() if v is not None}
    assert refus(controleur, fabriquer_jeton(cles, claims)).erreur == "claims_invalides"


# --- 5 : révocation (immédiate, sans cache) --------------------------------------------------
def test_jeton_emis_avant_la_revocation_refuse(controleur, emetteur, stockage, horloge):
    jeton = jeton_pour(emetteur, stockage, horloge)
    controleur.authentifier(jeton)
    horloge.avancer(seconds=1)
    stockage.revoquer("u-mkt-01", "deconnexion", "systeme", horloge(), desactiver=False)
    e = refus(controleur, jeton)  # immédiat : la révocation n'est jamais mise en cache
    assert (e.statut, e.erreur) == (401, "jeton_revoque")


def test_meme_seconde_que_la_revocation_refuse_seconde_suivante_acceptee(
    controleur, emetteur, stockage, horloge
):
    stockage.revoquer("u-mkt-01", "decision_aud", "u-aud-01", horloge(), desactiver=False)
    assert refus(controleur, jeton_pour(emetteur, stockage, horloge)).erreur == "jeton_revoque"
    horloge.avancer(seconds=1)
    assert controleur.authentifier(jeton_pour(emetteur, stockage, horloge)).sub == "u-mkt-01"


def test_une_revocation_ancienne_ne_touche_pas_un_jeton_recent(
    controleur, emetteur, stockage, horloge
):
    stockage.revoquer("u-mkt-01", "x", "systeme", horloge() - timedelta(hours=1), desactiver=False)
    assert controleur.authentifier(jeton_pour(emetteur, stockage, horloge))


def test_la_revocation_d_un_compte_ne_touche_pas_les_autres(
    controleur, emetteur, stockage, horloge
):
    stockage.revoquer("u-aud-01", "x", "systeme", horloge(), desactiver=False)
    assert controleur.authentifier(jeton_pour(emetteur, stockage, horloge, "u-prd-01"))


# --- 6 : compte, fin de contrat ------------------------------------------------------------
def test_compte_supprime_ou_desactive(controleur, emetteur, stockage, horloge):
    jeton = jeton_pour(emetteur, stockage, horloge)
    stockage.desactiver("u-mkt-01", "systeme", "depart", horloge())
    horloge.avancer(seconds=31)  # au-delà du cache
    assert refus(controleur, jeton).erreur == "compte_inactif"
    del stockage._comptes["u-mkt-01"]
    assert refus(controleur, jeton).erreur == "compte_inactif"


def test_fin_de_contrat_borne_incluse(controleur, emetteur, stockage, horloge):
    fin = horloge() + timedelta(seconds=40)
    stockage.mettre_a_jour_compte(replace(stockage.compte("u-mkt-01"), valid_until=fin), horloge())
    jeton = jeton_pour(emetteur, stockage, horloge)
    horloge.avancer(seconds=40)  # exactement la borne : encore valide
    assert controleur.authentifier(jeton).sub == "u-mkt-01"
    horloge.avancer(seconds=1)
    e = refus(controleur, jeton)
    assert (e.statut, e.erreur) == (401, "contrat_expire")


# --- 7 : cohérence avec la base ------------------------------------------------------------
@pytest.mark.parametrize(
    "changement",
    [{"poste": "RESP_SEGMENTATION"}, {"famille": "DIR", "poste": "DIR_RETAIL"}],
    ids=["autre_poste", "autre_famille"],
)
def test_claims_perimes_apres_un_changement_de_poste(
    controleur, emetteur, stockage, horloge, changement
):
    jeton = jeton_pour(emetteur, stockage, horloge)
    stockage.mettre_a_jour_compte(replace(stockage.compte("u-mkt-01"), **changement), horloge())
    horloge.avancer(seconds=31)
    e = refus(controleur, jeton)
    assert (e.statut, e.erreur) == (401, "claims_perimes")


def test_claims_perimes_quand_le_produit_change(controleur, emetteur, stockage, horloge):
    jeton = jeton_pour(emetteur, stockage, horloge, "u-prd-01")
    stockage.mettre_a_jour_compte(
        replace(stockage.compte("u-prd-01"), poste="CDP_PPI", produit="ppi"), horloge()
    )
    horloge.avancer(seconds=31)
    assert refus(controleur, jeton).erreur == "claims_perimes"


# --- Cache de 30 secondes sur l'état du compte -----------------------------------------------
def test_etat_du_compte_mis_en_cache_30_secondes(
    controleur, emetteur, stockage, horloge, monkeypatch
):
    lectures = []
    reel = stockage.compte
    monkeypatch.setattr(stockage, "compte", lambda sub: lectures.append(sub) or reel(sub))
    jeton = jeton_pour(emetteur, stockage, horloge)
    lectures.clear()
    controleur.authentifier(jeton)
    controleur.authentifier(jeton)
    assert lectures == ["u-mkt-01"]  # une seule lecture pour deux requêtes
    horloge.avancer(seconds=29)
    controleur.authentifier(jeton)
    assert len(lectures) == 1
    horloge.avancer(seconds=1)
    controleur.authentifier(jeton)
    assert len(lectures) == 2


def test_un_compte_desactive_reste_servi_au_plus_30_secondes_sauf_revocation(
    controleur, emetteur, stockage, horloge
):
    jeton = jeton_pour(emetteur, stockage, horloge)
    controleur.authentifier(jeton)
    stockage.desactiver("u-mkt-01", "systeme", "depart", horloge())
    assert controleur.authentifier(jeton)  # encore en cache, c'est la limite documentée
    horloge.avancer(seconds=1)
    stockage.revoquer("u-mkt-01", "x", "systeme", horloge(), desactiver=False)
    assert refus(controleur, jeton).erreur == "jeton_revoque"  # la révocation, elle, est immédiate


# --- Base injoignable : 503, jamais d'accès au bénéfice du doute -----------------------------
def test_base_injoignable_sur_la_revocation(controleur, emetteur, stockage, horloge, monkeypatch):
    jeton = jeton_pour(emetteur, stockage, horloge)

    def panne(sub):
        raise ConnectionError("base arrêtée")

    monkeypatch.setattr(stockage, "revoque_avant", panne)
    e = refus(controleur, jeton)
    assert (e.statut, e.erreur) == (503, "authentification_indisponible")


def test_base_injoignable_sur_le_compte(controleur, emetteur, stockage, horloge, monkeypatch):
    jeton = jeton_pour(emetteur, stockage, horloge)

    def panne(sub):
        raise ConnectionError("base arrêtée")

    monkeypatch.setattr(stockage, "compte", panne)
    assert refus(controleur, jeton).statut == 503


def test_les_reponses_d_erreur_ne_revelent_rien_d_interne(controleur, emetteur, stockage, horloge):
    for jeton in (None, "x.y.z"):
        corps = refus(controleur, jeton).corps()
        assert set(corps) == {"erreur", "detail"} and "Traceback" not in str(corps)


def test_mot_de_passe_jamais_dans_le_principal(controleur, emetteur, stockage, horloge):
    p = controleur.authentifier(jeton_pour(emetteur, stockage, horloge))
    assert MOT_DE_PASSE not in repr(p) and "argon2" not in repr(p)


def test_emetteur_inutilise_ici(emetteur: Emetteur):
    assert emetteur.issuer == "sga-api"
