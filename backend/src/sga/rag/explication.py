"""Documents du corpus utilisés hors recherche (P8.5), choisis par TABLE et non par similarité.

- définitions du dictionnaire (`dico-*`) injectées dans le prompt du LLM n° 1 pour les indicateurs
  que l'utilisateur voit ;
- explication d'un refus : chaque motif du PDP renvoie à un document `politique-<motif>` fixe.
Chaque document n'est utilisé que s'il est visible du profil (`Document.visible_par`) : une table
ne remplace jamais le contrôle de visibilité. Module pur, sans base ni LLM.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from sga.rag.corpus import Document

# Indicateur du modèle sémantique -> document du dictionnaire. `nb_clients` n'a pas de définition.
INDICATEUR_DOCUMENT = {
    "taux_detention": "dico-taux-detention",
    "nb_detenteurs": "dico-taux-detention",
    "score_attrition_moyen": "dico-score-attrition",
    "score_appetence_moyen": "dico-score-appetence",
    "part_actifs": "dico-part-actifs",
    "part_sans_mouvement": "dico-client-sans-mouvement",
    "part_engagement": "dico-engagement",
    "debit_moyen": "dico-flux-mensuels",
    "credit_moyen": "dico-flux-mensuels",
    "freq_debit_moyenne": "dico-flux-mensuels",
    "freq_credit_moyenne": "dico-flux-mensuels",
}
SANS_DEFINITION = frozenset({"nb_clients"})

# Motif de refus de l'API -> document de politique. `sod` et `hors_perimetre` n'ont pas de document.
MOTIF_DOCUMENT = {
    motif: f"politique-{motif.replace('_', '-')}"
    for motif in ("rbac", "abac", "mls", "ucon", "k_anonymat", "finalite", "inference")
}

MAX_DEFINITION = 450
PIED = "*Document synthétique"


def corps_utile(document: Document) -> str:
    """Le texte du document sans son titre ni sa mention de pied, sur une seule ligne."""
    lignes = [
        ligne.strip()
        for ligne in document.corps.splitlines()
        if ligne.strip() and not ligne.lstrip().startswith(("#", PIED))
    ]
    return " ".join(lignes)


def _couper(texte: str, limite: int) -> str:
    if len(texte) <= limite:
        return texte
    coupe = texte[:limite]
    fin = coupe.rfind(". ")
    return coupe[: fin + 1] if fin > limite // 2 else coupe.rstrip() + "…"


def definitions(
    indicateurs: Iterable[str],
    corpus: Mapping[str, Document],
    famille: str,
    habilitation: int,
    produit: str | None,
    *,
    limite: int = MAX_DEFINITION,
) -> dict[str, str]:
    """Définition de chaque indicateur visible dont le document est visible du profil."""
    sortie: dict[str, str] = {}
    for nom in indicateurs:
        document = corpus.get(INDICATEUR_DOCUMENT.get(nom, ""))
        if document is not None and document.visible_par(famille, habilitation, produit):
            sortie[nom] = _couper(corps_utile(document), limite)
    return sortie


def reference_politique(
    motif: str,
    corpus: Mapping[str, Document],
    famille: str,
    habilitation: int,
    produit: str | None,
) -> dict[str, Any] | None:
    """Document qui explique le motif de refus, ou `None` (motif sans document, document absent
    du corpus ou non visible)."""
    document = corpus.get(MOTIF_DOCUMENT.get(motif, ""))
    if document is None or not document.visible_par(famille, habilitation, produit):
        return None
    return {"document": document.id, "titre": document.titre, "texte": corps_utile(document)}
