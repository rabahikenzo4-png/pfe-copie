"""Vérification des JWT Keycloak (RS256 uniquement, clés publiques via JWKS)."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import jwt as pyjwt
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError

from sga.iam.models import Identity, Mls, Role

ALGORITHM = "RS256"


class AuthError(Exception):
    """Jeton refusé (HTTP 401)."""


class AuthUnavailable(Exception):
    """Serveur d'identité injoignable (HTTP 503)."""


@dataclass(frozen=True)
class OidcSettings:
    issuer: str = field(
        default_factory=lambda: os.environ.get("SGA_OIDC_ISSUER", "http://localhost:8080/realms/sga")
    )
    audience: str = field(default_factory=lambda: os.environ.get("SGA_OIDC_AUDIENCE", "sga-api"))
    jwks_url: str = ""

    def __post_init__(self) -> None:
        if not self.jwks_url:
            url = os.environ.get("SGA_OIDC_JWKS_URL") or (
                f"{self.issuer}/protocol/openid-connect/certs"
            )
            object.__setattr__(self, "jwks_url", url)


KeyProvider = Callable[[str], Any]


def jwks_key_provider(jwks_url: str) -> KeyProvider:
    client = PyJWKClient(jwks_url, cache_keys=True, lifespan=300, timeout=5)

    def provider(token: str) -> Any:
        try:
            return client.get_signing_key_from_jwt(token).key
        except PyJWKClientConnectionError as exc:
            raise AuthUnavailable("jwks_unreachable") from exc
        except pyjwt.PyJWTError as exc:
            raise AuthError("unknown_signing_key") from exc

    return provider


def _parse_valid_until(raw: Any) -> datetime | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise AuthError("invalid_valid_until")
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AuthError("invalid_valid_until") from exc
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _issued_at(raw: Any) -> datetime | None:
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return None
    return datetime.fromtimestamp(raw, UTC)


class JwtVerifier:
    def __init__(self, settings: OidcSettings, key_provider: KeyProvider | None = None) -> None:
        self.settings = settings
        self._key_provider = key_provider or jwks_key_provider(settings.jwks_url)

    def verify(self, token: str) -> Identity:
        return self._identity(self.verify_claims(token))

    def verify_service(self, token: str, client_id: str) -> dict[str, Any]:
        """Jeton d'un compte de service (client credentials) : signature, `iss`, `aud` et `azp`."""
        claims = self.verify_claims(token)
        if claims.get("azp") != client_id:
            raise AuthError("wrong_client")
        return claims

    def verify_claims(self, token: str) -> dict[str, Any]:
        try:
            header = pyjwt.get_unverified_header(token)
        except pyjwt.PyJWTError as exc:
            raise AuthError("malformed_token") from exc
        if header.get("alg") != ALGORITHM:  # refuse none / HS256 / etc.
            raise AuthError("unsupported_algorithm")

        key = self._key_provider(token)
        try:
            claims = pyjwt.decode(
                token,
                key,
                algorithms=[ALGORITHM],
                audience=self.settings.audience,
                issuer=self.settings.issuer,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except pyjwt.ExpiredSignatureError as exc:
            raise AuthError("token_expired") from exc
        except pyjwt.PyJWTError as exc:
            raise AuthError("invalid_token") from exc
        return claims

    @staticmethod
    def _identity(claims: dict[str, Any]) -> Identity:
        try:
            role = Role(claims["role"])
            mls = Mls(claims["mls"])
            direction = claims["direction"]
        except (KeyError, ValueError) as exc:
            raise AuthError("invalid_claims") from exc
        if not isinstance(direction, str) or not direction:
            raise AuthError("invalid_claims")
        return Identity(
            sub=str(claims["sub"]),
            username=str(claims.get("preferred_username", "")),
            role=role,
            direction=direction,
            mls=mls,
            valid_until=_parse_valid_until(claims.get("valid_until")),
            issued_at=_issued_at(claims.get("iat")),
        )
