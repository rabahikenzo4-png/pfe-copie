"""PEP d'entrée : vérifie le JWT et fournit l'identité aux routes (401 sinon)."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from sga.iam.jwt import AuthError, AuthUnavailable, JwtVerifier, OidcSettings
from sga.iam.models import Identity

_bearer = HTTPBearer(auto_error=False)


@lru_cache
def get_verifier() -> JwtVerifier:
    return JwtVerifier(OidcSettings())


def current_identity(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    verifier: Annotated[JwtVerifier, Depends(get_verifier)],
) -> Identity:
    if creds is None:
        raise HTTPException(401, "missing_token", headers={"WWW-Authenticate": "Bearer"})
    try:
        return verifier.verify(creds.credentials)
    except AuthError as exc:
        raise HTTPException(
            401, str(exc), headers={"WWW-Authenticate": 'Bearer error="invalid_token"'}
        ) from exc
    except AuthUnavailable as exc:
        raise HTTPException(503, "identity_provider_unavailable") from exc
