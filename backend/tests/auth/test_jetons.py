"""Jetons : contenu exact du contrat (docs/contrats/jeton.md) et jeton de rafraîchissement."""

from datetime import UTC, datetime, timedelta

import jwt as pyjwt

from sga.auth.jetons import DUREE_ACCES, DUREE_REFRESH, hacher_refresh, nouveau_refresh

from .conftest import KID, compte

MAINTENANT = datetime(2026, 12, 18, 12, 0, 0, 999_999, tzinfo=UTC)


def decoder(jeton, cles):
    return pyjwt.decode(
        jeton, cles.privee.public_key(), algorithms=["RS256"], audience="sga",
        options={"verify_exp": False, "verify_iat": False},
    )  # fmt: skip


def test_claims_d_un_compte_sans_fin_de_contrat(emetteur):
    claims = emetteur.claims(compte("x"), MAINTENANT)
    iat = int(MAINTENANT.timestamp())
    assert claims.pop("jti")
    assert claims == {
        "iss": "sga-api", "aud": "sga", "sub": "u-mkt-01", "iat": iat, "exp": iat + 900,
        "famille": "MKT", "poste": "RESP_CRM",
    }  # fmt: skip  # ni `produit` ni `valid_until` : absents, pas nuls


def test_produit_present_pour_prd_et_fin_de_contrat_au_format_iso_z(emetteur):
    fin = datetime(2027, 4, 5, tzinfo=UTC)
    c = compte("x", sub="u-prd-01", poste="CDP_EPARGNE", famille="PRD", produit="epargne",
               valid_until=fin)  # fmt: skip
    claims = emetteur.claims(c, MAINTENANT)
    assert claims["produit"] == "epargne"
    assert claims["valid_until"] == "2027-04-05T00:00:00Z"


def test_la_fin_de_contrat_est_normalisee_en_utc(emetteur):
    from datetime import timezone

    fin = datetime(2027, 4, 5, 1, 0, tzinfo=timezone(timedelta(hours=1)))
    assert emetteur.claims(compte("x", valid_until=fin), MAINTENANT)["valid_until"] == (
        "2027-04-05T00:00:00Z"
    )


def test_le_jeton_est_signe_rs256_avec_le_kid(emetteur, cles):
    jetons, _ = emetteur.jetons(compte("x"), MAINTENANT)
    en_tete = pyjwt.get_unverified_header(jetons.acces)
    assert (en_tete["alg"], en_tete["kid"]) == ("RS256", KID)
    assert decoder(jetons.acces, cles)["sub"] == "u-mkt-01"


def test_durees_15_minutes_et_8_heures(emetteur):
    jetons, _ = emetteur.jetons(compte("x"), MAINTENANT)
    assert timedelta(minutes=15) == DUREE_ACCES and timedelta(hours=8) == DUREE_REFRESH
    iat = datetime.fromtimestamp(int(MAINTENANT.timestamp()), UTC)
    assert jetons.acces_expire_le == iat + timedelta(minutes=15)
    assert jetons.refresh_expire_le == MAINTENANT + timedelta(hours=8)


def test_chaque_jeton_a_son_jti(emetteur, cles):
    a, _ = emetteur.jetons(compte("x"), MAINTENANT)
    b, _ = emetteur.jetons(compte("x"), MAINTENANT)
    assert decoder(a.acces, cles)["jti"] != decoder(b.acces, cles)["jti"]
    assert a.refresh != b.refresh


def test_le_refresh_est_opaque_et_seul_son_hache_est_conserve(emetteur):
    jetons, hache = emetteur.jetons(compte("x"), MAINTENANT)
    assert len(jetons.refresh) >= 43 and "." not in jetons.refresh  # 256 bits, pas un JWT
    assert hache == hacher_refresh(jetons.refresh) and len(hache) == 32
    assert jetons.refresh.encode() not in hache


def test_nouveau_refresh_unique():
    assert len({nouveau_refresh() for _ in range(50)}) == 50
