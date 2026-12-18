"""Étape `semantique` : contexte visible (Neo4j + PDP), LLM n° 1, validation déterministe.

Le LLM reçoit uniquement ce que la famille peut voir et ne produit qu'un JSON. Tout ce qu'il
écrit est revalidé : un nom inconnu ou invisible est refusé (`Rejet`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from sga.llm.client import LlmClient, LlmError
from sga.llm.traduction import traduire
from sga.pdp.acces import Moteur, Principal
from sga.pep.copilote.erreurs import ComposantIndisponible, Refus
from sga.semantique.contexte import Contexte, calculer_contexte
from sga.semantique.modele import Jointure, ModeleSemantique
from sga.semantique.validation import Rejet, RequeteValidee, valider


class Graphe(Protocol):
    """Ce que le pipeline demande à Neo4j (`GrapheSemantique`) ; lève `GrapheIndisponible`."""

    def candidats(self, famille: str) -> dict[str, set[str]]: ...

    def synonymes(self) -> list[tuple[str, str, str]]: ...

    def chemin(self, racine: str, cible: str) -> tuple[Jointure, ...]: ...


@dataclass(frozen=True)
class Interpretation:
    brute: dict[str, Any]  # JSON du LLM, conforme au schéma (la validation l'a vérifié)
    requete: RequeteValidee
    contexte: Contexte


# Motifs de `Rejet` -> motif d'API. Tout motif absent de cette table devient `hors_perimetre`.
_MOTIFS_REJET = {"requete_invalide": "hors_perimetre", "document_indisponible": "hors_perimetre"}


def interpreter(
    question: str,
    principal: Principal,
    *,
    modele: ModeleSemantique,
    moteur: Moteur,
    graphe: Graphe,
    llm: LlmClient,
    maintenant: datetime,
) -> Interpretation:
    contexte = calculer_contexte(
        modele, moteur, principal, maintenant,
        candidats=graphe.candidats(principal.famille), synonymes=graphe.synonymes(),
    )  # fmt: skip
    if contexte.vide:
        raise Refus("rbac", "contexte_vide", "Aucune donnée n'est ouverte à votre profil.")
    try:
        brute = traduire(llm, question, contexte, modele)
    except LlmError as exc:
        raise ComposantIndisponible("llm") from exc
    try:
        requete = valider(brute, contexte, modele)
    except Rejet as rejet:
        raise Refus(_MOTIFS_REJET.get(rejet.motif, "hors_perimetre"), rejet.motif,
                    rejet.explication) from rejet  # fmt: skip
    return Interpretation(brute, requete, contexte)
