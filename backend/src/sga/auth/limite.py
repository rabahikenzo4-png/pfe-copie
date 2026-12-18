"""Limite de débit par clé (adresse IP), fenêtre glissante, en mémoire d'un seul processus.

Suffisant pour une API mono-processus de démonstration. Derrière un reverse proxy ou avec plusieurs
processus, il faudrait un magasin partagé et la vraie adresse du client ; la limite par `sub` sur
`/ask` arrive en phase P4.
"""

from __future__ import annotations

import threading
from collections import deque


class LimiteDebit:
    def __init__(self, maximum: int, fenetre: float, cles_max: int = 10_000) -> None:
        self.maximum, self.fenetre, self.cles_max = maximum, fenetre, cles_max
        self._passages: dict[str, deque[float]] = {}
        self._verrou = threading.Lock()

    def autoriser(self, cle: str, maintenant: float) -> bool:
        """Compte l'appel s'il est autorisé. Faux quand la clé a épuisé son quota."""
        with self._verrou:
            if len(self._passages) >= self.cles_max:
                self._purger(maintenant)
            file = self._passages.setdefault(cle, deque())
            while file and file[0] <= maintenant - self.fenetre:
                file.popleft()
            if len(file) >= self.maximum:
                return False
            file.append(maintenant)
            return True

    def _purger(self, maintenant: float) -> None:
        limite = maintenant - self.fenetre
        for cle in [c for c, f in self._passages.items() if not f or f[-1] <= limite]:
            del self._passages[cle]
