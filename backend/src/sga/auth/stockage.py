"""Magasin des comptes, sessions, révocations et revues : contrat et version en mémoire.

`StockageMemoire` est la référence : les mêmes tests s'exécutent contre elle et contre la version
PostgreSQL (`stockage_pg`), ce qui garantit que les deux se comportent à l'identique.
"""

from __future__ import annotations

import threading
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Protocol

from sga.auth.modele import SYSTEME, Compte, Revue
from sga.pdp.acces.matrice import Poste


class Stockage(Protocol):
    # --- lecture ---
    def compte(self, sub: str) -> Compte | None: ...
    def compte_par_login(self, login: str) -> Compte | None: ...
    def comptes(self) -> list[Compte]: ...
    def revoque_avant(self, sub: str) -> int | None:
        """Seconde (epoch, entière, arrondie par défaut) avant laquelle les jetons sont révoqués."""

    # --- connexion ---
    def echec_connexion(
        self, sub: str, maintenant: datetime, max_echecs: int, duree_verrou_s: int
    ) -> bool:
        """Compte un échec ; renvoie True si le compte vient d'être verrouillé."""

    def succes_connexion(self, sub: str, maintenant: datetime) -> None: ...

    # --- sessions (jeton de rafraîchissement, stocké haché) ---
    def creer_session(
        self, sub: str, hache: bytes, cree_le: datetime, expire_le: datetime
    ) -> None: ...
    def consommer_session(self, hache: bytes, maintenant: datetime) -> str | None:
        """Supprime la session et renvoie son `sub` si elle existe et n'est pas expirée."""

    def supprimer_sessions(self, sub: str) -> int: ...

    # --- révocation ---
    def revoquer(
        self, sub: str, motif: str, par: str, maintenant: datetime, desactiver: bool
    ) -> None:
        """Invalide les jetons et supprime les sessions ; bloque aussi le compte si `desactiver`."""

    # --- revue des accès ---
    def enregistrer_revue(self, revue: Revue) -> None: ...
    def revues(self, campagne: str) -> list[Revue]: ...

    # --- administration (chargeur, mot de passe, réactivation) ---
    def postes(self) -> list[Poste]: ...
    def enregistrer_postes(self, postes: list[Poste]) -> None: ...
    def creer_compte(self, compte: Compte, maintenant: datetime) -> None: ...
    def mettre_a_jour_compte(self, compte: Compte, maintenant: datetime) -> None: ...
    def desactiver(self, sub: str, par: str, motif: str, maintenant: datetime) -> None: ...
    def reactiver(self, sub: str) -> None: ...
    def definir_mot_de_passe(self, sub: str, hache: str, maintenant: datetime) -> None: ...


