"""Modèles de l'authentification : compte, session, revue des accès, jetons émis."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sga.pdp.acces.modele import Principal

SYSTEME = "systeme"  # acteur des opérations automatiques (chargeur, déconnexion)


@dataclass(frozen=True)
class Compte:
    sub: str
    login: str
    nom: str
    prenom: str
    poste: str
    famille: str
    produit: str | None = None
    valid_until: datetime | None = None
    mot_de_passe_hache: str | None = None
    actif: bool = True
    desactive_par: str | None = None  # `systeme` (chargeur) ou le sub de l'auditeur qui a révoqué
    motif_desactivation: str | None = None
    echecs_connexion: int = 0
    verrouille_jusqua: datetime | None = None
    derniere_connexion: datetime | None = None
    version_source: str = ""

    def verrouille(self, maintenant: datetime) -> bool:
        return self.verrouille_jusqua is not None and maintenant < self.verrouille_jusqua

    def expire(self, maintenant: datetime) -> bool:
        """Fin de contrat dépassée (UCON). La borne elle-même reste valide, comme dans le PDP."""
        return self.valid_until is not None and maintenant > self.valid_until

    def principal(self) -> Principal:
        return Principal(self.sub, self.famille, self.poste, self.produit, self.valid_until)


@dataclass(frozen=True)
class Revue:
    campagne: str
    sub_revu: str
    decision: str  # confirme | a_revoquer
    commentaire: str | None
    revu_par: str
    revu_le: datetime


@dataclass(frozen=True)
class Jetons:
    acces: str
    acces_expire_le: datetime
    refresh: str
    refresh_expire_le: datetime
