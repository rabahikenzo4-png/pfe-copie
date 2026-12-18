"""Étape `execution` : lecture du SQL compilé (paramètres liés) et contrôle de sortie.

La lecture elle-même (`Lecteur`) est injectée : `lecteur_pg.LecteurPg` en production. Ici, rien que
des règles pures : les colonnes lues sont celles que le compilateur a annoncées, et chaque ligne
porte au moins `k` clients distincts (colonne `n`, retirée du résultat rendu).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from sga.semantique.compilateur import Compilation

Lecture = tuple[tuple[str, ...], list[tuple[Any, ...]]]


class ErreurExecution(Exception):  # noqa: N818 - nom métier
    """Lecture impossible ou incohérente (message tronqué, sans donnée)."""


class SortieBloquee(Exception):  # noqa: N818 - nom métier
    """Un groupe du résultat a moins de `k` clients : rien n'est libérable."""


class Lecteur(Protocol):
    def lire(self, requetes: Sequence[tuple[str, Mapping[str, Any]]]) -> list[Lecture]:
        """Exécute les requêtes dans UNE transaction en lecture seule ; lève `ErreurExecution`."""
        ...


@dataclass(frozen=True)
class Resultat:
    colonnes: tuple[str, ...]  # sans la colonne `n`
    lignes: tuple[tuple[Any, ...], ...]
    effectifs: tuple[int, ...]  # clients distincts de chaque ligne
    masques: int  # groupes écartés car de moins de `k` clients


def executer(lecteur: Lecteur, compilation: Compilation, k: int) -> Resultat:
    (noms, lignes), (_, masque) = lecteur.lire(
        [(compilation.sql, compilation.params), (compilation.masques_sql, compilation.params)]
    )
    if noms != compilation.colonnes or len(masque) != 1:
        raise ErreurExecution("colonnes lues différentes de celles du compilateur")
    effectifs = tuple(int(ligne[-1]) for ligne in lignes)
    if any(n < k for n in effectifs):
        raise SortieBloquee("k_anonymat_sortie")
    return Resultat(noms[:-1], tuple(tuple(ligne[:-1]) for ligne in lignes), effectifs,
                    int(masque[0][0]))  # fmt: skip
