"""File d'attente bornée devant le LLM (défaut D8).

Le LLM (une seule station, un seul GPU) traite peu de requêtes à la fois : sans borne, une rafale
d'utilisateurs empile des requêtes qui expirent toutes. Ici, au plus `actifs` requêtes s'exécutent
en même temps, au plus `attente` patientent, chacune au plus `delai_s` secondes ; au-delà, refus
immédiat (`FilePleine`, traduit en `503 file_saturee`). Un refus ne consomme aucune ressource.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager


class FilePleine(Exception):
    """Trop de requêtes en cours ou en attente, ou attente trop longue."""


class FileAttente:
    def __init__(self, actifs: int, attente: int, delai_s: float) -> None:
        if actifs < 1 or attente < 0 or delai_s <= 0:
            raise ValueError("file d'attente : actifs >= 1, attente >= 0, délai > 0")
        self.delai_s = delai_s
        self._places = threading.BoundedSemaphore(actifs)
        self._attente_max = attente
        self._en_attente = 0
        self._verrou = threading.Lock()

    @contextmanager
    def passer(self) -> Iterator[None]:
        if not self._places.acquire(blocking=False):  # pas de place : faut-il patienter ?
            with self._verrou:
                if self._en_attente >= self._attente_max:
                    raise FilePleine("file d'attente pleine")
                self._en_attente += 1
            try:
                obtenu = self._places.acquire(timeout=self.delai_s)
            finally:
                with self._verrou:
                    self._en_attente -= 1
            if not obtenu:
                raise FilePleine("attente trop longue")
        try:
            yield
        finally:
            self._places.release()
