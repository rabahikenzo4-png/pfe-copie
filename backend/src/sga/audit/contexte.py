"""Ajoute des champs fixes à chaque entrée du journal d'audit (ex. le mode du LLM, P5).

Enveloppe un magasin d'audit : `append` fusionne `champs` dans la charge utile avant l'écriture
chaînée. Un champ déjà présent dans la charge utile est une erreur de programmation (jamais
écrasé en silence).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any, Protocol

from sga.audit.store import AppendResult, Entry


class _Magasin(Protocol):
    def append(
        self, actor_sub: str, actor_role: str, event_type: str, payload: Mapping[str, Any]
    ) -> AppendResult: ...

    def entries(self) -> Iterator[Entry]: ...


class AuditAvecContexte:
    def __init__(self, magasin: _Magasin, **champs: Any) -> None:
        self._magasin, self._champs = magasin, champs

    def append(
        self, actor_sub: str, actor_role: str, event_type: str, payload: Mapping[str, Any]
    ) -> AppendResult:
        doublons = sorted(self._champs.keys() & payload.keys())
        if doublons:
            raise ValueError(f"champs d'audit réservés déjà présents : {doublons}")
        return self._magasin.append(actor_sub, actor_role, event_type, {**payload, **self._champs})

    def entries(self) -> Iterator[Entry]:
        return self._magasin.entries()
