"""Stockage des campagnes et des exports (P9.5) : PostgreSQL (rôle `sga_mkt`) ou mémoire (tests).

La liste nominative n'est jamais stockée. Couvert par les tests d'intégration.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Protocol

from psycopg.types.json import Jsonb

from sga.connexions import connexion


@dataclass(frozen=True)
class Campagne:
    id_campagne: int
    nom: str
    cree_par: str
    cree_le: datetime


@dataclass(frozen=True)
class ExportStocke:
    id_export: int
    id_campagne: int
    nb_lignes: int
    requete_semantique: dict[str, Any]
    demande_par: str
    audit_seq: int
    cree_le: datetime
    valide_par: str | None = None
    valide_le: datetime | None = None


class Depot(Protocol):
    def creer_campagne(self, nom: str, sub: str) -> Campagne: ...
    def campagnes(self) -> list[Campagne]: ...
    def creer_export(
        self, id_campagne: int, nb_lignes: int, requete: dict, sub: str, audit_seq: int
    ) -> ExportStocke: ...
    def exports(self) -> list[ExportStocke]: ...
    def valider(self, id_export: int, sub: str) -> bool:
        """Faux si l'export est déjà validé (ou absent)."""
        ...


class DepotMemoire:
    def __init__(self) -> None:
        self._campagnes: list[Campagne] = []
        self._exports: list[ExportStocke] = []

    def creer_campagne(self, nom: str, sub: str) -> Campagne:
        c = Campagne(len(self._campagnes) + 1, nom, sub, datetime.now(UTC))
        self._campagnes.append(c)
        return c

    def campagnes(self) -> list[Campagne]:
        return list(self._campagnes)

    def creer_export(self, id_campagne, nb_lignes, requete, sub, audit_seq) -> ExportStocke:
        e = ExportStocke(
            len(self._exports) + 1, id_campagne, nb_lignes, requete, sub, audit_seq,
            datetime.now(UTC),
        )  # fmt: skip
        self._exports.append(e)
        return e

    def exports(self) -> list[ExportStocke]:
        return list(self._exports)

    def valider(self, id_export: int, sub: str) -> bool:
        for i, e in enumerate(self._exports):
            if e.id_export == id_export and e.valide_par is None:
                self._exports[i] = replace(e, valide_par=sub, valide_le=datetime.now(UTC))
                return True
        return False


_CAMPAGNE = "id_campagne, nom, cree_par, cree_le"
_EXPORT = (
    "id_export, id_campagne, nb_lignes, requete_semantique, demande_par, audit_seq, cree_le, "
    "valide_par, valide_le"
)


class DepotPg:
    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def _lire(self, sql: str, params: tuple = ()) -> list[tuple]:
        with connexion(self.dsn) as conn, conn.transaction():
            return conn.execute(sql, params).fetchall()

    def creer_campagne(self, nom: str, sub: str) -> Campagne:
        sql = f"INSERT INTO mkt.campagne (nom, cree_par) VALUES (%s, %s) RETURNING {_CAMPAGNE}"
        return Campagne(*self._lire(sql, (nom, sub))[0])

    def campagnes(self) -> list[Campagne]:
        sql = f"SELECT {_CAMPAGNE} FROM mkt.campagne ORDER BY id_campagne"
        return [Campagne(*ligne) for ligne in self._lire(sql)]

    def creer_export(self, id_campagne, nb_lignes, requete, sub, audit_seq) -> ExportStocke:
        sql = (
            "INSERT INTO mkt.export_ciblage (id_campagne, nb_lignes, requete_semantique, "
            f"demande_par, audit_seq) VALUES (%s, %s, %s, %s, %s) RETURNING {_EXPORT}"
        )
        params = (id_campagne, nb_lignes, Jsonb(requete), sub, audit_seq)
        return ExportStocke(*self._lire(sql, params)[0])

    def exports(self) -> list[ExportStocke]:
        sql = f"SELECT {_EXPORT} FROM mkt.export_ciblage ORDER BY id_export"
        return [ExportStocke(*ligne) for ligne in self._lire(sql)]

    def valider(self, id_export: int, sub: str) -> bool:
        sql = (
            "UPDATE mkt.export_ciblage SET valide_par = %s, valide_le = now() "
            "WHERE id_export = %s AND valide_par IS NULL RETURNING id_export"
        )
        return bool(self._lire(sql, (sub, id_export)))
