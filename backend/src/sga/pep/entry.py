"""PEP d'entrée : vérifie le JWT et fournit l'identité aux routes (401 sinon).

Un jeton émis avant l'instant de révocation de l'utilisateur est refusé immédiatement
(`token_revoked`), sans attendre son expiration. Si le registre de révocation est injoignable,
l'accès est refusé (503, fail-closed).

Refonte v2 (P3) : les jetons sont émis par l'API (`sga.auth`) et la révocation vit dans
`iam.revocation` (PostgreSQL). `current_principal` est le contrôle d'entrée du PDP.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from sga.auth.controle import Controleur
from sga.auth.cookies import COOKIE_ACCES
from sga.auth.wiring import get_controleur
from sga.pdp.acces.modele import Principal


def jeton_de(request: Request) -> str | None:
    """Jeton d'accès : en-tête `Authorization: Bearer` (outils, tests) ou cookie du navigateur."""
    entete = request.headers.get("authorization", "")
    if entete.lower().startswith("bearer "):
        return entete[7:].strip() or None
    return request.cookies.get(COOKIE_ACCES)


def current_principal(
    request: Request, controleur: Annotated[Controleur, Depends(get_controleur)]
) -> Principal:
    """Contrôle d'entrée du nouveau PDP : lève `ErreurApi` (401, 503) sinon."""
    return controleur.authentifier(jeton_de(request))
