"""Code pur de l'anti-inférence (ADR 0010, 0016) : groupes, bitsets et règle de différence.

Sans entrée-sortie : un groupe de résultat est un ensemble exact de clients, représenté par un
bitset (entier Python dont le bit `i` est le rang `client_index.idx` du client). Une requête est
bloquée si l'un de ses groupes A et un groupe B d'une requête déjà *libérée* du même utilisateur
vérifient `0 < |A Δ B| < k`. Groupes identiques ou disjoints : autorisés.

Limites documentées : comparaison deux à deux seulement, un seul utilisateur (pas de collusion),
historique borné par `retention`. L'admission transactionnelle est dans `sga.securite.admission`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Protocol

OK = "ok"
DIFFERENCE = "difference"
UNAVAILABLE = "unavailable"
DEFAULT_RETENTION = timedelta(days=90)


@dataclass(frozen=True)
class Group:
    bits: int  # ensemble des clients du groupe (bit i = client de rang i)
    size: int  # nombre de clients (popcount de `bits`)


@dataclass(frozen=True)
class StoredGroup:
    bits: int
    size: int
    audit_seq: int  # entrée d'audit de la requête libérée qui a produit ce groupe


@dataclass(frozen=True)
class Conflict:
    diff: int  # |A Δ B|, entre 1 et k-1
    with_audit_seq: int
    new_size: int
    old_size: int


@dataclass(frozen=True)
class InferenceVerdict:
    ok: bool
    reason: str  # OK | DIFFERENCE | UNAVAILABLE
    groups: tuple[Group, ...] = ()
    conflict: Conflict | None = None


def to_bitset(indices: Iterable[int]) -> int:
    """Rangs de clients -> bitset (construction linéaire, pas de décalages répétés)."""
    ranks = list(indices)
    if any(i < 0 for i in ranks):
        raise ValueError("rang de client négatif")
    buffer = bytearray(max(ranks, default=0) // 8 + 1)
    for i in ranks:
        buffer[i // 8] |= 1 << (i % 8)
    return int.from_bytes(buffer, "little")


def make_group(indices: Iterable[int]) -> Group:
    bits = to_bitset(indices)
    return Group(bits, bits.bit_count())


def find_conflict(
    new: Sequence[Group], history: Iterable[StoredGroup], k: int
) -> Conflict | None:
    """Premier couple (nouveau, ancien) avec `0 < |A Δ B| < k`, sinon None."""
    past = list(history)
    for group in new:
        for old in past:
            # |A Δ B| >= ||A| - |B|| : écart de tailles >= k => aucun conflit possible.
            if abs(group.size - old.size) >= k:
                continue
            diff = (group.bits ^ old.bits).bit_count()
            if 0 < diff < k:
                return Conflict(diff, old.audit_seq, group.size, old.size)
    return None


class GroupSource(Protocol):
    def groups(
        self, groups_sql: str, params: Mapping[str, Any] | None = None
    ) -> list[Group]: ...
