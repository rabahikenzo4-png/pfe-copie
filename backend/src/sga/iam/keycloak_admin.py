"""Client de l'API d'administration Keycloak (compte de service `sga-provisioning`, ADR 0011).

Ne fait que ce dont le provisionnement a besoin : retrouver/créer/mettre à jour un utilisateur
(attributs `role`, `direction`, `mls`, `valid_until` lus par les mappers du jeton), le désactiver et
**révoquer ses sessions**. Aucune donnée client ici.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

import httpx

ATTRIBUTES = ("role", "direction", "mls", "valid_until")


class KeycloakAdminError(Exception):
    """Keycloak injoignable ou réponse inattendue (fail-closed)."""


class KeycloakAdmin:
    def __init__(
        self,
        base_url: str,
        client_secret: str,
        *,
        realm: str = "sga",
        client_id: str = "sga-provisioning",
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.realm, self.client_id, self._secret = realm, client_id, client_secret
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport
        )
        self._token: str | None = None
        self._expires = 0.0

    # -- HTTP -----------------------------------------------------------------------------
    def _bearer(self) -> str:
        if self._token is None or time.monotonic() >= self._expires:
            try:
                response = self._http.post(
                    f"/realms/{self.realm}/protocol/openid-connect/token",
                    data={"grant_type": "client_credentials", "client_id": self.client_id,
                          "client_secret": self._secret},
                )  # fmt: skip
                response.raise_for_status()
                body = response.json()
                self._token = body["access_token"]
                self._expires = time.monotonic() + max(int(body.get("expires_in", 60)) - 10, 1)
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                raise KeycloakAdminError(f"jeton de service refusé : {exc}") from exc
        return self._token  # type: ignore[return-value]

    def _call(self, method: str, path: str, expect: tuple[int, ...], **kw: Any) -> httpx.Response:
        try:
            response = self._http.request(
                method, f"/admin/realms/{self.realm}{path}",
                headers={"Authorization": f"Bearer {self._bearer()}"}, **kw,
            )  # fmt: skip
        except httpx.HTTPError as exc:
            raise KeycloakAdminError(f"{type(exc).__name__}: {exc}") from exc
        if response.status_code not in expect:
            raise KeycloakAdminError(f"HTTP {response.status_code} sur {method} {path}")
        return response

    # -- utilisateurs ---------------------------------------------------------------------
    def find_user(self, username: str) -> dict[str, Any] | None:
        users = self._call("GET", "/users", (200,), params={"username": username, "exact": "true"})
        found = users.json()
        return found[0] if found else None

    @staticmethod
    def attributes_of(user: Mapping[str, Any]) -> dict[str, str]:
        raw = user.get("attributes") or {}
        return {k: raw[k][0] for k in ATTRIBUTES if raw.get(k)}

    def upsert_user(
        self,
        username: str,
        first_name: str,
        last_name: str,
        attributes: Mapping[str, str],
        enabled: bool,
    ) -> tuple[str, dict[str, Any] | None]:
        """Crée ou met à jour l'utilisateur. Retourne (identifiant, état précédent ou None)."""
        previous = self.find_user(username)
        body = {
            "username": username, "firstName": first_name, "lastName": last_name,
            "email": f"{username}@sga.test", "emailVerified": True, "enabled": enabled,
            "attributes": {k: [v] for k, v in attributes.items()},
        }  # fmt: skip
        if previous is None:
            response = self._call("POST", "/users", (201,), json=body)
            return response.headers["Location"].rsplit("/", 1)[-1], None
        self._call("PUT", f"/users/{previous['id']}", (204,), json=body)
        return previous["id"], previous

    def logout(self, user_id: str) -> None:
        """Révoque toutes les sessions (et jetons de rafraîchissement) de l'utilisateur."""
        self._call("POST", f"/users/{user_id}/logout", (204,))

    def sessions(self, user_id: str) -> int:
        return len(self._call("GET", f"/users/{user_id}/sessions", (200,)).json())

    def set_password(self, user_id: str, password: str) -> None:
        """Mot de passe initial (tests et amorçage de développement uniquement)."""
        self._call(
            "PUT", f"/users/{user_id}/reset-password", (204,),
            json={"type": "password", "value": password, "temporary": False},
        )  # fmt: skip

    def delete_user(self, user_id: str) -> None:
        self._call("DELETE", f"/users/{user_id}", (204,))
