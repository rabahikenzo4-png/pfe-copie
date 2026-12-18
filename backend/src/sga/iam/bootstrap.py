"""Amorçage idempotent des comptes de service Keycloak de la Phase 8 (ADR 0011).

Crée, dans le realm `sga` **existant** (sans toucher à aucun utilisateur) :
- `sga-hr` : confidentiel, compte de service, audience `sga-api` ; seul client autorisé à appeler
  `POST /hr/instructions` (hors des 5 profils métier) ;
- `sga-provisioning` : confidentiel, compte de service avec les rôles `realm-management`
  (manage-users, view-users, query-users) : utilisé par `sga.iam.keycloak_admin`.
Les secrets viennent de l'environnement, sans valeur par défaut (sga.settings). Relançable.
"""

from __future__ import annotations

import os
import sys
from typing import Any

import httpx

from sga.settings import require_secret

REALM = "sga"
MANAGEMENT_ROLES = ("manage-users", "view-users", "query-users")


def _client_body(client_id: str, secret: str, audience: bool) -> dict[str, Any]:
    body: dict[str, Any] = {
        "clientId": client_id, "enabled": True, "protocol": "openid-connect",
        "publicClient": False, "serviceAccountsEnabled": True, "standardFlowEnabled": False,
        "directAccessGrantsEnabled": False, "implicitFlowEnabled": False, "secret": secret,
        "fullScopeAllowed": not audience, "protocolMappers": [],  # provisioning : rôles du compte
    }  # fmt: skip
    if audience:
        body["protocolMappers"] = [{
            "name": "audience-sga-api", "protocol": "openid-connect",
            "protocolMapper": "oidc-audience-mapper",
            "config": {"included.custom.audience": "sga-api", "access.token.claim": "true",
                       "id.token.claim": "false"},
        }]  # fmt: skip
    return body


def ensure_clients(
    base_url: str, admin_user: str, admin_password: str, hr_secret: str, provisioning_secret: str,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, str]:  # fmt: skip
    """Retourne {client_id: identifiant interne}. Crée ou met à jour (secret compris)."""
    http = httpx.Client(base_url=base_url.rstrip("/"), timeout=15, transport=transport)
    token = http.post(
        "/realms/master/protocol/openid-connect/token",
        data={"grant_type": "password", "client_id": "admin-cli", "username": admin_user,
              "password": admin_password},
    ).raise_for_status().json()["access_token"]  # fmt: skip
    auth = {"Authorization": f"Bearer {token}"}
    admin = f"/admin/realms/{REALM}"

    def get(path: str, **params: Any) -> Any:
        return http.get(admin + path, headers=auth, params=params).raise_for_status().json()

    ids: dict[str, str] = {}
    wanted = (("sga-hr", hr_secret, True), ("sga-provisioning", provisioning_secret, False))
    for client_id, secret, audience in wanted:
        body = _client_body(client_id, secret, audience)
        existing = get("/clients", clientId=client_id)
        if existing:
            ids[client_id] = existing[0]["id"]
            url = f"{admin}/clients/{ids[client_id]}"
            http.put(url, headers=auth, json=body).raise_for_status()
        else:
            created = http.post(f"{admin}/clients", headers=auth, json=body).raise_for_status()
            ids[client_id] = created.headers["Location"].rsplit("/", 1)[-1]

    service_user = get(f"/clients/{ids['sga-provisioning']}/service-account-user")["id"]
    management = get("/clients", clientId="realm-management")[0]["id"]
    roles = [r for r in get(f"/clients/{management}/roles") if r["name"] in MANAGEMENT_ROLES]
    http.post(
        f"{admin}/users/{service_user}/role-mappings/clients/{management}", headers=auth, json=roles
    ).raise_for_status()
    return ids


def main() -> int:
    env = os.environ
    ids = ensure_clients(
        env.get("SGA_KEYCLOAK_URL", "http://localhost:8080"),
        env.get("SGA_KEYCLOAK_ADMIN", "admin"),
        require_secret("SGA_KEYCLOAK_ADMIN_PASSWORD", env),
        require_secret("SGA_HR_CLIENT_SECRET", env),
        require_secret("SGA_PROVISIONING_SECRET", env),
    )
    print(f"clients de service prêts : {sorted(ids)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
