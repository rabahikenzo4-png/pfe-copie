"""Intégration Keycloak réel : nécessite SGA_TEST_KEYCLOAK_URL (ex. http://localhost:8080)."""

import os
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from sga.iam.jwt import JwtVerifier, OidcSettings
from sga.main import app
from sga.pep.entry import get_verifier

from ..conftest import PROFILS

pytestmark = pytest.mark.integration

USERS = {
    "Analyste_Marketing": "analyste.marketing",
    "Data_Scientist": "data.scientist",
    "Product_Owner": "product.owner",
    "Data_Engineer": "data.engineer",
    "Auditeur_Interne": "auditeur.interne",
}


@pytest.fixture(scope="module")
def kc():
    base = os.environ.get("SGA_TEST_KEYCLOAK_URL")
    if not base:
        pytest.skip("SGA_TEST_KEYCLOAK_URL non défini")
    try:
        httpx.get(f"{base}/realms/sga", timeout=5).raise_for_status()
    except httpx.HTTPError as exc:
        pytest.skip(f"Keycloak injoignable : {exc}")
    return base


@pytest.fixture(scope="module")
def client(kc):
    issuer = os.environ.get("SGA_TEST_ISSUER", f"{kc}/realms/sga")
    verifier = JwtVerifier(OidcSettings(issuer=issuer, audience="sga-api"))
    app.dependency_overrides[get_verifier] = lambda: verifier
    yield TestClient(app)
    app.dependency_overrides.clear()


def token(kc, username, client_id="sga-test", password=None):
    r = httpx.post(
        f"{kc}/realms/sga/protocol/openid-connect/token",
        data={
            "grant_type": "password",
            "client_id": client_id,
            "username": username,
            "password": password or os.environ.get("SGA_KC_USER_PASSWORD", "change-me"),
        },
        timeout=10,
    )
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _get(client, tok):
    return client.get("/me", headers={"Authorization": f"Bearer {tok}"})


@pytest.mark.parametrize("role", list(USERS))
def test_jetons_reels_des_5_profils(kc, client, role):
    r = _get(client, token(kc, USERS[role]))
    assert r.status_code == 200, r.text
    body = r.json()
    direction, mls = PROFILS[role]
    assert (body["role"], body["direction"], body["mls"]) == (role, direction, mls)
    assert body["username"] == USERS[role]


def test_mauvais_mot_de_passe_refuse(kc):
    r = httpx.post(
        f"{kc}/realms/sga/protocol/openid-connect/token",
        data={"grant_type": "password", "client_id": "sga-test",
              "username": "data.scientist", "password": "mauvais"},
        timeout=10,
    )  # fmt: skip
    assert r.status_code == 401


def test_jeton_altere_401(kc, client):
    h, p, s = token(kc, "data.scientist").split(".")
    flipped = ("A" if s[0] != "A" else "B") + s[1:]
    assert _get(client, f"{h}.{p}.{flipped}").status_code == 401


def test_jeton_expire_401(kc, client):
    tok = token(kc, "data.scientist", client_id="sga-test-short")
    assert _get(client, tok).status_code == 200
    time.sleep(6.5)
    r = _get(client, tok)
    assert r.status_code == 401 and r.json()["detail"] == "token_expired"
