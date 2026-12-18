"""Magasins du journal d'audit : PostgreSQL (production) et mémoire (tests unitaires)."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from sga.audit.chain import GENESIS, Entry, canonical_json, compute_hash


@dataclass(frozen=True)
class AppendResult:
    seq: int
    hash: str


class AuditStore(Protocol):
    def append(
        self, actor_sub: str, actor_role: str, event_type: str, payload: Mapping[str, Any]
    ) -> AppendResult: ...

    def entries(self) -> Iterator[Entry]: ...


def _utc_now_text() -> str:
    # Même format que la fonction SQL : YYYY-MM-DDTHH:MM:SS.uuuuuuZ
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class InMemoryAuditStore:
    """Même formule que PostgreSQL ; pour les tests et les calculs hors base."""

    def __init__(self, clock: Callable[[], str] = _utc_now_text) -> None:
        self._clock = clock
        self._entries: list[Entry] = []
        self._lock = threading.Lock()

    def append(
        self, actor_sub: str, actor_role: str, event_type: str, payload: Mapping[str, Any]
    ) -> AppendResult:
        text = canonical_json(payload)
        with self._lock:
            seq = len(self._entries) + 1
            prev = self._entries[-1].hash if self._entries else GENESIS
            ts = self._clock()
            digest = compute_hash(prev, seq, ts, actor_sub, actor_role, event_type, text)
            self._entries.append(
                Entry(seq, ts, actor_sub, actor_role, event_type, text, prev, digest)
            )
        return AppendResult(seq, digest)

    def entries(self) -> Iterator[Entry]:
        return iter(list(self._entries))


class PgAuditStore:
    """Écriture via `audit_append` (rôle sga_audit_writer), lecture par le rôle sga_auditor."""

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def append(
        self, actor_sub: str, actor_role: str, event_type: str, payload: Mapping[str, Any]
    ) -> AppendResult:
        from sga.connexions import connexion

        with connexion(self.dsn) as conn:  # pool (P4) ; validé à la sortie du bloc
            row = conn.execute(
                "SELECT o_seq, o_hash FROM audit_append(%s, %s, %s, %s)",
                (actor_sub, actor_role, event_type, canonical_json(payload)),
            ).fetchone()
        return AppendResult(int(row[0]), row[1])

    def entries(self) -> Iterator[Entry]:
        import psycopg

        with psycopg.connect(self.dsn) as conn, conn.cursor(name="audit_read") as cur:
            cur.execute(
                "SELECT seq, ts, actor_sub, actor_role, event_type, payload, prev_hash, hash "
                "FROM audit_log ORDER BY seq"
            )
            for row in cur:
                yield Entry(*row)
