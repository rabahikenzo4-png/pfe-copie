"""Chaîne de hash du journal d'audit : formule, canonicalisation, vérification (pur Python).

La formule est identique à celle de la fonction SQL `audit_hash`
(infra/postgres/init/06_audit.sql) : sha256 de la concaténation des champs, chacun préfixé
par sa longueur en octets UTF-8.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

GENESIS = "0" * 64
EVENT_PDP_DECISION = "pdp_decision"


@dataclass(frozen=True)
class Entry:
    seq: int
    ts: str
    actor_sub: str
    actor_role: str
    event_type: str
    payload: str
    prev_hash: str
    hash: str


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    entries: int
    head: str  # hash de la dernière entrée (GENESIS si le journal est vide)
    error: str | None = None
    broken_seq: int | None = None


def canonical_json(obj: Mapping[str, Any]) -> str:
    """JSON déterministe : clés triées, sans espaces, UTF-8 non échappé."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_hash(
    prev_hash: str, seq: int, ts: str, actor_sub: str, actor_role: str, event_type: str,
    payload: str,
) -> str:  # fmt: skip
    fields = (prev_hash, str(seq), ts, actor_sub, actor_role, event_type, payload)
    data = "".join(f"{len(f.encode())}:{f}" for f in fields)
    return hashlib.sha256(data.encode()).hexdigest()


def entry_hash(e: Entry) -> str:
    return compute_hash(
        e.prev_hash, e.seq, e.ts, e.actor_sub, e.actor_role, e.event_type, e.payload
    )


def verify_chain(entries: Iterable[Entry], expect_head: str | None = None) -> VerifyResult:
    """Recalcule toute la chaîne et signale la première altération.

    `expect_head` (hash de tête conservé hors de la base) détecte aussi la suppression
    des dernières entrées ou la réécriture complète de la chaîne.
    """
    expected_seq, prev, count = 1, GENESIS, 0
    for e in entries:
        if e.seq != expected_seq:
            return VerifyResult(False, count, prev, f"seq_gap (attendu {expected_seq})", e.seq)
        if e.prev_hash != prev:
            return VerifyResult(False, count, prev, "prev_hash_mismatch", e.seq)
        if entry_hash(e) != e.hash:
            return VerifyResult(False, count, prev, "hash_mismatch", e.seq)
        prev, expected_seq, count = e.hash, expected_seq + 1, count + 1
    if expect_head is not None and expect_head != prev:
        return VerifyResult(False, count, prev, "head_mismatch")
    return VerifyResult(True, count, prev)
