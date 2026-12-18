"""Registre de révocation dans Neo4j : solution transitoire (refonte v2, phase P0).

`(:User {sub, revoked_before})` : `revoked_before` (epoch, secondes) invalide tout jeton émis
avant cet instant. Le PEP d'entrée le consulte (fail-closed) pour que la révocation soit immédiate.

L'écriture (projection midPoint et Keycloak) a été supprimée avec l'IAM lourd. La phase P3
remplace ce registre par la table `iam.revocation` de PostgreSQL (ADR 0016 et 0019), puis
supprime ce module.
"""

from __future__ import annotations

from neo4j import Driver

_REVOKED = "MATCH (u:User {sub: $sub}) RETURN u.revoked_before AS revoked_before"


class GraphIdentityStore:
    def __init__(self, driver: Driver) -> None:
        self._driver = driver

    def revoked_before(self, sub: str) -> int | None:
        """Instant (epoch) avant lequel les jetons de `sub` sont révoqués ; None si jamais."""
        with self._driver.session() as session:
            record = session.run(_REVOKED, sub=sub).single()
        return record["revoked_before"] if record else None
