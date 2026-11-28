"""Identités RH dans Neo4j : projection de l'état midPoint/Keycloak et révocation (ADR 0011).

`(:User {sub, username, active, valid_until, revoked_before})-[:HAS_ROLE]->(:Role)` et
`-[:MEMBER_OF]->(:Direction)`. À chaque synchronisation, les anciennes relations sont retirées
(révocation en cascade côté graphe). `revoked_before` (epoch, secondes) invalide tout jeton émis
avant cet instant : le PEP d'entrée le consulte (fail-closed) pour que la révocation soit immédiate
sans attendre l'expiration du jeton d'accès.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from neo4j import Driver

_APPLY = """
MERGE (u:User {sub: $sub})
SET u.username = $username, u.active = $active, u.valid_until = $valid_until
FOREACH (_ IN CASE WHEN $revoked_before IS NULL THEN [] ELSE [1] END |
    SET u.revoked_before = $revoked_before)
WITH u
OPTIONAL MATCH (u)-[old:HAS_ROLE]->(r:Role) WHERE r.name <> $role
DELETE old
WITH DISTINCT u
OPTIONAL MATCH (u)-[oldd:MEMBER_OF]->(d:Direction) WHERE d.name <> $direction
DELETE oldd
WITH DISTINCT u
MERGE (role:Role {name: $role})
MERGE (u)-[:HAS_ROLE]->(role)
MERGE (dir:Direction {name: $direction})
MERGE (u)-[:MEMBER_OF]->(dir)
"""

_STATE = """
MATCH (u:User {sub: $sub})
OPTIONAL MATCH (u)-[:HAS_ROLE]->(r:Role)
OPTIONAL MATCH (u)-[:MEMBER_OF]->(d:Direction)
RETURN u.active AS active, u.valid_until AS valid_until, u.revoked_before AS revoked_before,
       collect(DISTINCT r.name) AS roles, collect(DISTINCT d.name) AS directions
"""

_REVOKED = "MATCH (u:User {sub: $sub}) RETURN u.revoked_before AS revoked_before"


class GraphIdentityStore:
    def __init__(self, driver: Driver) -> None:
        self._driver = driver

    def apply(
        self,
        sub: str,
        username: str,
        role: str,
        direction: str,
        valid_until: datetime | None,
        active: bool,
        revoked_before: int | None,
    ) -> None:
        with self._driver.session() as session:
            session.run(
                _APPLY, sub=sub, username=username, role=role, direction=direction,
                active=active, revoked_before=revoked_before,
                valid_until=valid_until.isoformat() if valid_until else None,
            ).consume()  # fmt: skip

    def state(self, sub: str) -> dict[str, Any] | None:
        with self._driver.session() as session:
            record = session.run(_STATE, sub=sub).single()
        return dict(record) if record and record["active"] is not None else None

    def revoked_before(self, sub: str) -> int | None:
        """Instant (epoch) avant lequel les jetons de `sub` sont révoqués ; None si jamais."""
        with self._driver.session() as session:
            record = session.run(_REVOKED, sub=sub).single()
        return record["revoked_before"] if record else None
