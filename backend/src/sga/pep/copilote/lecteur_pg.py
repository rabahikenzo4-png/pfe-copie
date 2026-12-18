"""Lecteur PostgreSQL du SQL compilé : rôle `sga_app_reader`, lecture seule, délai plafonné.

Pool de connexions (`sga.connexions`). Les valeurs ne passent que par les paramètres liés :
`conn.execute(sql, params)`. Couvert par les tests d'intégration (PostgreSQL requis).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import psycopg

from sga.connexions import connexion
from sga.pep.copilote.execution import ErreurExecution, Lecture


class LecteurPg:
    def __init__(self, dsn: str, *, role: str | None = None, timeout_ms: int = 5000) -> None:
        self.dsn, self.role, self.timeout_ms = dsn, role, timeout_ms

    def lire(self, requetes: Sequence[tuple[str, Mapping[str, Any]]]) -> list[Lecture]:
        try:
            with connexion(self.dsn) as conn, conn.transaction():
                conn.execute("SET TRANSACTION READ ONLY")
                conn.execute(f"SET LOCAL statement_timeout = {int(self.timeout_ms)}")
                if self.role:
                    conn.execute(f"SET LOCAL ROLE {self.role}")
                sortie: list[Lecture] = []
                for sql, params in requetes:
                    curseur = conn.execute(sql, params)
                    noms = tuple(d.name for d in curseur.description)
                    sortie.append((noms, [tuple(ligne) for ligne in curseur.fetchall()]))
                return sortie
        except (psycopg.Error, OSError) as exc:
            raise ErreurExecution(f"{type(exc).__name__}: {str(exc).splitlines()[0]}") from exc
