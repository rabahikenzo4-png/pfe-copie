"""Gestion des comptes par la famille AUD : consulter, révoquer, mener la revue des accès.

AUD ne **crée** ni ne **modifie** aucun compte (ce serait se donner des droits : SoD S4, voir le
chargeur) et n'agit jamais sur son propre compte (S1). Chaque autorisation vient du PDP
(`decider_action`) ; chaque opération est inscrite dans le journal d'audit.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from sga.auth.erreurs import ErreurApi
from sga.auth.modele import Compte, Revue
from sga.auth.stockage import Stockage
from sga.pdp.acces import decider_action
from sga.pdp.acces.modele import Principal

Audit = Callable[[str, str, str, Mapping[str, Any]], Any]
DECISIONS = ("confirme", "a_revoquer")
ECHEANCE = timedelta(days=30)  # une fin de contrat sous 30 jours est signalée


def _horloge_utc() -> datetime:
    return datetime.now(UTC)


def _iso(moment: datetime | None) -> str | None:
    return None if moment is None else moment.isoformat()


class GestionComptes:
    def __init__(
        self,
        stockage: Stockage,
        audit: Audit,
        horloge: Callable[[], datetime] = _horloge_utc,
    ) -> None:
        self.stockage, self._audit, self.horloge = stockage, audit, horloge

    # --- autorisation et journal ----------------------------------------------------------------
    def _autoriser(
        self, principal: Principal, action: str, cible: str | None = None
    ) -> datetime:
        maintenant = self.horloge()
        decision = decider_action(principal, action, maintenant, cible=cible)
        if not decision.autorisee:
            raise ErreurApi(
                403, "acces_refuse", "Action non autorisée.",
                extra={"motif": list(decision.violations)},
            )  # fmt: skip
        return maintenant

    def _journaliser(
        self, principal: Principal, evenement: str, payload: Mapping[str, Any]
    ) -> None:
        try:
            self._audit(principal.sub, principal.famille, evenement, payload)
        except Exception as exc:
            raise ErreurApi(503, "audit_indisponible", "Journal d'audit indisponible.") from exc

    def _compte(self, sub: str) -> Compte:
        compte = self.stockage.compte(sub)
        if compte is None:
            raise ErreurApi(404, "compte_inconnu", "Compte inconnu.")
        return compte

    # --- consultation ---------------------------------------------------------------------------
    @staticmethod
    def _vue(compte: Compte, maintenant: datetime) -> dict[str, Any]:
        fin = compte.valid_until
        return {
            "sub": compte.sub, "login": compte.login, "nom": compte.nom, "prenom": compte.prenom,
            "poste": compte.poste, "famille": compte.famille, "produit": compte.produit,
            "valid_until": _iso(fin), "actif": compte.actif,
            "desactive_par": compte.desactive_par,
            "motif_desactivation": compte.motif_desactivation,
            "verrouille": compte.verrouille(maintenant),
            "derniere_connexion": _iso(compte.derniere_connexion),
            "echeance_proche": fin is not None and maintenant <= fin <= maintenant + ECHEANCE,
        }  # fmt: skip

    def lister(self, principal: Principal) -> list[dict[str, Any]]:
        maintenant = self._autoriser(principal, "comptes.consulter")
        return [self._vue(c, maintenant) for c in self.stockage.comptes()]

    # --- révocation -----------------------------------------------------------------------------
    def revoquer(self, principal: Principal, sub: str, motif: str) -> dict[str, Any]:
        """Invalide les jetons et sessions, et bloque le compte.

        La révocation est restrictive : elle reste acquise même si le journal d'audit est
        indisponible (l'erreur est alors signalée).
        """
        maintenant = self._autoriser(principal, "comptes.revoquer", cible=sub)
        self._compte(sub)
        self.stockage.revoquer(sub, motif, principal.sub, maintenant, desactiver=True)
        self._journaliser(principal, "auth_revocation", {"cible": sub, "motif": motif})
        return {"sub": sub, "revoque_le": maintenant.isoformat()}

    # --- revue des accès ------------------------------------------------------------------------
    def revue(self, principal: Principal, campagne: str) -> list[dict[str, Any]]:
        maintenant = self._autoriser(principal, "comptes.consulter")
        revues = {r.sub_revu: r for r in self.stockage.revues(campagne)}
        lignes = []
        for compte in self.stockage.comptes():
            r = revues.get(compte.sub)
            lignes.append(
                {
                    **self._vue(compte, maintenant),
                    "decision": r.decision if r else None,
                    "commentaire": r.commentaire if r else None,
                    "revu_par": r.revu_par if r else None,
                    "revu_le": _iso(r.revu_le) if r else None,
                }
            )
        return lignes

    def decider_revue(
        self, principal: Principal, campagne: str, sub: str, decision: str, commentaire: str | None
    ) -> dict[str, Any]:
        maintenant = self._autoriser(principal, "revue.decider", cible=sub)
        if decision not in DECISIONS:
            raise ErreurApi(422, "requete_invalide", f"Décision attendue : {', '.join(DECISIONS)}.")
        self._compte(sub)
        self.stockage.enregistrer_revue(
            Revue(campagne, sub, decision, commentaire, principal.sub, maintenant)
        )
        self._journaliser(
            principal, "revue_acces", {"campagne": campagne, "cible": sub, "decision": decision}
        )
        return {"campagne": campagne, "sub": sub, "decision": decision}
