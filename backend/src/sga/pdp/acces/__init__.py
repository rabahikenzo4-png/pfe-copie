"""PDP par famille (refonte v2) : RBAC, ABAC, MLS, UCON, SoD, k-anonymat sur les clients distincts.

Écrit à côté de l'ancien PDP (`sga.pdp`, par rôle) : P6 bascule le pipeline sur celui-ci puis
supprime l'ancien. Règle non négociable : ce paquet n'importe JAMAIS de LLM (ADR 0002).

- `Moteur.decider` : décision d'accès aux données, moteur Python exécuté à chaque requête ;
- `decider_action` : actions de gestion avec séparation des tâches (S1, S2) ;
- `z3_preuves` : mêmes règles encodées en logique, invariants prouvés en CI et sur les matrices
  candidates de l'optimiseur (P7).
"""

from sga.pdp.acces.actions import ACTIONS, decider_action
from sga.pdp.acces.matrice import (
    Matrice,
    MatriceError,
    charger_matrice,
    construire,
    verifier_matrice,
)
from sga.pdp.acces.modele import (
    Decision,
    DecisionAction,
    DecisionColonne,
    Demande,
    Mode,
    Principal,
    Verdict,
)
from sga.pdp.acces.moteur import Moteur

__all__ = [
    "ACTIONS",
    "Decision",
    "DecisionAction",
    "DecisionColonne",
    "Demande",
    "Matrice",
    "MatriceError",
    "Mode",
    "Moteur",
    "Principal",
    "Verdict",
    "charger_matrice",
    "construire",
    "decider_action",
    "verifier_matrice",
]
