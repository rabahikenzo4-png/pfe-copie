"""Exécution du SQL validé : lecture seule, délai plafonné, contrôle de sortie (k-anonymat)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import psycopg

from sga.pdp.policy import K_ANONYMITY
from sga.tools.sql_guard import GuardedSql


class ExecutionError(Exception):
    """Erreur SQL à l'exécution (message tronqué, sans donnée)."""


class OutputBlocked(Exception):  # noqa: N818 - nom métier
    """Le résultat n'est pas libérable (effectif insuffisant)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class QueryResult:
    columns: tuple[str, ...]
    rows: list[tuple[Any, ...]]
    cohort: int | None  # plus petit groupe du résultat (agrégé) ; None sinon
    cohorts: tuple[int, ...] = ()  # taille du groupe de chaque ligne (agrégé), pour les graphiques


class SqlExecutor:
    """`role` : rôle SET LOCAL (tests avec un super-utilisateur) ; en production le DSN est
    celui du rôle `sga_app_reader`, qui n'a accès qu'à la vue."""

    def __init__(
        self, dsn: str, *, role: str | None = None, timeout_ms: int = 5000, k: int = K_ANONYMITY
    ) -> None:
        self.dsn, self.role, self.timeout_ms, self.k = dsn, role, timeout_ms, k

    def _fetch(self, sql: str):
        try:
            with psycopg.connect(self.dsn) as conn:
                conn.read_only = True
                with conn.transaction():
                    conn.execute(f"SET LOCAL statement_timeout = {int(self.timeout_ms)}")
                    if self.role:
                        conn.execute(f"SET LOCAL ROLE {self.role}")
                    cur = conn.execute(sql)
                    names = tuple(d.name for d in cur.description)
                    return names, cur.fetchall()
        except psycopg.Error as exc:
            raise ExecutionError(f"{type(exc).__name__}: {str(exc).splitlines()[0]}") from exc

    def cohort(self, guarded: GuardedSql) -> int:
        _, rows = self._fetch(guarded.cohort_sql)
        return int(rows[0][0])

    def run(self, guarded: GuardedSql) -> QueryResult:
        names, rows = self._fetch(guarded.sql)
        if guarded.aggregated:
            cohort = min((int(r[-1]) for r in rows), default=None)
            if cohort is not None and cohort < self.k:
                raise OutputBlocked("k_anonymity")
            return QueryResult(
                names[:-1], [tuple(r[:-1]) for r in rows], cohort, tuple(int(r[-1]) for r in rows)
            )
        if rows and len(rows) < self.k:
            raise OutputBlocked("k_anonymity")
        return QueryResult(names, [tuple(r) for r in rows], None)
