"""Clients midPoint et Keycloak Admin (transport simulé) : formats de requêtes et erreurs."""

import json
from datetime import UTC, datetime

import httpx
import pytest

from sga.iam.keycloak_admin import KeycloakAdmin, KeycloakAdminError
from sga.iam.midpoint import MidpointClient, MidpointError

VALID_TO = datetime(2027, 5, 28, 12, 0, tzinfo=UTC)


class Recorder:
    """Transport scripté : `routes[(méthode, chemin)]` -> réponse ; enregistre les requêtes."""

    def __init__(self, routes):
        self.routes, self.seen = routes, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        is_json = request.headers.get("content-type", "").startswith("application/json")
        body = json.loads(request.content) if request.content and is_json else None
        self.seen.append((request.method, request.url.path, body))
        key = (request.method, request.url.path)
        if key not in self.routes:
            return httpx.Response(404)
        response = self.routes[key]
        return response(body) if callable(response) else response


def midpoint(routes) -> tuple[MidpointClient, Recorder]:
    rec = Recorder(routes)
    client = MidpointClient("http://mp.test/midpoint", "u", "p", transport=httpx.MockTransport(rec))
    return client, rec


R = "/midpoint/ws/rest"
LOC = {"Location": "http://mp.test/midpoint/ws/rest/x/new-oid"}


def found(*objects):
    return httpx.Response(200, json={"object": {"object": list(objects)} if objects else {}})


def test_catalogue_cree_les_objets_manquants_et_reutilise_les_existants():
    routes = {
        ("POST", f"{R}/roles/search"): lambda body: (
            found({"oid": "r-exist"}) if "Data_Engineer" in json.dumps(body) else found()
        ),
        ("POST", f"{R}/roles"): httpx.Response(201, headers=LOC),
        ("POST", f"{R}/orgs/search"): found(),
        ("POST", f"{R}/orgs"): httpx.Response(201, headers=LOC),
    }
    client, rec = midpoint(routes)
    catalog = client.ensure_catalog(["Data_Engineer", "Auditeur_Interne"], ["Pôle X & Y"])
    assert catalog.roles == {"Data_Engineer": "r-exist", "Auditeur_Interne": "new-oid"}
    assert catalog.directions == {"Pôle X & Y": "new-oid"}
    created = [b for m, p, b in rec.seen if m == "POST" and p == f"{R}/roles"]
    assert created == [{"role": {"name": "Auditeur_Interne", "identifier": "Auditeur_Interne"}}]
    assert client.catalog is catalog


def test_catalogue_requis_avant_toute_lecture():
    client, _ = midpoint({})
    with pytest.raises(MidpointError, match="catalogue"):
        _ = client.catalog


def seeded(routes):
    client, rec = midpoint(routes)
    from sga.iam.midpoint import Catalog

    client._catalog = Catalog({"Analyste_Marketing": "r1", "Auditeur_Interne": "r2"},
                              {"Retail": "d1", "Audit": "d2"})  # fmt: skip
    return client, rec


USER = {
    "oid": "u1", "name": "nazim.benali", "givenName": "Nazim", "familyName": "Benali",
    "assignment": [{"targetRef": {"oid": "r1", "type": "c:RoleType"}},
                   {"targetRef": {"oid": "d1", "type": "c:OrgType"}}],
    "activation": {"administrativeStatus": "enabled", "validTo": "2027-05-28T12:00:00Z"},
}  # fmt: skip


def test_lecture_d_un_utilisateur_role_direction_et_fin_de_validite():
    client, _ = seeded({("POST", f"{R}/users/search"): found(USER)})
    user = client.find_user("nazim.benali")
    assert (user.oid, user.role, user.direction) == ("u1", "Analyste_Marketing", "Retail")
    assert user.admin_status == "enabled" and user.valid_to == VALID_TO
    assert (user.first_name, user.last_name) == ("Nazim", "Benali")


def test_utilisateur_sans_affectation_ni_activation_et_resultat_unique_non_liste():
    bare = {"oid": "u2", "name": "x.y", "assignment": [{"targetRef": {"oid": "inconnu"}}, {}]}
    routes = {("POST", f"{R}/users/search"): httpx.Response(200, json={"object": {"object": bare}})}
    client, _ = seeded(routes)
    user = client.find_user("x.y")
    assert (user.role, user.direction) == (None, None)
    assert (user.admin_status, user.valid_to) == ("enabled", None)
    assert (user.first_name, user.last_name) == ("", "")


def test_utilisateur_introuvable_et_liste_sans_administrateur():
    client, _ = seeded({("POST", f"{R}/users/search"): found()})
    assert client.find_user("personne") is None
    admin = {"oid": "a", "name": "administrator"}
    client, _ = seeded({("POST", f"{R}/users/search"): found(admin, USER)})
    assert [u.name for u in client.users()] == ["nazim.benali"]
    unique = httpx.Response(200, json={"object": {"object": USER}})
    client, _ = seeded({("POST", f"{R}/users/search"): unique})
    assert [u.name for u in client.users()] == ["nazim.benali"]


def test_creation_avec_et_sans_fin_de_validite():
    client, rec = seeded({("POST", f"{R}/users"): httpx.Response(201, headers=LOC)})
    oid = client.create_user("nazim.benali", "Nazim", "Benali", "Analyste_Marketing", "Retail",
                             VALID_TO)  # fmt: skip
    body = rec.seen[0][2]["user"]
    assert oid == "new-oid" and body["name"] == "nazim.benali"
    expected = {"administrativeStatus": "enabled", "validTo": "2027-05-28T12:00:00Z"}
    assert body["activation"] == expected
    assert [a["targetRef"]["oid"] for a in body["assignment"]] == ["r1", "d1"]
    client.create_user("a.b", "A", "B", "Auditeur_Interne", "Audit", None)
    assert rec.seen[1][2]["user"]["activation"] == {"administrativeStatus": "enabled"}


