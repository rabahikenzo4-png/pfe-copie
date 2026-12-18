import time
from datetime import UTC, datetime

import pytest

from sga.iam.jwt import AuthError
from sga.iam.models import Mls, Role

from .conftest import PROFILS, make_claims, make_token


@pytest.mark.parametrize("role", list(PROFILS))
def test_jeton_valide_pour_chacun_des_5_profils(verifier, keys, role):
    ident = verifier.verify(make_token(keys.private, make_claims(role)))
    direction, mls = PROFILS[role]
    assert ident.role == Role(role) and ident.mls == Mls(mls)
    assert ident.direction == direction and ident.username == "alice"
    assert ident.valid_until is None


def test_valid_until_lu(verifier, keys):
    claims = make_claims(valid_until="2030-12-31T23:59:59Z")
    ident = verifier.verify(make_token(keys.private, claims))
    assert ident.valid_until == datetime(2030, 12, 31, 23, 59, 59, tzinfo=UTC)


def _refuse(verifier, token, reason):
    with pytest.raises(AuthError) as exc:
        verifier.verify(token)
    assert str(exc.value) == reason


def test_jeton_expire(verifier, keys):
    now = int(time.time())
    token = make_token(keys.private, make_claims(iat=now - 600, exp=now - 10))
    _refuse(verifier, token, "token_expired")


def test_signature_falsifiee(verifier, keys):
    _refuse(verifier, make_token(keys.other), "invalid_token")


def test_payload_altere(verifier, keys):
    h, _p, s = make_token(keys.private).split(".")
    forged = make_token(keys.private, make_claims("Auditeur_Interne")).split(".")[1]
    _refuse(verifier, f"{h}.{forged}.{s}", "invalid_token")


def test_algorithme_none_refuse(verifier):
    _refuse(verifier, make_token(None, algorithm="none"), "unsupported_algorithm")


def test_confusion_hs256_refusee(verifier):
    token = make_token("x" * 64, algorithm="HS256")
    _refuse(verifier, token, "unsupported_algorithm")


def test_mauvais_issuer_et_audience(verifier, keys):
    _refuse(verifier, make_token(keys.private, make_claims(iss="http://evil/realms/sga")),
            "invalid_token")  # fmt: skip
    _refuse(verifier, make_token(keys.private, make_claims(aud="autre-api")), "invalid_token")


@pytest.mark.parametrize("claim", ["exp", "iss", "aud", "sub"])
def test_claims_standards_obligatoires(verifier, keys, claim):
    _refuse(verifier, make_token(keys.private, make_claims(**{claim: None})), "invalid_token")


@pytest.mark.parametrize(
    "over",
    [
        {"role": None}, {"mls": None}, {"direction": None},
        {"role": "Directeur"}, {"mls": "Top-Secret"}, {"direction": ""},
    ],
)  # fmt: skip
def test_claims_metier_invalides(verifier, keys, over):
    _refuse(verifier, make_token(keys.private, make_claims(**over)), "invalid_claims")


def test_valid_until_invalide(verifier, keys):
    _refuse(verifier, make_token(keys.private, make_claims(valid_until="demain")),
            "invalid_valid_until")  # fmt: skip


def test_jeton_malforme(verifier):
    _refuse(verifier, "pas.un.jwt", "malformed_token")
