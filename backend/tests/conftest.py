import time
from dataclasses import dataclass

import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from sga.iam.jwt import DEFAULT_AUDIENCE, DEFAULT_ISSUER, JwtVerifier, OidcSettings

ISSUER = DEFAULT_ISSUER
AUDIENCE = DEFAULT_AUDIENCE

@dataclass
class Keys:
    private: rsa.RSAPrivateKey
    other: rsa.RSAPrivateKey

    @property
    def public(self):
        return self.private.public_key()


@pytest.fixture(scope="session")
def keys() -> Keys:
    gen = lambda: rsa.generate_private_key(public_exponent=65537, key_size=2048)  # noqa: E731
    return Keys(gen(), gen())


@pytest.fixture
def verifier(keys) -> JwtVerifier:
    settings = OidcSettings(issuer=ISSUER, audience=AUDIENCE, jwks_url="http://unused/certs")
    return JwtVerifier(settings, key_provider=lambda _token: keys.public)


def make_claims(**over) -> dict:
    now = int(time.time())
    claims = {
        "iss": ISSUER, "aud": AUDIENCE, "sub": "u-1", "preferred_username": "alice",
        "iat": now, "exp": now + 300,
    }  # fmt: skip
    claims.update(over)
    return {k: v for k, v in claims.items() if v is not None}


def make_token(key, claims=None, algorithm="RS256", **headers) -> str:
    return pyjwt.encode(claims or make_claims(), key, algorithm=algorithm, headers=headers or None)
