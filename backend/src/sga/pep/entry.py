"""PEP d'entrée : vérifie le JWT et fournit l'identité aux routes (401 sinon).

Un jeton émis avant l'instant de révocation de l'utilisateur est refusé immédiatement
(`token_revoked`), sans attendre son expiration. Si le registre de révocation est injoignable,
l'accès est refusé (503, fail-closed).

Refonte v2 (P3) : les jetons sont émis par l'API (`sga.auth`) et la révocation vit dans
`iam.revocation` (PostgreSQL). `current_principal` est le contrôle d'entrée du nouveau PDP ;
`current_identity` (rôle, direction, MLS) sert encore les routes de l'ancien pipeline jusqu'à P6.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Protocol

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from sga.auth.controle import Controleur
from sga.auth.cookies import COOKIE_ACCES
from sga.auth.wiring import get_controleur
from sga.iam.jwt import AuthError, AuthUnavailable, JwtVerifier, OidcSettings
from sga.iam.models import Identity
from sga.pdp.acces.modele import Principal

_bearer = HTTPBearer(auto_error=False)


class Revocations(Protocol):
    def revoked_before(self, sub: str) -> int | None: ...


@lru_cache
def get_verifier() -> JwtVerifier:
    return JwtVerifier(OidcSettings())


class _RevocationsPostgres:
    """Adaptateur de l'ancien protocole `revoked_before` sur le magasin `iam.revocation`."""

    def revoked_before(self, sub: str) -> int | None:
        from sga.auth.wiring import get_stockage

        return get_stockage().revoque_avant(sub)


@lru_cache
def get_revocations() -> Revocations:
    return _RevocationsPostgres()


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


def _check_revocation(identity: Identity, revocations: Revocations) -> None:
    try:
        cutoff = revocations.revoked_before(identity.sub)
    except Exception as exc:  # registre injoignable : fail-closed
        raise HTTPException(503, "revocation_check_unavailable") from exc
    stale = identity.issued_at is None or identity.issued_at.timestamp() < (cutoff or 0)
    if cutoff is not None and stale:
        raise HTTPException(
            401, "token_revoked", headers={"WWW-Authenticate": 'Bearer error="invalid_token"'}
        )


def current_identity(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    verifier: Annotated[JwtVerifier, Depends(get_verifier)],
    revocations: Annotated[Revocations, Depends(get_revocations)],
) -> Identity:
    if creds is None:
        raise HTTPException(401, "missing_token", headers={"WWW-Authenticate": "Bearer"})
    try:
        identity = verifier.verify(creds.credentials)
    except AuthError as exc:
        raise HTTPException(
            401, str(exc), headers={"WWW-Authenticate": 'Bearer error="invalid_token"'}
        ) from exc
    except AuthUnavailable as exc:
        raise HTTPException(503, "identity_provider_unavailable") from exc
    _check_revocation(identity, revocations)
    return identity

