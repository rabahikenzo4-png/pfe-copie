"""Historique des groupes libérés dans Neo4j (anti-inférence, ADR 0010).

`(:User)-[:ISSUED]->(:Query {audit_seq})-[:RELEASED]->(:Group {ord, bits, size, released_at})`.
`bits` est le bitset en hexadécimal. Seules les requêtes **libérées** y figurent. Contrairement à
l'historique des décisions (`GraphHistory`), ces nœuds ne sont PAS reconstructibles depuis le
journal d'audit seul : ils exigent de rejouer les `sql_executed` sur des données statiques.
Les groupes plus vieux que la rétention sont purgés à chaque écriture.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from neo4j import Driver

from sga.tools.inference import DEFAULT_RETENTION, Group, StoredGroup

_RELEASE = """
MERGE (u:User {sub: $sub})
MERGE (q:Query {audit_seq: $seq})
MERGE (u)-[:ISSUED]->(q)
WITH q
UNWIND $groups AS g
MERGE (q)-[:RELEASED]->(gr:Group {ord: g.ord})
SET gr.bits = g.bits, gr.size = g.size, gr.released_at = $at
"""

_RELEASED = """
MATCH (:User {sub: $sub})-[:ISSUED]->(q:Query)-[:RELEASED]->(g:Group)
WHERE g.released_at >= $since
RETURN g.bits AS bits, g.size AS size, q.audit_seq AS seq
"""

_PURGE = "MATCH (g:Group) WHERE g.released_at < $before DETACH DELETE g"


def _epoch(moment: datetime) -> float:
    return moment.timestamp()


class GraphReleaseHistory:
    def __init__(self, driver: Driver, retention=DEFAULT_RETENTION) -> None:
        self._driver, self._retention = driver, retention

    def released(self, sub: str, since: datetime) -> list[StoredGroup]:
        with self._driver.session() as session:
            records = session.run(_RELEASED, sub=sub, since=_epoch(since))
            return [StoredGroup(int(r["bits"], 16), r["size"], r["seq"]) for r in records]

    def release(self, sub: str, audit_seq: int, at: datetime, groups: Sequence[Group]) -> None:
        rows = [
            {"ord": i, "bits": format(g.bits, "x"), "size": g.size} for i, g in enumerate(groups)
        ]
        with self._driver.session() as session:
            session.run(_RELEASE, sub=sub, seq=audit_seq, groups=rows, at=_epoch(at)).consume()
            session.run(_PURGE, before=_epoch(at - self._retention)).consume()
