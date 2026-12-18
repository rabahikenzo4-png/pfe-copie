"""Source PostgreSQL des groupes (adaptateur du détecteur, ADR 0010).

Exécute `GuardedSql.groups_sql` (généré par `sql_guard`, jamais par le LLM) sous le rôle
`sga_inference`, qui ne lit que la vue et `client_index`. Lecture seule, `statement_timeout`.
"""

from __future__ import annotations

import psycopg

from sga.tools.inference import Group, make_group


class PgGroupSource:
    """`role` : rôle SET LOCAL (tests avec un super-utilisateur) ; en production le DSN est celui
    du rôle `sga_inference`."""

    def __init__(
        self, dsn: str, *, role: str | None = None, timeout_ms: int = 5000, connect_timeout: int = 3
    ) -> None:
        self.dsn, self.role, self.timeout_ms = dsn, role, timeout_ms
        self.connect_timeout = connect_timeout

    def groups(self, groups_sql: str) -> list[Group]:
        with psycopg.connect(self.dsn, connect_timeout=self.connect_timeout) as conn:
            conn.read_only = True
            with conn.transaction():
                conn.execute(f"SET LOCAL statement_timeout = {int(self.timeout_ms)}")
                if self.role:
                    conn.execute(f"SET LOCAL ROLE {self.role}")
                rows = conn.execute(groups_sql).fetchall()
        return [make_group(ranks) for (ranks,) in rows if ranks]
