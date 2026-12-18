"""Émission des jetons d'accès (JWT RS256) et des jetons de rafraîchissement opaques.

Contrat : docs/contrats/jeton.md. Le jeton d'accès ne porte que ce que dit le contrat (famille,
poste, produit, fin de contrat) ; il n'est pas cru sur parole pour l'état du compte (`controle`).
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt as pyjwt

from sga.auth.cles import Cles
from sga.auth.modele import Compte, Jetons

DUREE_ACCES = timedelta(minutes=15)
DUREE_REFRESH = timedelta(hours=8)


def nouveau_refresh() -> str:
    """Jeton opaque de 256 bits : seul son SHA-256 est conservé en base."""
    return secrets.token_urlsafe(32)


def hacher_refresh(jeton: str) -> bytes:
    return hashlib.sha256(jeton.encode()).digest()


def _iso_z(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


class Emetteur:
    def __init__(
        self,
        cles: Cles,
        issuer: str,
        audience: str,
        duree_acces: timedelta = DUREE_ACCES,
        duree_refresh: timedelta = DUREE_REFRESH,
    ) -> None:
        self.cles, self.issuer, self.audience = cles, issuer, audience
        self.duree_acces, self.duree_refresh = duree_acces, duree_refresh

    def claims(self, compte: Compte, maintenant: datetime) -> dict:
        iat = int(maintenant.timestamp())  # secondes entières : voir le contrôle de révocation
        claims: dict = {
            "iss": self.issuer, "aud": self.audience, "sub": compte.sub,
            "iat": iat, "exp": iat + int(self.duree_acces.total_seconds()),
            "jti": str(uuid.uuid4()),
            "famille": compte.famille, "poste": compte.poste,
        }  # fmt: skip
        if compte.produit is not None:  # PRD seulement
            claims["produit"] = compte.produit
        if compte.valid_until is not None:  # absent pour un CDI
            claims["valid_until"] = _iso_z(compte.valid_until)
        return claims

    def jetons(self, compte: Compte, maintenant: datetime) -> tuple[Jetons, bytes]:
        """Nouveau couple de jetons, et le haché du jeton de rafraîchissement à enregistrer."""
        claims = self.claims(compte, maintenant)
        acces = pyjwt.encode(
            claims, self.cles.privee, algorithm="RS256", headers={"kid": self.cles.kid}
        )
        refresh = nouveau_refresh()
        emis = Jetons(
            acces=acces,
            acces_expire_le=datetime.fromtimestamp(claims["exp"], UTC),
            refresh=refresh,
            refresh_expire_le=maintenant + self.duree_refresh,
        )
        return emis, hacher_refresh(refresh)
