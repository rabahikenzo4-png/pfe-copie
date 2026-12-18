"""Client REST d'Evolveum midPoint 4.8 (source de vérité des identités, ADR 0011).

midPoint porte les utilisateurs, leurs affectations (un rôle `RoleType` du profil métier et une
unité `OrgType` pour la direction) et leur activation (`administrativeStatus`, `validTo` = fin de
validité d'un CDD). Les formats ont été validés contre une instance 4.8.15 réelle.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx


class MidpointError(Exception):
    """midPoint injoignable ou réponse inattendue (le provisionnement s'arrête, fail-closed)."""


@dataclass(frozen=True)
class MidpointUser:
    oid: str
    name: str
    first_name: str
    last_name: str
    role: str | None  # nom du RoleType affecté (profil métier)
    direction: str | None  # nom de l'OrgType affecté
    admin_status: str  # enabled | disabled | archived
    valid_to: datetime | None


@dataclass
class Catalog:
    """Objets de référence : nom -> OID (rôles métier et directions)."""

    roles: dict[str, str] = field(default_factory=dict)
    directions: dict[str, str] = field(default_factory=dict)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(raw: str | None) -> datetime | None:
    if raw is None:
        return None
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def _ref(oid: str, kind: str) -> dict[str, Any]:
    return {"targetRef": {"oid": oid, "type": kind}}


class MidpointClient:
    def __init__(
        self,
        base_url: str,
        user: str,
        password: str,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 15.0,
    ) -> None:
        self._http = httpx.Client(
            base_url=base_url.rstrip("/") + "/ws/rest",
            auth=(user, password),
            headers={"Accept": "application/json"},
            timeout=timeout,
            transport=transport,
        )
        self._catalog: Catalog | None = None

    # -- HTTP -----------------------------------------------------------------------------
    def _call(self, method: str, path: str, expect: tuple[int, ...], body: Any = None):
        try:
            response = self._http.request(method, path, json=body)
        except httpx.HTTPError as exc:
            raise MidpointError(f"{type(exc).__name__}: {exc}") from exc
        if response.status_code not in expect:
            raise MidpointError(f"HTTP {response.status_code} sur {method} {path}")
        return response

    def _search(self, kind: str, name: str) -> list[dict[str, Any]]:
        query = {"query": {"filter": {"text": 'name = "' + name.replace('"', '\\"') + '"'}}}
        data = self._call("POST", f"/{kind}/search", (200,), query).json()
        # Zéro résultat : pas de clé `object` interne ; un seul résultat : liste ou objet.
        found = data.get("object", {}).get("object", [])
        return found if isinstance(found, list) else [found]

    def _create(self, kind: str, wrapper: str, body: Mapping[str, Any]) -> str:
        response = self._call("POST", f"/{kind}", (201,), {wrapper: body})
        return response.headers["Location"].rsplit("/", 1)[-1]

    # -- catalogue ------------------------------------------------------------------------
    def ensure_catalog(self, roles: Iterable[str], directions: Iterable[str]) -> Catalog:
        """Crée (si absents) les rôles métier et unités de direction ; idempotent."""
        catalog = Catalog()
        for name in roles:
            found = self._search("roles", name)
            catalog.roles[name] = (
                found[0]["oid"]
                if found
                else self._create("roles", "role", {"name": name, "identifier": name})
            )
        for name in directions:
            found = self._search("orgs", name)
            catalog.directions[name] = (
                found[0]["oid"]
                if found
                else self._create("orgs", "org", {"name": name, "displayName": name})
            )
        self._catalog = catalog
        return catalog

    @property
    def catalog(self) -> Catalog:
        if self._catalog is None:
            raise MidpointError("catalogue non initialisé (ensure_catalog)")
        return self._catalog

    # -- utilisateurs ---------------------------------------------------------------------
    def find_user(self, username: str) -> MidpointUser | None:
        found = self._search("users", username)
        return self._to_user(found[0]) if found else None

    def users(self) -> list[MidpointUser]:
        data = self._call("POST", "/users/search", (200,), {"query": {}}).json()
        found = data.get("object", {}).get("object", [])
        found = found if isinstance(found, list) else [found]
        return [self._to_user(u) for u in found if u.get("name") != "administrator"]

    def _assignments(self, role: str, direction: str) -> list[dict[str, Any]]:
        cat = self.catalog
        return [_ref(cat.roles[role], "RoleType"), _ref(cat.directions[direction], "OrgType")]

    def create_user(
        self,
        username: str,
        first_name: str,
        last_name: str,
        role: str,
        direction: str,
        valid_to: datetime | None,
    ) -> str:
        activation: dict[str, Any] = {"administrativeStatus": "enabled"}
        if valid_to is not None:
            activation["validTo"] = _iso(valid_to)
        return self._create(
            "users", "user",
            {"name": username, "givenName": first_name, "familyName": last_name,
             "fullName": f"{first_name} {last_name}", "activation": activation,
             "assignment": self._assignments(role, direction)},
        )  # fmt: skip

    def _patch(self, oid: str, deltas: list[dict[str, Any]]) -> None:
        body = {"objectModification": {"itemDelta": deltas}}
        self._call("PATCH", f"/users/{oid}", (204,), body)

    def reassign(self, oid: str, role: str, direction: str) -> None:
        """Remplace TOUTES les affectations : l'ancien rôle et l'ancienne direction sont retirés."""
        self._patch(oid, [{"modificationType": "replace", "path": "assignment",
                           "value": self._assignments(role, direction)}])  # fmt: skip

    def set_activation(self, oid: str, status: str, valid_to: datetime | None) -> None:
        deltas = [{"modificationType": "replace", "path": "activation/administrativeStatus",
                   "value": status}]  # fmt: skip
        if valid_to is not None:
            deltas.append({"modificationType": "replace", "path": "activation/validTo",
                           "value": _iso(valid_to)})  # fmt: skip
        self._patch(oid, deltas)

    def delete_user(self, oid: str) -> None:
        self._call("DELETE", f"/users/{oid}", (204,))

    # -- lecture d'état ---------------------------------------------------------------------
    def _to_user(self, raw: Mapping[str, Any]) -> MidpointUser:
        by_role = {oid: name for name, oid in self.catalog.roles.items()}
        by_dir = {oid: name for name, oid in self.catalog.directions.items()}
        assigned = [a.get("targetRef", {}).get("oid") for a in raw.get("assignment", [])]
        activation = raw.get("activation", {})
        return MidpointUser(
            oid=raw["oid"],
            name=raw["name"],
            first_name=raw.get("givenName", ""),
            last_name=raw.get("familyName", ""),
            role=next((by_role[o] for o in assigned if o in by_role), None),
            direction=next((by_dir[o] for o in assigned if o in by_dir), None),
            admin_status=activation.get("administrativeStatus", "enabled"),
            valid_to=_parse(activation.get("validTo")),
        )