class StockageMemoire:
    def __init__(self) -> None:
        self._verrou = threading.RLock()
        self._comptes: dict[str, Compte] = {}
        self._sessions: dict[bytes, tuple[str, datetime]] = {}
        self._revocations: dict[str, datetime] = {}
        self._revues: dict[tuple[str, str], Revue] = {}
        self._postes: dict[str, Poste] = {}

    # --- lecture ---
    def compte(self, sub: str) -> Compte | None:
        return self._comptes.get(sub)

    def compte_par_login(self, login: str) -> Compte | None:
        return next((c for c in self._comptes.values() if c.login == login), None)

    def comptes(self) -> list[Compte]:
        return sorted(self._comptes.values(), key=lambda c: c.sub)

    def revoque_avant(self, sub: str) -> int | None:
        moment = self._revocations.get(sub)
        return None if moment is None else int(moment.timestamp())

    # --- connexion ---
    def echec_connexion(
        self, sub: str, maintenant: datetime, max_echecs: int, duree_verrou_s: int
    ) -> bool:
        with self._verrou:
            c = self._comptes[sub]
            echecs = c.echecs_connexion + 1
            if echecs >= max_echecs:
                fin = maintenant + timedelta(seconds=duree_verrou_s)
                self._comptes[sub] = replace(c, echecs_connexion=0, verrouille_jusqua=fin)
                return True
            self._comptes[sub] = replace(c, echecs_connexion=echecs)
            return False

    def succes_connexion(self, sub: str, maintenant: datetime) -> None:
        with self._verrou:
            c = self._comptes[sub]
            self._comptes[sub] = replace(
                c, echecs_connexion=0, verrouille_jusqua=None, derniere_connexion=maintenant
            )

    # --- sessions ---
    def creer_session(
        self, sub: str, hache: bytes, cree_le: datetime, expire_le: datetime
    ) -> None:
        with self._verrou:
            self._sessions = {h: v for h, v in self._sessions.items() if v[1] > cree_le}
            self._sessions[hache] = (sub, expire_le)

    def consommer_session(self, hache: bytes, maintenant: datetime) -> str | None:
        with self._verrou:
            session = self._sessions.pop(hache, None)
        if session is None or session[1] <= maintenant:
            return None
        return session[0]

    def supprimer_sessions(self, sub: str) -> int:
        with self._verrou:
            avant = len(self._sessions)
            self._sessions = {h: v for h, v in self._sessions.items() if v[0] != sub}
            return avant - len(self._sessions)

    # --- révocation ---
    def revoquer(
        self, sub: str, motif: str, par: str, maintenant: datetime, desactiver: bool
    ) -> None:
        if par == sub:
            raise ValueError("personne ne se révoque soi-même (SoD S1)")
        with self._verrou:
            self._marquer_revocation(sub, maintenant)
            self.supprimer_sessions(sub)
            if desactiver:
                self.desactiver(sub, par, motif, maintenant)

    def _marquer_revocation(self, sub: str, maintenant: datetime) -> None:
        ancien = self._revocations.get(sub)  # le seuil ne recule jamais
        self._revocations[sub] = maintenant if ancien is None else max(ancien, maintenant)

    # --- revue des accès ---
    def enregistrer_revue(self, revue: Revue) -> None:
        if revue.revu_par == revue.sub_revu:
            raise ValueError("personne ne révise son propre compte (SoD S1)")
        self._revues[(revue.campagne, revue.sub_revu)] = revue

    def revues(self, campagne: str) -> list[Revue]:
        return sorted(
            (r for r in self._revues.values() if r.campagne == campagne), key=lambda r: r.sub_revu
        )

    # --- administration ---
    def postes(self) -> list[Poste]:
        return sorted(self._postes.values(), key=lambda p: p.code)

    def enregistrer_postes(self, postes: list[Poste]) -> None:
        """Un poste retiré de la matrice disparaît, sauf si un compte le porte encore."""
        with self._verrou:
            nouveaux = {p.code: p for p in postes}
            for code in {c.poste for c in self._comptes.values()} - set(nouveaux):
                if code in self._postes:
                    nouveaux[code] = self._postes[code]
            self._postes = nouveaux

    def creer_compte(self, compte: Compte, maintenant: datetime) -> None:
        with self._verrou:
            if compte.sub in self._comptes or self.compte_par_login(compte.login):
                raise ValueError("sub ou login déjà utilisé")
            self._comptes[compte.sub] = compte

    def mettre_a_jour_compte(self, compte: Compte, maintenant: datetime) -> None:
        """Met à jour identité et poste ; l'état d'exécution (mot de passe, verrou) est conservé."""
        with self._verrou:
            ancien = self._comptes[compte.sub]
            self._comptes[compte.sub] = replace(
                ancien, login=compte.login, nom=compte.nom, prenom=compte.prenom,
                poste=compte.poste, famille=compte.famille, produit=compte.produit,
                valid_until=compte.valid_until, version_source=compte.version_source,
            )  # fmt: skip

    def desactiver(self, sub: str, par: str, motif: str, maintenant: datetime) -> None:
        with self._verrou:
            c = self._comptes[sub]
            self._comptes[sub] = replace(
                c, actif=False, desactive_par=par, motif_desactivation=motif
            )

    def reactiver(self, sub: str) -> None:
        with self._verrou:
            c = self._comptes[sub]
            self._comptes[sub] = replace(
                c, actif=True, desactive_par=None, motif_desactivation=None
            )

    def definir_mot_de_passe(self, sub: str, hache: str, maintenant: datetime) -> None:
        with self._verrou:
            c = self._comptes[sub]
            self._comptes[sub] = replace(
                c, mot_de_passe_hache=hache, echecs_connexion=0, verrouille_jusqua=None
            )
            self._marquer_revocation(sub, maintenant)
            self.supprimer_sessions(sub)


__all__ = ["SYSTEME", "Stockage", "StockageMemoire"]
