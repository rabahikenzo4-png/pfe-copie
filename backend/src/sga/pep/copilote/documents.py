"""Étape `documents` (P8.4) : ce que le pipeline demande à la recherche documentaire.

Le contexte d'accès (famille, habilitation, produit) vient du jeton et de la matrice, jamais de la
question ni du LLM. La réponse cite les extraits tels quels : aucun LLM ne les réécrit.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from sga.pdp.acces import Moteur, Principal
from sga.rag.corpus import Document
from sga.rag.fusion import Contexte, Extrait
from sga.rag.recherche import Resultat

SYNTHESE_VIDE = "Aucun document pertinent n'a été trouvé pour votre profil."


class Documents(Protocol):
    """Recherche documentaire (`DocumentsPg` en production) ; lève `ComposantIndisponible` si la
    base ou les embeddings sont arrêtés, `RechercheError` si un résultat est inutilisable."""

    corpus: Mapping[str, Document]
    seuil: float

    def rechercher(self, question: str, contexte: Contexte) -> Resultat: ...


def contexte_de(principal: Principal, moteur: Moteur) -> Contexte:
    return Contexte(
        principal.famille, moteur.matrice.familles[principal.famille].habilitation,
        principal.produit,
    )  # fmt: skip


def references(extraits: tuple[Extrait, ...]) -> list[dict[str, Any]]:
    """Ce que l'audit garde d'un résultat : des identifiants, jamais le texte."""
    return [{"id": e.id, "document": e.id_document, "ordre": e.ordre} for e in extraits]


def reponse_documents(
    resultat: Resultat, corpus: Mapping[str, Document], *, mode_llm: str, audit_seq: int
) -> dict[str, Any]:
    extraits = [
        {
            "document": e.id_document, "titre": corpus[e.id_document].titre,
            "categorie": corpus[e.id_document].categorie, "texte": e.texte,
            "similarite": round(e.similarite, 4),
        }
        for e in resultat.extraits
    ]  # fmt: skip
    titres = list(dict.fromkeys(e["titre"] for e in extraits))
    return {
        "statut": "ok",
        "outil": "document",
        "extraits": extraits,
        "synthese": (
            f"{len(extraits)} extrait(s) trouvé(s) dans : {' ; '.join(titres)}."
            if extraits
            else SYNTHESE_VIDE
        ),
        "mode_llm": mode_llm,
        "audit_seq": audit_seq,
    }
