"""Parties pures de la recherche documentaire (P8.3) : fusion par rang réciproque, seuil de
similarité et contrôle de visibilité en Python.

Rien ici ne touche la base : la fusion, le seuil et `ensure_visible` se testent sans PostgreSQL.
`ensure_visible` est le 3e niveau de défense : il relit les documents des extraits retournés dans le
corpus et applique `Document.visible_par`, indépendamment de la RLS de PostgreSQL (le 1er niveau) et
du filtrage de la requête (le 2e).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sga.rag.corpus import Document

K_RRF = 60  # constante de la fusion par rang réciproque
LIMITE = 4  # extraits renvoyés au plus
CANDIDATS = 20  # meilleurs extraits retenus par chacune des deux recherches
# Seuil de similarité cosinus (nomic-embed-text), réglé en P8.6 sur 10 questions (milieu des seuils
# optimaux) puis mesuré sur 20 autres : voir `reports/phase8_eval.json` et l'ADR 0018. Les
# similarités de ce modèle sont serrées (0,55 à 0,81) : le seuil écarte les questions hors corpus
# mais perd 4 questions positives sur 16 à la mesure. Les embeddings `mock` ne prouvent rien.
SEUIL_DEFAUT = 0.70


class RechercheError(RuntimeError):
    """Résultat de recherche inutilisable : il ne doit jamais atteindre l'utilisateur."""


class ExtraitNonVisible(RechercheError):
    """Un extrait renvoyé par la base n'est pas visible du contexte (la RLS aurait dû l'exclure)."""


class ModeleIncompatible(RechercheError):
    """Un extrait a été vectorisé par un autre modèle que celui de la question."""


@dataclass(frozen=True)
class Contexte:
    """Contexte d'accès, tiré du jeton et de la matrice : jamais du LLM, jamais de la question."""

    famille: str
    habilitation: int
    produit: str | None = None


@dataclass(frozen=True)
class Extrait:
    id: int
    id_document: str
    ordre: int
    texte: str
    embed_model: str
    similarite: float  # cosinus entre la question et l'extrait, de -1 à 1
    score: float = 0.0  # score RRF (0 tant que la fusion n'a pas eu lieu)


def fusionner(
    plein_texte: Sequence[Extrait],
    vectoriel: Sequence[Extrait],
    *,
    k: int = K_RRF,
    limite: int = LIMITE,
) -> list[Extrait]:
    """Fusion par rang réciproque : score = somme de 1 / (k + rang) sur les listes où l'extrait
    figure (rang à partir de 1). Départage par similarité décroissante puis identifiant."""
    if k < 1 or limite < 1:
        raise ValueError("k et limite doivent être au moins 1")
    scores: dict[int, float] = {}
    extraits: dict[int, Extrait] = {}
    for liste in (plein_texte, vectoriel):
        vus: set[int] = set()
        for rang, extrait in enumerate(liste, start=1):
            if extrait.id in vus:  # un doublon ne compte pas deux fois
                continue
            vus.add(extrait.id)
            scores[extrait.id] = scores.get(extrait.id, 0.0) + 1.0 / (k + rang)
            extraits.setdefault(extrait.id, extrait)
    ordre = sorted(scores, key=lambda i: (-scores[i], -extraits[i].similarite, i))
    return [_avec_score(extraits[i], scores[i]) for i in ordre[:limite]]


def _avec_score(extrait: Extrait, score: float) -> Extrait:
    return Extrait(
        extrait.id, extrait.id_document, extrait.ordre, extrait.texte, extrait.embed_model,
        extrait.similarite, score,
    )  # fmt: skip


def appliquer_seuil(extraits: Sequence[Extrait], seuil: float = SEUIL_DEFAUT) -> list[Extrait]:
    """Ne garde que les extraits dont la similarité atteint le seuil. Liste vide = « aucun
    document pertinent » : l'appelant ne répond pas à partir de rien."""
    return [e for e in extraits if e.similarite >= seuil]


def verifier_modele(extraits: Sequence[Extrait], modele: str) -> None:
    """Refuse tout extrait vectorisé par un autre modèle que celui de la question."""
    for e in extraits:
        if e.embed_model != modele:
            raise ModeleIncompatible(
                f"extrait {e.id} vectorisé par '{e.embed_model}', question par '{modele}'"
            )


def ensure_visible(
    extraits: Sequence[Extrait], corpus: Mapping[str, Document], contexte: Contexte
) -> None:
    """Lève `ExtraitNonVisible` si un extrait appartient à un document inconnu du corpus ou non
    visible du contexte. Ne filtre jamais en silence : un extrait de trop est une fuite de la RLS
    qu'il faut voir (et journaliser, en P8.4)."""
    for e in extraits:
        document = corpus.get(e.id_document)
        if document is None:
            raise ExtraitNonVisible(f"extrait {e.id} : document '{e.id_document}' inconnu")
        if not document.visible_par(contexte.famille, contexte.habilitation, contexte.produit):
            raise ExtraitNonVisible(
                f"extrait {e.id} : document '{e.id_document}' non visible de "
                f"{contexte.famille} (habilitation {contexte.habilitation}, "
                f"produit {contexte.produit})"
            )
