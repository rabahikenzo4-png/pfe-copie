"""Erreurs d'API au format du contrat (docs/contrats/api.md) : `{"erreur": code, "detail": texte}`.

Jamais de détail interne (pile, SQL, valeur secrète) dans le corps.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class ErreurApi(Exception):
    def __init__(
        self,
        statut: int,
        erreur: str,
        detail: str,
        *,
        entetes: dict[str, str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(f"{statut} {erreur}")
        self.statut, self.erreur, self.detail = statut, erreur, detail
        self.entetes, self.extra = entetes or {}, extra or {}

    def corps(self) -> dict[str, Any]:
        return {"erreur": self.erreur, "detail": self.detail, **self.extra}


def non_authentifie(erreur: str, detail: str) -> ErreurApi:
    return ErreurApi(401, erreur, detail, entetes={"WWW-Authenticate": "Bearer"})


async def gerer_erreur_api(_: Request, exc: ErreurApi) -> JSONResponse:
    return JSONResponse(exc.corps(), status_code=exc.statut, headers=exc.entetes)


async def gerer_validation(_: Request, exc: RequestValidationError) -> JSONResponse:
    """422 au format du contrat. Le corps par défaut de FastAPI renvoie la **valeur saisie**
    (`input`) : un mot de passe mal formé reviendrait en clair. On ne nomme que les champs."""
    champs = sorted(
        {".".join(str(p) for p in e["loc"][1:]) or str(e["loc"][0]) for e in exc.errors()}
    )
    detail = "Champs invalides : " + ", ".join(champs) + "."
    return JSONResponse({"erreur": "requete_invalide", "detail": detail}, status_code=422)
