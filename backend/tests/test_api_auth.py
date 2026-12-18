import time

import pytest
from fastapi.testclient import TestClient

from sga.main import app
from sga.pep.entry import get_verifier

from .conftest import PROFILS, make_claims, make_token


@pytest.fixture
def client(verifier):
    app.dependency_overrides[get_verifier] = lambda: verifier
    yield TestClient(app)
    app.dependency_overrides.clear()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_health_public(client):
    assert client.get("/health").status_code == 200


@pytest.mark.parametrize("role", list(PROFILS))
def test_me_200_pour_les_5_profils(client, keys, role):
    r = client.get("/me", headers=_auth(make_token(keys.private, make_claims(role))))
    assert r.status_code == 200
    body = r.json()
    assert body["role"] == role and body["mls"] == PROFILS[role][1]


def test_me_401_sans_jeton(client):
    r = client.get("/me")
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


def test_me_401_jeton_expire(client, keys):
    now = int(time.time())
    token = make_token(keys.private, make_claims(iat=now - 600, exp=now - 1))
    r = client.get("/me", headers=_auth(token))
    assert r.status_code == 401 and r.json()["detail"] == "token_expired"


def test_me_401_jeton_falsifie(client, keys):
    assert client.get("/me", headers=_auth(make_token(keys.other))).status_code == 401


def test_me_401_algorithme_none(client):
    assert client.get("/me", headers=_auth(make_token(None, algorithm="none"))).status_code == 401
