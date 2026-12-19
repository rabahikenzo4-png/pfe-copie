"""Couverture « de référence » : rejoue le vrai chemin du Copilot (contexte du PDP, validation).

Lent (un contexte par poste), donc réservé aux vérifications : tests de la version rapide
(`sga.optimiseur.couverture`) et contrôle final des solutions du front (P7.5).
"""

from __future__ import annotations

from datetime import UTC, datetime

from sga.optimiseur.corpus import Question
from sga.pdp.acces.matrice import Matrice
from sga.pdp.acces.modele import Principal
from sga.pdp.acces.moteur import Moteur
from sga.semantique.contexte import Contexte, calculer_contexte
from sga.semantique.modele import ModeleSemantique
from sga.semantique.validation import Rejet, valider

MAINTENANT = datetime(2026, 12, 19, 12, tzinfo=UTC)


def couverture_reference(
    matrice: Matrice, modele: ModeleSemantique, questions: list[Question]
) -> dict[str, float]:
    """Part des questions acceptées par le Copilot, par famille (poste de la question, sinon le
    premier de la famille)."""
    moteur = Moteur(matrice, modele.catalogue)
    contextes: dict[str, Contexte] = {}
    couvertes: dict[str, list[bool]] = {}
    for q in questions:
        poste = (
            matrice.postes[q.poste]
            if q.poste
            else next(p for p in matrice.postes.values() if p.famille == q.famille)
        )
        if poste.code not in contextes:
            principal = Principal(f"u-{poste.code}", poste.famille, poste.code, poste.produit)
            contextes[poste.code] = calculer_contexte(modele, moteur, principal, MAINTENANT)
        try:
            valider(q.requete, contextes[poste.code], modele)
        except Rejet:
            couvertes.setdefault(q.famille, []).append(False)
        else:
            couvertes.setdefault(q.famille, []).append(True)
    return {f: sum(r) / len(r) for f, r in couvertes.items()}
