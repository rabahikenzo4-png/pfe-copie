import time
from datetime import UTC, datetime

import pytest

from sga.iam.jwt import AuthError, _parse_valid_until

from .conftest import make_claims, make_token


def test_jeton_valide_rend_les_claims(verifier, keys):
    claims = verifier.verify_claims(make_token(keys.private, make_claims(famille="DIR")))
    assert claims["sub"] == "u-1" and claims["famille"] == "DIR"


def _refuse(verifier, token, reason):
    with pytest.raises(AuthError) as exc:
        verifier.verify_claims(token)
    assert str(exc.value) == reason


def test_jeton_expire(verifier, keys):
    now = int(time.time())
    token = make_token(keys.private, make_claims(iat=now - 600, exp=now - 10))
    _refuse(verifier, token, "token_expired")


def test_signature_falsifiee(verifier, keys):
    _refuse(verifier, make_token(keys.other), "invalid_token")


def test_payload_altere(verifier, keys):
    h, _p, s = make_token(keys.private).split(".")
    forged = make_token(keys.private, make_claims(sub="u-2")).split(".")[1]
    _refuse(verifier, f"{h}.{forged}.{s}", "invalid_token")


def test_algorithme_none_refuse(verifier):
    _refuse(verifier, make_token(None, algorithm="none"), "unsupported_algorithm")


def test_confusion_hs256_refusee(verifier):
    token = make_token("x" * 64, algorithm="HS256")
    _refuse(verifier, token, "unsupported_algorithm")


def test_mauvais_issuer_et_audience(verifier, keys):
    _refuse(verifier, make_token(keys.private, make_claims(iss="http://evil/sga-api")),
            "invalid_token")  # fmt: skip
    _refuse(verifier, make_token(keys.private, make_claims(aud="autre-api")), "invalid_token")


@pytest.mark.parametrize("claim", ["exp", "iss", "aud", "sub"])
def test_claims_standards_obligatoires(verifier, keys, claim):
    _refuse(verifier, make_token(keys.private, make_claims(**{claim: None})), "invalid_token")


def test_jeton_malforme(verifier):
    _refuse(verifier, "pas.un.jwt", "malformed_token")


def test_valid_until():
    assert _parse_valid_until(None) is None
    assert _parse_valid_until("2030-12-31T23:59:59Z") == datetime(
        2030, 12, 31, 23, 59, 59, tzinfo=UTC
    )
    assert _parse_valid_until("2030-12-31T23:59:59").tzinfo is UTC
    for bad in ("demain", 12):
        with pytest.raises(AuthError, match="invalid_valid_until"):
            _parse_valid_until(bad)
