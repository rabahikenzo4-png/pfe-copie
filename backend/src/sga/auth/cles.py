"""Clé de signature RS256 : génération, chargement, JWKS, rotation (contrat du jeton).

La clé privée vit dans un fichier PEM hors Git (`SGA_JWT_PRIVATE_KEY_FILE`). Pour une rotation,
la nouvelle clé reçoit un nouveau `kid` et l'ancienne clé **publique** reste publiée et acceptée
pendant 15 minutes (durée du jeton d'accès) : `SGA_JWT_PREVIOUS_PUBLIC_KEY_FILE` et
`SGA_JWT_PREVIOUS_KID`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jwt as pyjwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from sga.iam.jwt import AuthError

BITS_MIN = 2048
BITS_DEFAUT = 3072


class ClesError(RuntimeError):
    """Clé absente, illisible ou trop faible : l'API refuse de démarrer."""


def generer_cle_privee(chemin: Path, bits: int = BITS_DEFAUT) -> None:
    """Écrit une clé RSA au format PEM (PKCS#8). Refuse d'écraser une clé existante."""
    chemin = Path(chemin)
    if chemin.exists():
        raise ClesError(f"{chemin} existe déjà : aucune clé n'est écrasée")
    cle = rsa.generate_private_key(public_exponent=65537, key_size=bits)
    pem = cle.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(pem)
    chemin.chmod(0o600)  # sans effet sous Windows, utile ailleurs


@dataclass(frozen=True)
class Cles:
    kid: str
    privee: Any  # RSAPrivateKey
    publiques: dict[str, Any]  # kid -> RSAPublicKey : la courante et, en rotation, la précédente

    def jwks(self) -> dict[str, list[dict[str, Any]]]:
        """Clés publiques au format JWKS (RFC 7517), publiées sur /.well-known/jwks.json."""
        cles = []
        for kid, publique in self.publiques.items():
            jwk = RSAAlgorithm.to_jwk(publique, as_dict=True)
            cles.append({**jwk, "kid": kid, "use": "sig", "alg": "RS256"})
        return {"keys": cles}

    def fournisseur(self) -> Callable[[str], Any]:
        """Fournisseur de clé pour `JwtVerifier` : choisit la clé publique d'après le `kid`."""

        def cle_de(jeton: str) -> Any:
            try:
                kid = pyjwt.get_unverified_header(jeton).get("kid")
            except pyjwt.PyJWTError as exc:
                raise AuthError("malformed_token") from exc
            if kid not in self.publiques:
                raise AuthError("unknown_signing_key")
            return self.publiques[kid]

        return cle_de


def _lire(chemin: str | Path, ce_que_c_est: str) -> bytes:
    try:
        return Path(chemin).read_bytes()
    except OSError as exc:
        raise ClesError(f"{ce_que_c_est} illisible ({chemin}) : {exc.strerror}") from exc


def charger_cles(
    chemin_privee: str | Path,
    kid: str,
    chemin_publique_precedente: str | Path | None = None,
    kid_precedent: str | None = None,
) -> Cles:
    try:
        privee = serialization.load_pem_private_key(_lire(chemin_privee, "clé privée"), None)
    except (ValueError, TypeError) as exc:
        raise ClesError(f"clé privée invalide ({chemin_privee}) : {exc}") from exc
    if not isinstance(privee, rsa.RSAPrivateKey):
        raise ClesError("la clé de signature doit être une clé RSA (RS256)")
    if privee.key_size < BITS_MIN:
        raise ClesError(f"clé RSA de {privee.key_size} bits : {BITS_MIN} bits au minimum")
    publiques = {kid: privee.public_key()}
    if (chemin_publique_precedente is None) != (kid_precedent is None):
        raise ClesError("clé précédente : le fichier public et son kid vont ensemble")
    if chemin_publique_precedente is not None and kid_precedent is not None:
        if kid_precedent == kid:
            raise ClesError("clé précédente : le kid doit différer de celui de la clé courante")
        precedente = _lire(chemin_publique_precedente, "clé publique précédente")
        try:
            publiques[kid_precedent] = serialization.load_pem_public_key(precedente)
        except ValueError as exc:
            raise ClesError(f"clé publique précédente invalide : {exc}") from exc
    return Cles(kid, privee, publiques)


def ecrire_publique(cles: Cles, chemin: Path) -> None:
    """Écrit la clé publique courante (à conserver lors d'une rotation)."""
    pem = cles.publiques[cles.kid].public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    Path(chemin).write_bytes(pem)

