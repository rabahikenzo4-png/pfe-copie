"""Détection des attaques par différence entre requêtes successives (ADR 0010).

Cœur pur, sans entrée-sortie : un groupe de résultat est un ensemble exact de clients, représenté
par un bitset (entier Python dont le bit `i` est le rang `client_index.idx` du client). Une
nouvelle requête est bloquée si l'un de ses groupes A et un groupe B d'une requête déjà *libérée*
du même utilisateur vérifient `0 < |A Δ B| < k` : en soustrayant les deux résultats, l'utilisateur
déduirait des informations sur moins de k clients. Groupes identiques ou disjoints : autorisés.

Fail-closed : toute erreur de la source de groupes (PostgreSQL) ou de l'historique (Neo4j) donne
`ok=False` avec la raison `unavailable`. Limites documentées : comparaison deux à deux seulement
(pas de combinaisons de 3 requêtes ou plus), un seul utilisateur (pas de collusion), historique
borné par `retention`.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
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
    def groups(self, groups_sql: str) -> list[Group]: ...


class ReleaseHistory(Protocol):
    def released(self, sub: str, since: datetime) -> list[StoredGroup]: ...

    def release(self, sub: str, audit_seq: int, at: datetime, groups: Sequence[Group]) -> None: ...


class InferenceDetector:
    def __init__(
        self,
        source: GroupSource,
        history: ReleaseHistory,
        *,
        k: int,
        retention: timedelta = DEFAULT_RETENTION,
    ) -> None:
        self.source, self.history, self.k, self.retention = source, history, k, retention

    def check(self, identity: Any, guarded: Any, now: datetime) -> InferenceVerdict:
        """Verdict pour une requête validée. Ne lève jamais : toute panne => `unavailable`."""
        try:
            groups = tuple(self.source.groups(guarded.groups_sql))
            past = self.history.released(identity.sub, now - self.retention)
        except Exception:  # fail-closed : PostgreSQL ou Neo4j indisponible
            return InferenceVerdict(False, UNAVAILABLE)
        conflict = find_conflict(groups, past, self.k)
        if conflict is not None:
            return InferenceVerdict(False, DIFFERENCE, groups, conflict)
        return InferenceVerdict(True, OK, groups)

    def release(
        self, identity: Any, audit_seq: int, verdict: InferenceVerdict, now: datetime
    ) -> None:
        """Enregistre les groupes d'une requête **libérée** (jamais d'une requête refusée).

        Lève si l'historique est indisponible : l'appelant ne doit alors pas rendre les données.
        Un verdict non `ok` ne peut pas être enregistré.
        """
        if not verdict.ok:
            raise ValueError("seule une requête libérée entre dans l'historique d'inférence")
        self.history.release(identity.sub, audit_seq, now, verdict.groups)
