"""Pools de connexions PostgreSQL, un par DSN (refonte v2, P4, défaut P2).

Remplace « une connexion par opération ». Le pool est créé à la première utilisation (aucune
connexion ni thread à l'import) et fermé à la sortie du processus. Une connexion rendue au pool
est toujours propre : validée (`COMMIT`) si le bloc réussit, annulée (`ROLLBACK`) sinon. Un bloc
ne doit pas changer `autocommit` ni les options de session : utiliser `SET LOCAL` dans une
transaction. Pool saturé ou base arrêtée : `psycopg_pool.PoolTimeout` après `DELAI_S` secondes ;
l'appelant doit alors refuser (fail-closed).
"""

from __future__ import annotations

import atexit
import threading
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg_pool import ConnectionPool

TAILLE_MAX = 5
DELAI_S = 3.0  # attente d'une connexion libre, et délai de connexion à PostgreSQL

_pools: dict[str, ConnectionPool] = {}
_verrou = threading.Lock()


def pool(dsn: str, *, taille_max: int = TAILLE_MAX) -> ConnectionPool:
    with _verrou:
        existant = _pools.get(dsn)
        if existant is None:
            existant = ConnectionPool(
                dsn,
                min_size=0,
                max_size=taille_max,
                timeout=DELAI_S,
                kwargs={"connect_timeout": int(DELAI_S)},
                open=False,
            )
            existant.open()
            _pools[dsn] = existant
        return existant


@contextmanager
def connexion(dsn: str) -> Iterator[psycopg.Connection]:
    with pool(dsn).connection() as conn:
        yield conn


def fermer_tout() -> None:
    """Ferme tous les pools (fin de processus, fin des tests)."""
    with _verrou:
        pools = list(_pools.values())
        _pools.clear()
    for p in pools:
        p.close()


atexit.register(fermer_tout)
