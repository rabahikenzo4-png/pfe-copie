"""Admission anti-inférence : vérification ET enregistrement dans une seule transaction (D5).

L'ancien détecteur (`sga.tools.inference`) vérifiait, puis, bien plus tard, enregistrait : deux
requêtes simultanées d'un même utilisateur pouvaient chacune passer la vérification avant que
l'autre ne soit enregistrée, et former ensemble une attaque par différence. Ici, `admettre`
- calcule les groupes de résultat (lecture seule, sans verrou) ;
- ouvre une transaction sur l'historique de l'utilisateur, **verrouillé** pour sa durée ;
- compare aux groupes déjà libérés ; refuse sans rien écrire en cas de conflit ;
- sinon enregistre les groupes avant de relâcher le verrou.
Un groupe admis est donc enregistré comme libéré dès l'admission : si l'exécution échoue ensuite,
l'historique est plus strict que nécessaire (fail-closed), jamais plus laxiste.

Même algorithme que l'ancien détecteur : `0 < |A Δ B| < k` est refusé, comparaison deux à deux,
un seul utilisateur. Toute panne (source des groupes, base, délai de verrou) donne `unavailable` et
rien n'est enregistré : l'appelant ne doit pas rendre les données.

Le paramètre `audit_seq` est le numéro de l'entrée d'audit de la requête, que l'appelant obtient
avant l'admission (P6 en fixe l'ordre dans le pipeline).
"""

from __future__ import annotations

import threading
from collections.abc import Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from datetime import datetime, timedelta
from typing import Any, Protocol

from sga.tools.inference import (
    DEFAULT_RETENTION,
    DIFFERENCE,
    OK,
    UNAVAILABLE,
    Group,
    GroupSource,
    InferenceVerdict,
    StoredGroup,
    find_conflict,
)


class Transaction(Protocol):
    """Historique d'un utilisateur, verrouillé le temps de la transaction."""

    def lus(self, depuis: datetime) -> list[StoredGroup]: ...

    def enregistrer(self, audit_seq: int, at: datetime, groups: Sequence[Group]) -> None: ...


class Historique(Protocol):
    def transaction(self, sub: str) -> AbstractContextManager[Transaction]:
        """Verrouille l'historique de `sub`. Valide en sortie normale, annule sur exception."""
        ...

    def purger(self, avant: datetime) -> int:
        """Supprime les groupes publiés avant `avant` (tous utilisateurs). Retourne leur nombre."""
        ...


class GardeInference:
    def __init__(
        self,
        source: GroupSource,
        historique: Historique,
        *,
        k: int,
        retention: timedelta = DEFAULT_RETENTION,
    ) -> None:
        self.source, self.historique, self.k, self.retention = source, historique, k, retention

    def admettre(
        self,
        sub: str,
        groups_sql: str,
        audit_seq: int,
        now: datetime,
        params: Mapping[str, Any] | None = None,
    ) -> InferenceVerdict:
        """Ne lève jamais : toute panne donne `UNAVAILABLE`, sans rien avoir enregistré.

        `params` : paramètres liés de `groups_sql` (SQL compilé, P6.6) ; sans eux, texte seul."""
        try:
            groups = tuple(
                self.source.groups(groups_sql)
                if params is None
                else self.source.groups(groups_sql, params)
            )
            with self.historique.transaction(sub) as tx:
                conflict = find_conflict(groups, tx.lus(now - self.retention), self.k)
                if conflict is not None:
                    return InferenceVerdict(False, DIFFERENCE, groups, conflict)
                tx.enregistrer(audit_seq, now, groups)
            return InferenceVerdict(True, OK, groups)
        except Exception:  # fail-closed : la transaction est annulée, rien n'est enregistré
            return InferenceVerdict(False, UNAVAILABLE)

    def purger(self, now: datetime) -> int:
        return self.historique.purger(now - self.retention)


class _TransactionMemoire:
    def __init__(self, lignes: list[tuple[datetime, StoredGroup]]) -> None:
        self._lignes = list(lignes)
        self.ajouts: list[tuple[datetime, StoredGroup]] = []

    def lus(self, depuis: datetime) -> list[StoredGroup]:
        return [g for at, g in self._lignes if at >= depuis]

    def enregistrer(self, audit_seq: int, at: datetime, groups: Sequence[Group]) -> None:
        self.ajouts.extend((at, StoredGroup(g.bits, g.size, audit_seq)) for g in groups)


class HistoriqueMemoire:
    """Référence du contrat : un verrou par utilisateur, écriture atomique à la sortie du bloc."""

    def __init__(self) -> None:
        self._lignes: dict[str, list[tuple[datetime, StoredGroup]]] = {}
        self._verrous: dict[str, threading.Lock] = {}
        self._global = threading.Lock()

    @contextmanager
    def transaction(self, sub: str) -> Iterator[_TransactionMemoire]:
        with self._global:
            verrou = self._verrous.setdefault(sub, threading.Lock())
        with verrou:
            with self._global:
                tx = _TransactionMemoire(self._lignes.get(sub, []))
            yield tx
            with self._global:  # pas atteint si le bloc lève : rien n'est enregistré
                self._lignes[sub] = [*self._lignes.get(sub, []), *tx.ajouts]

    def purger(self, avant: datetime) -> int:
        with self._global:
            supprimes = 0
            for sub, lignes in self._lignes.items():
                gardees = [ligne for ligne in lignes if ligne[0] >= avant]
                supprimes += len(lignes) - len(gardees)
                self._lignes[sub] = gardees
            return supprimes
