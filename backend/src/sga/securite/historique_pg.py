"""Historique anti-inférence dans PostgreSQL (schéma `securite`, rôle `sga_inference`, ADR 0016).

Même contrat que `HistoriqueMemoire`. `transaction(sub)` ouvre une transaction, prend
`pg_advisory_xact_lock(hashtext(sub))` (relâché au COMMIT ou au ROLLBACK) puis lit l'historique :
le verrou précède la lecture, donc la lecture voit tout ce qu'une transaction concurrente du même
utilisateur a validé. Deux utilisateurs dont les `hashtext` collisionnent s'attendent l'un l'autre,
sans conséquence sur la sûreté. Le délai d'attente du verrou est borné (`lock_timeout`).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime
from typing import Any

import psycopg

from sga.connexions import connexion
from sga.tools.inference import Group, StoredGroup, make_group

_LIRE = (
    "SELECT bits, taille, audit_seq FROM securite.groupe_publie "
    "WHERE sub = %s AND publie_le >= %s"
)
_ECRIRE = (
    "INSERT INTO securite.groupe_publie (sub, audit_seq, ord, bits, taille, publie_le) "
    "VALUES (%s, %s, %s, %s, %s, %s)"
)


def bits_vers_octets(bits: int) -> bytes:
    return bits.to_bytes(max(1, (bits.bit_length() + 7) // 8), "little")


def octets_vers_bits(octets: bytes) -> int:
    return int.from_bytes(octets, "little")


class _TransactionPg:
    def __init__(self, conn: psycopg.Connection, sub: str) -> None:
        self._conn, self._sub = conn, sub

    def lus(self, depuis: datetime) -> list[StoredGroup]:
        lignes = self._conn.execute(_LIRE, (self._sub, depuis)).fetchall()
        return [StoredGroup(octets_vers_bits(bytes(b)), t, seq) for b, t, seq in lignes]

    def enregistrer(self, audit_seq: int, at: datetime, groups: Sequence[Group]) -> None:
        for ordre, g in enumerate(groups):
            self._conn.execute(
                _ECRIRE, (self._sub, audit_seq, ordre, bits_vers_octets(g.bits), g.size, at)
            )


class HistoriquePg:
    def __init__(self, dsn: str, *, delai_verrou_ms: int = 3000, role: str | None = None) -> None:
        """`role` : `SET LOCAL ROLE` (tests avec un super-utilisateur) ; en production, le DSN est
        celui de `sga_inference`."""
        self.dsn, self.delai_verrou_ms, self.role = dsn, delai_verrou_ms, role

    @contextmanager
    def transaction(self, sub: str) -> Iterator[_TransactionPg]:
        with connexion(self.dsn) as conn, conn.transaction():
            conn.execute(f"SET LOCAL lock_timeout = {int(self.delai_verrou_ms)}")
            if self.role:
                conn.execute(f"SET LOCAL ROLE {self.role}")
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (sub,))
            yield _TransactionPg(conn, sub)

    def purger(self, avant: datetime) -> int:
        with connexion(self.dsn) as conn, conn.transaction():
            if self.role:
                conn.execute(f"SET LOCAL ROLE {self.role}")
            return conn.execute(
                "DELETE FROM securite.groupe_publie WHERE publie_le < %s", (avant,)
            ).rowcount


class SourceGroupesPg:
    """Exécute `groups_sql` (une ligne par groupe : le tableau des rangs `securite.client_index`)
    sous le rôle `sga_inference`, en lecture seule, avec `statement_timeout`. Remplace
    `tools.inference_pg.PgGroupSource` (une connexion par appel) sur le nouveau schéma."""

    def __init__(self, dsn: str, *, role: str | None = None, timeout_ms: int = 5000) -> None:
        self.dsn, self.role, self.timeout_ms = dsn, role, timeout_ms

    def groups(self, groups_sql: str, params: Mapping[str, Any] | None = None) -> list[Group]:
        """`params` : paramètres liés (`%(pN)s`) du SQL compilé ; jamais de valeur dans le texte."""
        with connexion(self.dsn) as conn, conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            conn.execute(f"SET LOCAL statement_timeout = {int(self.timeout_ms)}")
            if self.role:
                conn.execute(f"SET LOCAL ROLE {self.role}")
            lignes = conn.execute(groups_sql, params).fetchall()
        return [make_group(rangs) for (rangs,) in lignes if rangs]
