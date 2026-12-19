"""Étape `semantique` : contexte visible (Neo4j + PDP), LLM n° 1, validation déterministe.

Le LLM reçoit uniquement ce que la famille peut voir et ne produit qu'un JSON. Tout ce qu'il
écrit est revalidé : un nom inconnu ou invisible est refusé (`Rejet`).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from sga.llm.client import LlmClient, LlmError
from sga.llm.traduction import traduire
from sga.pdp.acces import Moteur, Principal
from sga.pep.copilote.erreurs import ComposantIndisponible, Refus
from sga.rag.corpus import Document
from sga.rag.explication import definitions
from sga.semantique.contexte import Contexte, calculer_contexte
from sga.semantique.modele import Jointure, ModeleSemantique
from sga.semantique.validation import Rejet, RequeteValidee, question_documentaire, valider


class Graphe(Protocol):
    """Ce que le pipeline demande à Neo4j (`GrapheSemantique`) ; lève `GrapheIndisponible`."""

    def candidats(self, famille: str) -> dict[str, set[str]]: ...

    def synonymes(self) -> list[tuple[str, str, str]]: ...

    def chemin(self, racine: str, cible: str) -> tuple[Jointure, ...]: ...


class QuestionDocumentaire(Exception):  # noqa: N818 - contrôle de flux, comme `Refus`
    """Le LLM n° 1 a classé la question comme documentaire : la recherche prend le relais."""

    def __init__(
        self, question: str, brute: dict[str, Any], repli: Refus | None = None
    ) -> None:
        super().__init__(question)
        self.question, self.brute, self.repli = question, brute, repli


@dataclass(frozen=True)
class Interpretation:
    brute: dict[str, Any]  # JSON du LLM, conforme au schéma (la validation l'a vérifié)
    requete: RequeteValidee
    contexte: Contexte


# Motifs de `Rejet` -> motif d'API. Tout motif absent de cette table devient `hors_perimetre`.
_MOTIFS_REJET = {"requete_invalide": "hors_perimetre"}


def interpreter(
    question: str,
    principal: Principal,
    *,
    modele: ModeleSemantique,
    moteur: Moteur,
    graphe: Graphe,
    llm: LlmClient,
    maintenant: datetime,
    corpus: Mapping[str, Document] | None = None,
) -> Interpretation:
    contexte = calculer_contexte(
        modele, moteur, principal, maintenant,
        candidats=graphe.candidats(principal.famille), synonymes=graphe.synonymes(),
    )  # fmt: skip
    if contexte.vide:
        # Aucune donnée ouverte (AUD) : le LLM n'est pas appelé, la question va aux documents.
        # Sans document pertinent, le refus d'origine s'applique (`repli`).
        refus = Refus("rbac", "contexte_vide", "Aucune donnée n'est ouverte à votre profil.")
        brute = {"outil": "document", "question_documentaire": question[:300],
                 "route": "contexte_vide"}  # fmt: skip
        raise QuestionDocumentaire(question, brute, refus)
    try:
        textes = (
            definitions(
                contexte.indicateurs, corpus, principal.famille,
                moteur.matrice.familles[principal.famille].habilitation, principal.produit,
            )
            if corpus
            else None
        )  # fmt: skip
        brute = traduire(llm, question, contexte, modele, textes)
    except LlmError as exc:
        raise ComposantIndisponible("llm") from exc
    document = question_documentaire(brute)
    if document is not None:
        raise QuestionDocumentaire(document, brute)
    try:
        requete = valider(brute, contexte, modele)
    except Rejet as rejet:
        raise Refus(_MOTIFS_REJET.get(rejet.motif, "hors_perimetre"), rejet.motif,
                    rejet.explication) from rejet  # fmt: skip
    return Interpretation(brute, requete, contexte)
