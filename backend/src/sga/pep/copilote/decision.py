"""Étape `decision` : le PDP (moteur Python de `sga.pdp.acces`) décide, jamais le LLM.

Les colonnes demandées sont celles du catalogue que la requête touche (axes, indicateurs, filtres).
La demande est agrégée et le plus petit groupe est garanti par le `HAVING >= k` du SQL compilé ;
le détecteur d'inférence intervient plus tard (après l'audit « requête »), c'est pourquoi
`inference_ok` vaut ici `True`.
"""

from __future__ import annotations

from datetime import datetime

from sga.pdp.acces import Decision, Demande, Moteur, Principal
from sga.pep.copilote.erreurs import Refus
from sga.semantique.modele import ModeleSemantique
from sga.semantique.validation import RequeteValidee

# Violation du PDP -> motif d'API, du plus au moins prioritaire. Une violation inconnue donne
# `rbac` (fail-closed : jamais de motif vide).
_MOTIFS = (
    ("famille_inconnue", "rbac"), ("rbac", "rbac"), ("export", "rbac"), ("agregat", "rbac"),
    ("portee", "abac"), ("mls", "mls"), ("ucon", "ucon"), ("k_anonymat", "k_anonymat"),
    ("finalite", "finalite"), ("inference", "inference"),
    ("colonne_inconnue", "hors_perimetre"), ("aucune_colonne", "hors_perimetre"),
)  # fmt: skip
_EXPLICATIONS = {
    "rbac": "Votre profil n'a pas le droit de consulter ces données.",
    "abac": "Ces données sont hors de votre périmètre (produit).",
    "mls": "Votre habilitation ne couvre pas le niveau de ces données.",
    "ucon": "Votre accès a expiré ou n'est plus valable.",
    "k_anonymat": "Le résultat porterait sur un groupe trop petit.",
    "finalite": "La finalité de la demande n'est pas admise pour votre profil.",
    "inference": "La demande est refusée par le contrôle anti-inférence.",
    "hors_perimetre": "La demande ne correspond à aucune donnée connue.",
}


def decider(
    requete: RequeteValidee,
    modele: ModeleSemantique,
    moteur: Moteur,
    principal: Principal,
    maintenant: datetime,
) -> Decision:
    return moteur.decider(
        Demande(
            principal, requete.colonnes_catalogue(modele), agrege=True, maintenant=maintenant,
            inference_ok=True, taille_groupe=moteur.matrice.k,
        )  # fmt: skip
    )


def violations(decision: Decision) -> tuple[str, ...]:
    """Toutes les violations de la décision, colonnes puis demande, sans doublon."""
    vues = [v for c in decision.colonnes for v in c.violations] + list(decision.violations)
    return tuple(dict.fromkeys(vues))


def refus_de(decision: Decision) -> Refus:
    """Le `Refus` d'une décision non accordée (à n'appeler que dans ce cas).

    Le motif et le code d'audit viennent de la violation la plus prioritaire de `_MOTIFS`."""
    trouvees = violations(decision)
    choisie = next(((v, m) for v, m in _MOTIFS if v in trouvees), None)
    if choisie is None:  # violation inconnue (ou aucune) : fail-closed
        choisie = (trouvees[0] if trouvees else "refuse", "rbac")
    violation, motif = choisie
    return Refus(motif, f"pdp:{violation}", _EXPLICATIONS[motif])
