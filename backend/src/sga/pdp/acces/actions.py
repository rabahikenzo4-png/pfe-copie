"""Actions de gestion soumises à la séparation des tâches dynamique (rapport v2, partie 3.6).

Hors accès aux données : consulter le journal, révoquer un compte, mener la revue des accès,
choisir une matrice, demander et valider un export. Chaque action est réservée à une famille, et
certaines interdisent à l'acteur d'agir sur lui-même :
  - S1 (`interdit_sur_soi`) : on ne révoque ni ne révise son propre compte ;
  - S2 (`autre_que_demandeur`) : on ne valide pas son propre export de ciblage.
S3 (choisir ou fusionner une matrice) et S4 (créer un compte) sont des règles de processus,
vérifiées par la revue de code (auteur différent du relecteur), pas à l'exécution.
Une action inconnue ou une information manquante refuse (fail-closed).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sga.pdp.acces.modele import DecisionAction, Principal


@dataclass(frozen=True)
class RegleAction:
    familles: frozenset[str]
    interdit_sur_soi: bool = False  # S1 : la cible ne peut pas être l'acteur
    autre_que_demandeur: bool = False  # S2 : le demandeur ne peut pas être l'acteur


_AUD = frozenset({"AUD"})
_MKT = frozenset({"MKT"})

ACTIONS: dict[str, RegleAction] = {
    "journal.consulter": RegleAction(_AUD),
    "comptes.consulter": RegleAction(_AUD),
    "comptes.revoquer": RegleAction(_AUD, interdit_sur_soi=True),
    "revue.decider": RegleAction(_AUD, interdit_sur_soi=True),
    "optimiseur.consulter": RegleAction(_AUD),
    "optimiseur.choisir": RegleAction(_AUD),
    "campagne.creer": RegleAction(_MKT),
    "campagne.consulter": RegleAction(_MKT),
    "export.demander": RegleAction(_MKT),
    "export.valider": RegleAction(_MKT, autre_que_demandeur=True),
}


def decider_action(
    principal: Principal,
    action: str,
    maintenant: datetime,
    *,
    cible: str | None = None,
    demandeur: str | None = None,
) -> DecisionAction:
    """`cible` : sub du compte visé (S1) ; `demandeur` : sub de l'auteur de la demande (S2)."""
    if maintenant.tzinfo is None:
        raise ValueError("maintenant doit être un datetime avec fuseau horaire")
    regle = ACTIONS.get(action)
    if regle is None:
        return DecisionAction(False, action, ("action_inconnue",))
    violations: list[str] = []
    if principal.famille not in regle.familles:
        violations.append("famille")
    fin = principal.valid_until
    if fin is not None and maintenant > fin:
        violations.append("ucon")
    if regle.interdit_sur_soi:
        if cible is None:
            violations.append("cible_manquante")
        elif cible == principal.sub:
            violations.append("sod_violation")
    if regle.autre_que_demandeur:
        if demandeur is None:
            violations.append("demandeur_manquant")
        elif demandeur == principal.sub:
            violations.append("sod_violation")
    return DecisionAction(not violations, action, tuple(violations))
