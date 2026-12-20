"""Garde de `POST /ask` : limite de débit par `sub` puis file d'attente bornée (défaut D8).

La limite précède la file : un utilisateur qui dépasse 10 requêtes par minute ne prend aucune
place dans la file des autres. Le temps est mesuré par une horloge monotone injectable.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import lru_cache

from sga.auth.erreurs import ErreurApi
from sga.auth.limite import LimiteDebit
from sga.securite.file_attente import FileAttente, FilePleine

REQUETES_PAR_MINUTE = 10
TABLEAUX_PAR_MINUTE = 60  # /requete : pas de LLM, un écran en émet plusieurs
LLM_ACTIFS = 2
LLM_ATTENTE = 8
LLM_DELAI_S = 30.0


class GardeAsk:
    def __init__(
        self,
        limite: LimiteDebit,
        file: FileAttente,
        horloge: Callable[[], float] = time.monotonic,
    ) -> None:
        self.limite, self.file, self.horloge = limite, file, horloge

    @contextmanager
    def entrer(self, sub: str) -> Iterator[None]:
        if not self.limite.autoriser(sub, self.horloge()):
            raise ErreurApi(
                429,
                "trop_de_requetes",
                "Trop de questions, réessayez dans une minute.",
                entetes={"Retry-After": str(int(self.limite.fenetre))},
            )
        try:
            with self.file.passer():
                yield
        except FilePleine:
            raise ErreurApi(
                503, "file_saturee", "Le Copilot est très sollicité, réessayez dans un instant."
            ) from None


@lru_cache
def get_garde_ask() -> GardeAsk:
    return GardeAsk(
        LimiteDebit(REQUETES_PAR_MINUTE, 60.0), FileAttente(LLM_ACTIFS, LLM_ATTENTE, LLM_DELAI_S)
    )


@lru_cache
def get_limite_requetes() -> LimiteDebit:
    return LimiteDebit(TABLEAUX_PAR_MINUTE, 60.0)
