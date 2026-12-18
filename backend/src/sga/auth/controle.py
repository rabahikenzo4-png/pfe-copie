"""PEP d'entrée : contrôles faits à chaque requête sur le jeton d'accès (docs/contrats/jeton.md, 4).

Dans l'ordre : jeton présent, signature et claims standard, claims métier, révocation, état du
compte et fin de contrat, cohérence avec la base. Le jeton n'est jamais cru seul : un jeton valide
d'un compte désactivé, expiré ou dont le poste a changé est refusé. Base injoignable : 503.

La révocation est lue **à chaque requête** (elle doit être immédiate) ; l'état du compte est mis en
cache 30 secondes au plus.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from datetime import UTC, datetime
from typing import Any

from sga.auth.erreurs import ErreurApi, non_authentifie
from sga.auth.modele import Compte
from sga.auth.stockage import Stockage
from sga.iam.jwt import AuthError, AuthUnavailable, JwtVerifier, _parse_valid_until
from sga.pdp.acces.modele import Principal

TTL_COMPTE = 30.0  # secondes


def _horloge_utc() -> datetime:
    return datetime.now(UTC)


def _indisponible() -> ErreurApi:
    return ErreurApi(503, "authentification_indisponible", "Authentification indisponible.")


class Controleur:
    def __init__(
        self,
        verifier: JwtVerifier,
        stockage: Stockage,
        familles: Collection[str],
        *,
        ttl: float = TTL_COMPTE,
        horloge: Callable[[], datetime] = _horloge_utc,
    ) -> None:
        self.verifier, self.stockage, self.familles = verifier, stockage, frozenset(familles)
        self.ttl, self.horloge = ttl, horloge
        self._cache: dict[str, tuple[float, Compte]] = {}

    # --- lecture des claims ---------------------------------------------------------------------
    def _claims(self, claims: dict[str, Any]) -> tuple[str, str, str, str | None, int]:
        sub, famille, poste = claims.get("sub"), claims.get("famille"), claims.get("poste")
        produit, iat = claims.get("produit"), claims.get("iat")
        champs_ok = all(isinstance(v, str) and v for v in (sub, famille, poste))
        iat_ok = isinstance(iat, int) and not isinstance(iat, bool)
        produit_ok = produit is None or (isinstance(produit, str) and bool(produit))
        try:
            _parse_valid_until(claims.get("valid_until"))
        except AuthError:
            valid_until_ok = False
        else:
            valid_until_ok = True
        if not (champs_ok and iat_ok and produit_ok and valid_until_ok):
            raise non_authentifie("claims_invalides", "Jeton invalide.")
        if famille not in self.familles or (famille == "PRD") != (produit is not None):
            raise non_authentifie("claims_invalides", "Jeton invalide.")
        return sub, famille, poste, produit, iat  # type: ignore[return-value]

    # --- état du compte -------------------------------------------------------------------------
    def _compte(self, sub: str, maintenant: datetime) -> Compte | None:
        en_cache = self._cache.get(sub)
        if en_cache is not None and maintenant.timestamp() - en_cache[0] < self.ttl:
            return en_cache[1]
        try:
            compte = self.stockage.compte(sub)
        except Exception as exc:
            raise _indisponible() from exc
        if compte is None:
            self._cache.pop(sub, None)
        else:
            self._cache[sub] = (maintenant.timestamp(), compte)
        return compte

    # --- contrôle -------------------------------------------------------------------------------
    def authentifier(self, jeton: str | None) -> Principal:
        if not jeton:
            raise non_authentifie("jeton_absent", "Authentification requise.")
        maintenant = self.horloge()
        try:
            claims = self.verifier.verify_claims(jeton)
        except AuthUnavailable as exc:
            raise _indisponible() from exc
        except AuthError as exc:
            if str(exc) == "token_expired":
                raise non_authentifie("jeton_expire", "Session expirée.") from exc
            raise non_authentifie("jeton_invalide", "Jeton invalide.") from exc
        sub, famille, poste, produit, iat = self._claims(claims)
        try:
            coupure = self.stockage.revoque_avant(sub)
        except Exception as exc:
            raise _indisponible() from exc
        if coupure is not None and iat <= coupure:  # `iat` est en secondes entières
            raise non_authentifie("jeton_revoque", "Session révoquée.")
        compte = self._compte(sub, maintenant)
        if compte is None or not compte.actif:
            raise non_authentifie("compte_inactif", "Compte inactif.")
        if compte.expire(maintenant):
            raise non_authentifie("contrat_expire", "Contrat arrivé à son terme.")
        if (compte.famille, compte.poste, compte.produit) != (famille, poste, produit):
            raise non_authentifie("claims_perimes", "Session périmée, reconnectez-vous.")
        return compte.principal()  # valeurs de la base : la source de vérité d'exécution