def test_modifications_remplacent_les_affectations_et_l_activation():
    client, rec = seeded({("PATCH", f"{R}/users/u1"): httpx.Response(204)})
    client.reassign("u1", "Auditeur_Interne", "Audit")
    delta = rec.seen[0][2]["objectModification"]["itemDelta"][0]
    assert delta["path"] == "assignment" and delta["modificationType"] == "replace"
    assert [a["targetRef"]["oid"] for a in delta["value"]] == ["r2", "d2"]
    client.set_activation("u1", "disabled", VALID_TO)
    deltas = rec.seen[1][2]["objectModification"]["itemDelta"]
    assert [d["path"] for d in deltas] == ["activation/administrativeStatus", "activation/validTo"]
    client.set_activation("u1", "disabled", None)
    assert len(rec.seen[2][2]["objectModification"]["itemDelta"]) == 1


def test_suppression_et_erreurs_http():
    client, _ = seeded({("DELETE", f"{R}/users/u1"): httpx.Response(204)})
    client.delete_user("u1")
    client, _ = seeded({("DELETE", f"{R}/users/u1"): httpx.Response(500)})
    with pytest.raises(MidpointError, match="HTTP 500"):
        client.delete_user("u1")

    def boom(request):
        raise httpx.ConnectError("refusé")

    down = MidpointClient("http://mp.test/midpoint", "u", "p", transport=httpx.MockTransport(boom))
    with pytest.raises(MidpointError, match="ConnectError"):
        down.find_user("x")


# --- Keycloak Admin ---------------------------------------------------------------------------
ADMIN = "/admin/realms/sga"
TOKEN = ("POST", "/realms/sga/protocol/openid-connect/token")


def keycloak(routes) -> tuple[KeycloakAdmin, Recorder]:
    rec = Recorder({TOKEN: httpx.Response(200, json={"access_token": "t", "expires_in": 300}),
                    **routes})  # fmt: skip
    return KeycloakAdmin("http://kc.test", "secret", transport=httpx.MockTransport(rec)), rec


def test_creation_d_utilisateur_attributs_et_activation():
    routes = {("GET", f"{ADMIN}/users"): httpx.Response(200, json=[]),
              ("POST", f"{ADMIN}/users"): httpx.Response(201, headers=LOC)}  # fmt: skip
    kc, rec = keycloak(routes)
    attrs = {"role": "R", "mls": "M"}
    sub, previous = kc.upsert_user("nazim.benali", "Nazim", "Benali", attrs, True)
    assert (sub, previous) == ("new-oid", None)
    body = next(b for m, p, b in rec.seen if m == "POST" and p == f"{ADMIN}/users")
    assert body["attributes"] == {"role": ["R"], "mls": ["M"]} and body["enabled"] is True
    assert body["email"] == "nazim.benali@sga.test"


def test_mise_a_jour_retourne_l_etat_precedent_et_lit_les_attributs():
    existing = {"id": "k1", "enabled": True, "attributes": {"role": ["A"], "valid_until": ["x"],
                                                            "autre": ["y"]}}  # fmt: skip
    routes = {("GET", f"{ADMIN}/users"): httpx.Response(200, json=[existing]),
              ("PUT", f"{ADMIN}/users/k1"): httpx.Response(204)}  # fmt: skip
    kc, rec = keycloak(routes)
    sub, previous = kc.upsert_user("u", "U", "V", {"role": "B"}, False)
    assert sub == "k1" and previous == existing
    assert KeycloakAdmin.attributes_of(previous) == {"role": "A", "valid_until": "x"}
    assert KeycloakAdmin.attributes_of({}) == {}
    put = next(b for m, p, b in rec.seen if m == "PUT")
    assert put["enabled"] is False and put["attributes"] == {"role": ["B"]}


def test_sessions_logout_mot_de_passe_suppression_et_jeton_mis_en_cache():
    routes = {
        ("POST", f"{ADMIN}/users/k1/logout"): httpx.Response(204),
        ("GET", f"{ADMIN}/users/k1/sessions"): httpx.Response(200, json=[{}, {}]),
        ("PUT", f"{ADMIN}/users/k1/reset-password"): httpx.Response(204),
        ("DELETE", f"{ADMIN}/users/k1"): httpx.Response(204),
    }
    kc, rec = keycloak(routes)
    kc.logout("k1")
    assert kc.sessions("k1") == 2
    kc.set_password("k1", "pw")
    kc.delete_user("k1")
    assert sum(1 for m, p, _ in rec.seen if (m, p) == TOKEN) == 1  # jeton réutilisé
    pw = next(b for m, p, b in rec.seen if p.endswith("reset-password"))
    assert pw == {"type": "password", "value": "pw", "temporary": False}


def test_erreurs_keycloak_fail_closed():
    kc, _ = keycloak({("POST", f"{ADMIN}/users/k1/logout"): httpx.Response(403)})
    with pytest.raises(KeycloakAdminError, match="HTTP 403"):
        kc.logout("k1")
    refused = {TOKEN: httpx.Response(401)}
    bad = KeycloakAdmin("http://kc.test", "x", transport=httpx.MockTransport(Recorder(refused)))
    with pytest.raises(KeycloakAdminError, match="jeton de service"):
        bad.find_user("u")

    def boom(request):
        if request.url.path == TOKEN[1]:
            return httpx.Response(200, json={"access_token": "t"})
        raise httpx.ConnectError("refusé")

    down = KeycloakAdmin("http://kc.test", "x", transport=httpx.MockTransport(boom))
    with pytest.raises(KeycloakAdminError, match="ConnectError"):
        down.find_user("u")
