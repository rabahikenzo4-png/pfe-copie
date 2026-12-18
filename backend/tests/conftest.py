import time
from dataclasses import dataclass

import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from sga.iam.jwt import DEFAULT_AUDIENCE, DEFAULT_ISSUER, JwtVerifier, OidcSettings

ISSUER = DEFAULT_ISSUER
AUDIENCE = DEFAULT_AUDIENCE

PROFILS = {
    "Analyste_Marketing": ("Pôle Commercial Retail & Marketing", "Confidentiel-Métier"),
    "Data_Scientist": ("Pôle Commercial Retail & Marketing", "Restreint-Analytique"),
    "Product_Owner": ("Pôle Commercial Retail & Marketing", "Confidentiel-Métier (Agrégé)"),
    "Data_Engineer": ("Pôle Support & Opérations — DSI / Data Office", "Technique-Admin"),
    "Auditeur_Interne": ("Direction de l'Audit / Direction Conformité", "Audit-Global"),
}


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


def make_claims(role="Analyste_Marketing", **over) -> dict:
    direction, mls = PROFILS.get(role, ("Direction X", "Audit-Global"))
    now = int(time.time())
    claims = {
        "iss": ISSUER, "aud": AUDIENCE, "sub": "u-1", "preferred_username": "alice",
        "iat": now, "exp": now + 300, "role": role, "direction": direction, "mls": mls,
    }  # fmt: skip
    claims.update(over)
    return {k: v for k, v in claims.items() if v is not None}


def make_token(key, claims=None, algorithm="RS256", **headers) -> str:
    return pyjwt.encode(claims or make_claims(), key, algorithm=algorithm, headers=headers or None)


class NullRevocations:
    """Registre de révocation neutre (tests qui ne portent pas sur la révocation, Phase 8)."""

    def revoked_before(self, sub):
        return None


@pytest.fixture(autouse=True)
def _registre_de_revocation_neutre():
    from sga.main import app
    from sga.pep.entry import get_revocations

    app.dependency_overrides[get_revocations] = lambda: NullRevocations()
    yield
    app.dependency_overrides.pop(get_revocations, None)
