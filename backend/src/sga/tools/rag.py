"""RAG documentaire sécurisé : cœur pur (ADR 0010). Aucun LLM, aucune entrée-sortie ici.

Filtrage MLS à trois niveaux : (1) le PDP calcule la portée (`sga.pdp.document_scope`) ; (2)
row-level security PostgreSQL (`rag_pg`) ; (3) `ensure_visible` revérifie chaque extrait retourné.
Le LLM de synthèse ne voit que des extraits déjà visibles, traités comme des données non fiables.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from sga.iam.models import Identity
from sga.pdp import DEFAULT_POLICY, DocScope, Policy, document_scope

EMBEDDING_DIM = 768  # nomic-embed-text
MAX_CHUNK_CHARS = 500


class RagDenied(Exception):  # noqa: N818 - nom métier
    """Aucune portée documentaire pour cet utilisateur (accès expiré, direction, SoD)."""


class RagLeak(Exception):  # noqa: N818 - nom métier
    """Extrait hors portée retourné par le stockage : alerte de sécurité, rien n'est rendu."""


class RagIndexObsolete(Exception):  # noqa: N818 - nom métier
    """Des extraits ont été vectorisés par un autre modèle que celui des requêtes : comparer leurs
    vecteurs n'aurait aucun sens. Un changement de modèle impose une ré-ingestion complète."""


@dataclass(frozen=True)
class Doc:
    doc_id: str
    title: str
    compartment: int  # 0 Métier, 1 Technique, 2 Audit
    rank: int  # 1 Faible .. 3 Haute
    body: str


@dataclass(frozen=True)
class Passage:
    doc_id: str
    title: str
    ord: int
    content: str
    compartment: int
    rank: int
    score: float


class Embedder(Protocol):
    model: str  # nom du modèle d'embedding, stocké avec chaque vecteur

    def embed(
        self, texts: Sequence[str], kind: Literal["document", "query"]
    ) -> list[list[float]]: ...


class PassageStore(Protocol):
    def search(
        self, scope: DocScope, vector: Sequence[float], limit: int, embed_model: str
    ) -> list[Passage]: ...


def chunk_text(body: str, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    """Découpe par paragraphes regroupés jusqu'à `max_chars` (un paragraphe trop long est coupé)."""
    chunks: list[str] = []
    current = ""
    for paragraph in (p.strip() for p in body.split("\n\n")):
        if not paragraph:
            continue
        while len(paragraph) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(paragraph[:max_chars])
            paragraph = paragraph[max_chars:]
        if current and len(current) + 2 + len(paragraph) > max_chars:
            chunks.append(current)
            current = paragraph
        else:
            current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        chunks.append(current)
    return chunks


def vector_literal(vector: Sequence[float]) -> str:
    """Littéral pgvector `[x,y,...]` (paramètre texte converti par `::vector`)."""
    if len(vector) != EMBEDDING_DIM:
        raise ValueError(f"vecteur de dimension {len(vector)} (attendu {EMBEDDING_DIM})")
    return "[" + ",".join(repr(float(x)) for x in vector) + "]"


def ensure_visible(scope: DocScope, passages: Sequence[Passage]) -> None:
    """Niveau 3 : tout extrait hors portée est une fuite (fail-closed, rien n'est rendu)."""
    leaked = [p.doc_id for p in passages if not scope.sees(p.compartment, p.rank)]
    if leaked:
        raise RagLeak(f"extraits hors portée : {sorted(set(leaked))}")


class RagService:
    def __init__(
        self,
        embedder: Embedder,
        store: PassageStore,
        policy: Policy = DEFAULT_POLICY,
        limit: int = 4,
    ) -> None:
        self.embedder, self.store, self.policy, self.limit = embedder, store, policy, limit

    def search(self, identity: Identity, question: str, now: datetime) -> list[Passage]:
        scope = document_scope(identity, now, self.policy)
        if scope is None:
            raise RagDenied
        (vector,) = self.embedder.embed([question], "query")
        passages = self.store.search(scope, vector, self.limit, self.embedder.model)
        ensure_visible(scope, passages)
        return passages
