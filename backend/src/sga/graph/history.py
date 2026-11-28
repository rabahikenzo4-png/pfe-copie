"""Historique des requêtes dans Neo4j : projection reconstructible depuis le journal d'audit."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from typing import Any

from neo4j import Driver

from sga.audit.chain import EVENT_PDP_DECISION, Entry

_RECORD = """
MERGE (u:User {sub: $sub})
SET u.username = $username, u.last_seen = $at
WITH u
OPTIONAL MATCH (u)-[old:HAS_ROLE]->(o:Role) WHERE o.name <> $role
DELETE old
WITH DISTINCT u
MERGE (r:Role {name: $role})
MERGE (u)-[:HAS_ROLE]->(r)
MERGE (d:Direction {name: $direction})
MERGE (u)-[:MEMBER_OF]->(d)
MERGE (q:Query {audit_seq: $seq})
SET q.at = $at, q.aggregated = $aggregated, q.cohort_size = $cohort_size,
    q.verdict = $verdict, q.columns = $columns
MERGE (u)-[:ISSUED]->(q)
WITH q
UNWIND $columns AS cn
MATCH (c:Column {name: cn})
MERGE (q)-[:REQUESTED]->(c)
"""

_RECENT = """
MATCH (:User {sub: $sub})-[:ISSUED]->(q:Query)
RETURN q.audit_seq AS seq, q.at AS at, q.verdict AS verdict, q.columns AS columns,
       q.aggregated AS aggregated, q.cohort_size AS cohort_size
ORDER BY q.at DESC, q.audit_seq DESC LIMIT $limit
"""


class GraphHistory:
    def __init__(self, driver: Driver) -> None:
        self._driver = driver

    def record(self, seq: int, payload: Mapping[str, Any]) -> None:
        """Enregistre une décision (payload = charge utile de l'entrée d'audit `seq`)."""
        req, ident = payload["request"], payload["request"]["identity"]
        with self._driver.session() as session:
            session.run(
                _RECORD,
                sub=ident["sub"], username=ident["username"], role=ident["role"],
                direction=ident["direction"], at=req["at"], seq=seq,
                aggregated=req["aggregated"], cohort_size=req["cohort_size"],
                verdict=payload["decision"]["verdict"], columns=list(req["columns"]),
            ).consume()  # fmt: skip

    def recent(self, sub: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._driver.session() as session:
            return [dict(r) for r in session.run(_RECENT, sub=sub, limit=limit)]

    def rebuild(self, entries: Iterable[Entry]) -> int:
        """Reconstruit l'historique depuis le journal d'audit (idempotent)."""
        count = 0
        for entry in entries:
            if entry.event_type == EVENT_PDP_DECISION:
                self.record(entry.seq, json.loads(entry.payload))
                count += 1
        return count
