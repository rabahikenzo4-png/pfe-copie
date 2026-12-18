"""Assemblage de l'authentification depuis la configuration (utilisé par l'API)."""

from __future__ import annotations

from functools import lru_cache

from sga.audit.contexte import AuditAvecContexte
from sga.audit.store import PgAuditStore
from sga.auth.cles import Cles, charger_cles
from sga.auth.comptes import GestionComptes
from sga.auth.controle import Controleur
from sga.auth.jetons import Emetteur
from sga.auth.limite import LimiteDebit
from sga.auth.service import AuthService
from sga.auth.stockage import Stockage
from sga.auth.stockage_pg import StockagePg
from sga.iam.jwt import JwtVerifier, OidcSettings
from sga.pdp.acces.matrice import Matrice, charger_matrice
from sga.settings import get_settings

CONNEXIONS_PAR_MINUTE = 10


@lru_cache
def get_cles() -> Cles:
    s = get_settings()
    return charger_cles(
        s.jwt_private_key_file, s.jwt_kid, s.jwt_previous_public_key_file, s.jwt_previous_kid
    )


@lru_cache
def get_matrice() -> Matrice:
    return charger_matrice()


@lru_cache
def get_stockage() -> Stockage:
    return StockagePg(get_settings().auth_dsn)


@lru_cache
def get_audit():
    s = get_settings()
    return AuditAvecContexte(PgAuditStore(s.audit_writer_dsn), llm_mode=s.llm_mode).append


@lru_cache
def get_service() -> AuthService:
    oidc = OidcSettings()
    emetteur = Emetteur(get_cles(), oidc.issuer, oidc.audience)
    return AuthService(
        get_stockage(), emetteur, get_audit(),
        limite=LimiteDebit(CONNEXIONS_PAR_MINUTE, 60.0), demo=get_settings().mode_demo,
    )  # fmt: skip


@lru_cache
def get_controleur() -> Controleur:
    verifier = JwtVerifier(OidcSettings(), get_cles().fournisseur())
    return Controleur(verifier, get_stockage(), get_matrice().familles)


@lru_cache
def get_gestion() -> GestionComptes:
    return GestionComptes(get_stockage(), get_audit())


def cookies_securises() -> bool:
    """`Secure` partout sauf en développement local (HTTP)."""
    return get_settings().env != "dev"
