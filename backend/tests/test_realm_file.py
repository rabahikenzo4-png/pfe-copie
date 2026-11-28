"""Cohérence de infra/keycloak/realm-sga.json avec le cahier des charges (section 6)."""

import json
from pathlib import Path

import pytest

from .conftest import PROFILS

REALM = json.loads(
    (Path(__file__).resolve().parents[2] / "infra" / "keycloak" / "realm-sga.json").read_text(
        encoding="utf-8"
    )
)


def test_realm_sga():
    assert REALM["realm"] == "sga" and REALM["enabled"] is True


def test_5_utilisateurs_un_par_profil():
    users = REALM["users"]
    assert len(users) == 5
    seen = {}
    for u in users:
        a = u["attributes"]
        seen[a["role"][0]] = (a["direction"][0], a["mls"][0])
    assert seen == PROFILS


def test_mots_de_passe_via_placeholder():
    for u in REALM["users"]:
        assert u["credentials"][0]["value"] == "${SGA_KC_USER_PASSWORD}"


def _clients():
    return {c["clientId"]: c for c in REALM["clients"]}


@pytest.mark.parametrize("cid", ["sga-frontend", "sga-test", "sga-test-short"])
def test_mappers_des_4_claims_et_audience(cid):
    mappers = {m["name"]: m for m in _clients()[cid]["protocolMappers"]}
    for claim in ("role", "direction", "mls", "valid_until"):
        cfg = mappers[claim]["config"]
        assert cfg["claim.name"] == claim and cfg["access.token.claim"] == "true"
    assert mappers["audience-sga-api"]["config"]["included.custom.audience"] == "sga-api"


def test_clients_de_test_seuls_en_mot_de_passe_direct():
    c = _clients()
    assert c["sga-test"]["directAccessGrantsEnabled"] and c["sga-test-short"][
        "directAccessGrantsEnabled"
    ]
    assert not c["sga-frontend"]["directAccessGrantsEnabled"]
    assert c["sga-frontend"]["attributes"]["pkce.code.challenge.method"] == "S256"
    assert c["sga-test-short"]["attributes"]["access.token.lifespan"] == "5"


def test_attributs_sensibles_admin_seulement():
    cfg = REALM["components"]["org.keycloak.userprofile.UserProfileProvider"][0]["config"]
    attrs = {a["name"]: a for a in json.loads(cfg["kc.user.profile.config"][0])["attributes"]}
    for name in ("role", "direction", "mls", "valid_until"):
        assert attrs[name]["permissions"] == {"view": ["admin"], "edit": ["admin"]}
