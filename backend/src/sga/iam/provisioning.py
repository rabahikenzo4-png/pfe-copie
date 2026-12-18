"""Provisionnement : midPoint (source de vérité) -> Keycloak et Neo4j (ADR 0011).

`Provisioner.apply(plan)` écrit l'instruction validée dans midPoint, puis `sync` relit l'état réel
de midPoint et le propage : attributs du jeton et état activé/désactivé dans Keycloak, relations
dans Neo4j. **Révocation en cascade** : si le rôle ou la direction change, ou si le compte est
désactivé (départ, fin de CDD), les sessions Keycloak sont révoquées et `revoked_before` est posé
dans Neo4j, ce qui invalide immédiatement les jetons déjà émis (le PEP le vérifie). Les délais
de chaque étape
sont mesurés. Aucune décision d'accès ici : le PDP reste seul juge (UCON via `valid_until`).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from sga.iam.hr_rules import HrPlan
from sga.iam.models import ROLE_MLS, Role


class ProvisioningError(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


class MidpointPort(Protocol):
    def find_user(self, username: str) -> Any: ...
    def users(self) -> list[Any]: ...
    def create_user(self, username, first_name, last_name, role, direction, valid_to) -> str: ...
    def reassign(self, oid: str, role: str, direction: str) -> None: ...
    def set_activation(self, oid: str, status: str, valid_to: datetime | None) -> None: ...


class KeycloakPort(Protocol):
    def upsert_user(
        self, username, first_name, last_name, attributes: Mapping[str, str], enabled: bool
    ) -> tuple[str, dict[str, Any] | None]: ...
    def logout(self, user_id: str) -> None: ...
    @staticmethod
    def attributes_of(user: Mapping[str, Any]) -> dict[str, str]: ...


class GraphPort(Protocol):
    def apply(
        self, sub, username, role, direction, valid_until, active, revoked_before
    ) -> None: ...


@dataclass(frozen=True)
class SyncResult:
    username: str
    sub: str
    role: str | None
    direction: str | None
    enabled: bool
    valid_until: datetime | None
    created: bool
    revoked: bool
    timings: Mapping[str, float] = field(default_factory=dict)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Provisioner:
    def __init__(
        self,
        midpoint: MidpointPort,
        keycloak: KeycloakPort,
        graph: GraphPort,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.midpoint, self.keycloak, self.graph, self.clock = midpoint, keycloak, graph, clock

    # -- écriture dans midPoint (source de vérité) ------------------------------------------
    def apply(self, plan: HrPlan) -> SyncResult:
        t = time.perf_counter()
        existing = self.midpoint.find_user(plan.username)
        if plan.action == "hire":
            if existing is not None:
                raise ProvisioningError("utilisateur_existant", plan.username)
            assert plan.role is not None and plan.direction is not None  # garanti par validate()
            self.midpoint.create_user(
                plan.username, plan.first_name, plan.last_name, plan.role.value, plan.direction,
                plan.valid_until,
            )  # fmt: skip
        elif existing is None:
            raise ProvisioningError("utilisateur_inconnu", plan.username)
        elif plan.action == "mutate":
            assert plan.role is not None and plan.direction is not None
            self.midpoint.reassign(existing.oid, plan.role.value, plan.direction)
        else:  # terminate : désactivation immédiate, la date d'effet est la fin de validité
            self.midpoint.set_activation(existing.oid, "disabled", plan.valid_until)
        written = time.perf_counter() - t
        result = self.sync(plan.username)
        return SyncResult(**{**result.__dict__, "timings": {"midpoint_write": written,
                                                           **result.timings}})  # fmt: skip

    # -- propagation midPoint -> Keycloak + Neo4j -----------------------------------------
    def sync(self, username: str) -> SyncResult:
        now = self.clock()
        t0 = time.perf_counter()
        user = self.midpoint.find_user(username)
        if user is None:
            raise ProvisioningError("utilisateur_inconnu", username)
        t1 = time.perf_counter()
        expired = user.valid_to is not None and user.valid_to <= now
        enabled = user.admin_status == "enabled" and not expired and user.role is not None
        attributes: dict[str, str] = {}
        if user.role is not None and user.direction is not None:
            attributes = {"role": user.role, "direction": user.direction,
                          "mls": ROLE_MLS[Role(user.role)].value}  # fmt: skip
        if user.valid_to is not None:
            attributes["valid_until"] = _iso(user.valid_to)

        sub, previous = self.keycloak.upsert_user(
            username, user.first_name, user.last_name, attributes, enabled
        )
        before = self.keycloak.attributes_of(previous) if previous else {}
        revoked = previous is not None and (
            (previous.get("enabled", True) and not enabled)
            or before.get("role") != attributes.get("role")
            or before.get("direction") != attributes.get("direction")
        )
        if revoked:
            self.keycloak.logout(sub)
        t2 = time.perf_counter()
        revoked_before = int(self.clock().timestamp()) + 1 if revoked else None
        if user.role is not None and user.direction is not None:
            self.graph.apply(sub, username, user.role, user.direction, user.valid_to, enabled,
                             revoked_before)  # fmt: skip
        t3 = time.perf_counter()
        return SyncResult(
            username, sub, user.role, user.direction, enabled, user.valid_to,
            previous is None, revoked,
            {"midpoint_read": t1 - t0, "keycloak": t2 - t1, "graph": t3 - t2, "total": t3 - t0},
        )  # fmt: skip

    def reconcile_expired(self) -> list[SyncResult]:
        """Désactive côté Keycloak et révoque les comptes dont la fin de validité est passée."""
        now = self.clock()
        return [
            self.sync(u.name)
            for u in self.midpoint.users()
            if u.valid_to is not None and u.valid_to <= now
        ]
