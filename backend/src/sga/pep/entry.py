"""PEP d'entrée : vérifie le JWT et fournit l'identité aux routes (401 sinon).

Phase 8 : un jeton émis avant l'instant de révocation de l'utilisateur (mutation, départ, fin de
contrat) est refusé immédiatement (`token_revoked`), sans attendre l'expiration du jeton d'accès.
Si le registre de révocation est injoignable, l'accès est refusé (503, fail-closed).
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Annotated, Protocol

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from sga.iam.jwt import AuthError, AuthUnavailable, JwtVerifier, OidcSettings
from sga.iam.models import Identity

_bearer = HTTPBearer(auto_error=False)


class Revocations(Protocol):
    def revoked_before(self, sub: str) -> int | None: ...


@lru_cache
def get_verifier() -> JwtVerifier:
    return JwtVerifier(OidcSettings())


@lru_cache
def get_revocations() -> Revocations:
    from sga.graph.client import get_driver
    from sga.graph.identity_store import GraphIdentityStore

    return GraphIdentityStore(get_driver())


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


HR_CLIENT_ID = os.environ.get("SGA_HR_CLIENT_ID", "sga-hr")


def hr_authority(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    verifier: Annotated[JwtVerifier, Depends(get_verifier)],
) -> str:
    """Autorité RH : seul le compte de service `sga-hr` (hors des 5 profils) est accepté."""
    if creds is None:
        raise HTTPException(401, "missing_token", headers={"WWW-Authenticate": "Bearer"})
    try:
        claims = verifier.verify_service(creds.credentials, HR_CLIENT_ID)
    except AuthError as exc:
        raise HTTPException(
            401, str(exc), headers={"WWW-Authenticate": 'Bearer error="invalid_token"'}
        ) from exc
    except AuthUnavailable as exc:
        raise HTTPException(503, "identity_provider_unavailable") from exc
    return str(claims["sub"])
