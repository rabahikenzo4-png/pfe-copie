"""Service d'authentification : connexion durcie, rafraîchissement, déconnexion, profils de démo.

Règles (rapport v2, partie 10.4) :
- un login inconnu, un mauvais mot de passe, un compte verrouillé, désactivé ou expiré donnent
  **la même réponse** (401 `identifiants_invalides`) et **le même travail** (un calcul argon2) ;
- 5 échecs de mot de passe verrouillent le compte 15 minutes ; la limite par adresse IP s'ajoute ;
- toute connexion, tout échec, tout verrouillage et toute déconnexion est inscrit dans le journal
  d'audit chaîné, **avant** d'émettre un jeton : si le journal est indisponible, on refuse.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from sga.auth.erreurs import ErreurApi
from sga.auth.jetons import Emetteur, hacher_refresh
from sga.auth.limite import LimiteDebit
from sga.auth.modele import SYSTEME, Compte, Jetons
from sga.auth.motdepasse import verifier_a_temps_uniforme
from sga.auth.stockage import Stockage

Audit = Callable[[str, str, str, Mapping[str, Any]], Any]
MAX_ECHECS = 5
DUREE_VERROU = timedelta(minutes=15)
ANONYME = "anonyme"


def _horloge_utc() -> datetime:
    return datetime.now(UTC)


class AuthService:
    def __init__(
        self,
        stockage: Stockage,
        emetteur: Emetteur,
        audit: Audit,
        *,
        limite: LimiteDebit | None = None,
        horloge: Callable[[], datetime] = _horloge_utc,
        max_echecs: int = MAX_ECHECS,
        duree_verrou: timedelta = DUREE_VERROU,
        demo: bool = False,
    ) -> None:
        self.stockage, self.emetteur, self._audit = stockage, emetteur, audit
        self.limite, self.horloge = limite, horloge
        self.max_echecs, self.duree_verrou, self.demo = max_echecs, duree_verrou, demo

    # --- journal --------------------------------------------------------------------------------
    def journaliser(
        self, sub: str, famille: str, evenement: str, payload: Mapping[str, Any]
    ) -> None:
        try:
            self._audit(sub, famille, evenement, payload)
        except Exception as exc:  # fail-closed : sans trace, pas d'opération
            raise ErreurApi(503, "audit_indisponible", "Journal d'audit indisponible.") from exc

    # --- connexion ------------------------------------------------------------------------------
    def connexion(self, login: str, mot_de_passe: str, ip: str) -> Jetons:
        maintenant = self.horloge()
        if self.limite is not None and not self.limite.autoriser(ip, maintenant.timestamp()):
            raise ErreurApi(429, "trop_de_requetes", "Trop de tentatives, réessayez plus tard.")
        login = login.strip().lower()
        compte = self.stockage.compte_par_login(login)
        hache = compte.mot_de_passe_hache if compte else None
        ok = verifier_a_temps_uniforme(hache, mot_de_passe)  # toujours un calcul complet
        raison = self._raison_du_refus(compte, ok, maintenant)
        if raison is not None:
            self._echec(compte, login, raison, ip, maintenant)
            raise ErreurApi(401, "identifiants_invalides", "Identifiant ou mot de passe incorrect.")
        assert compte is not None  # noqa: S101 - garanti : aucun refus
        self.journaliser(compte.sub, compte.famille, "auth_connexion", {"login": login, "ip": ip})
        self.stockage.succes_connexion(compte.sub, maintenant)
        return self._ouvrir_session(compte, maintenant)

    @staticmethod
    def _raison_du_refus(compte: Compte | None, ok: bool, maintenant: datetime) -> str | None:
        if compte is None:
            return "login_inconnu"
        if compte.mot_de_passe_hache is None:
            return "sans_mot_de_passe"
        if compte.verrouille(maintenant):  # avant le mot de passe : un verrou ne se prolonge pas
            return "verrouille"
        if not ok:
            return "mot_de_passe"
        if not compte.actif:
            return "compte_inactif"
        if compte.expire(maintenant):
            return "contrat_expire"
        return None

    def _echec(
        self, compte: Compte | None, login: str, raison: str, ip: str, maintenant: datetime
    ) -> None:
        sub, famille = (compte.sub, compte.famille) if compte else (ANONYME, ANONYME)
        verrouille = False
        if compte is not None and raison == "mot_de_passe":
            verrouille = self.stockage.echec_connexion(
                compte.sub, maintenant, self.max_echecs, int(self.duree_verrou.total_seconds())
            )
        details = {"login": login[:100], "raison": raison, "ip": ip}
        self.journaliser(sub, famille, "auth_echec", details)
        if verrouille:
            jusqua = (maintenant + self.duree_verrou).isoformat()
            self.journaliser(sub, famille, "auth_verrouillage", {"login": login, "jusqua": jusqua})

    def _ouvrir_session(self, compte: Compte, maintenant: datetime) -> Jetons:
        jetons, hache = self.emetteur.jetons(compte, maintenant)
        self.stockage.creer_session(compte.sub, hache, maintenant, jetons.refresh_expire_le)
        return jetons

    # --- rafraîchissement et déconnexion ---------------------------------------------------------
    def rafraichir(self, refresh: str) -> Jetons:
        maintenant = self.horloge()
        sub = self.stockage.consommer_session(hacher_refresh(refresh), maintenant)
        compte = None if sub is None else self.stockage.compte(sub)
        if compte is None or not compte.actif or compte.expire(maintenant):
            raise ErreurApi(401, "session_invalide", "Session expirée ou invalide.")
        return self._ouvrir_session(compte, maintenant)

    def deconnexion(self, refresh: str | None, sub: str | None = None) -> None:
        """Supprime la session et invalide les jetons d'accès émis jusque-là (iam.revocation)."""
        maintenant = self.horloge()
        if refresh is not None:
            sub = self.stockage.consommer_session(hacher_refresh(refresh), maintenant) or sub
        compte = None if sub is None else self.stockage.compte(sub)
        if compte is None:
            return
        self.journaliser(compte.sub, compte.famille, "auth_deconnexion", {"login": compte.login})
        self.stockage.revoquer(compte.sub, "deconnexion", SYSTEME, maintenant, desactiver=False)

    # --- profils de démonstration (SGA_ENV=dev uniquement) ----------------------------------------
    def profils_demo(self) -> list[Compte]:
        self._exiger_demo()
        maintenant = self.horloge()
        return [c for c in self.stockage.comptes() if c.actif and not c.expire(maintenant)]

    def session_demo(self, sub: str) -> Jetons:
        self._exiger_demo()
        maintenant = self.horloge()
        compte = self.stockage.compte(sub)
        if compte is None:
            raise ErreurApi(404, "profil_inconnu", "Profil de démonstration inconnu.")
        if not compte.actif or compte.expire(maintenant):
            raise ErreurApi(403, "compte_inactif", "Ce compte n'est plus actif.")
        self.journaliser(compte.sub, compte.famille, "auth_demo_session", {"login": compte.login})
        return self._ouvrir_session(compte, maintenant)

    def _exiger_demo(self) -> None:
        if not self.demo:  # défense en profondeur : la route n'existe déjà pas hors dev
            raise ErreurApi(404, "introuvable", "Ressource introuvable.")
