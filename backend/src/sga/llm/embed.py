"""Embeddings Ollama (`nomic-embed-text`, 768 dimensions). Local, aucune donnée ne sort.

CPU par défaut (`OLLAMA_EMBED_NUM_GPU=0`, lu par `sga.settings`) : sur le portable (GPU de 2 Go),
le modèle de langage et le modèle d'embedding ne tiennent pas ensemble en VRAM, et l'embedding GPU
renvoyait des vecteurs dégénérés ou bloquait. Le modèle est petit : le CPU suffit.
Sur la station RTX 5070, `OLLAMA_EMBED_NUM_GPU=-1` laisse Ollama choisir.
Des vecteurs tous identiques sont refusés.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal, Protocol

import httpx

from sga.llm.client import LlmError, OllamaSettings

EMBEDDING_DIM = 768
# nomic-embed-text attend un préfixe de tâche différent pour les documents et les requêtes.
PREFIX = {"document": "search_document: ", "query": "search_query: "}


class Embedder(Protocol):
    model: str  # nom du modèle d'embedding, stocké avec chaque vecteur

    def embed(
        self, texts: Sequence[str], kind: Literal["document", "query"]
    ) -> list[list[float]]: ...


class OllamaEmbedder:
    """`model` est le nom du modèle d'embedding : il est stocké avec chaque vecteur (P5)."""

    mode = "ollama"

    def __init__(
        self,
        settings: OllamaSettings,
        model: str,
        transport: httpx.BaseTransport | None = None,
        num_gpu: int = 0,
    ) -> None:
        self.settings, self.model, self.num_gpu = settings, model, num_gpu
        self._http = httpx.Client(
            base_url=settings.base_url.rstrip("/"), timeout=settings.timeout(), transport=transport
        )

    def embed(
        self, texts: Sequence[str], kind: Literal["document", "query"]
    ) -> list[list[float]]:
        body: dict = {"model": self.model, "input": [PREFIX[kind] + t for t in texts]}
        if self.num_gpu >= 0:  # négatif : réglage par défaut d'Ollama
            body["options"] = {"num_gpu": self.num_gpu}
        try:
            response = self._http.post("/api/embed", json=body)
            response.raise_for_status()
            vectors = response.json()["embeddings"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise LlmError(f"{type(exc).__name__}: {exc}") from exc
        if len(vectors) != len(texts) or any(len(v) != EMBEDDING_DIM for v in vectors):
            raise LlmError("embeddings de forme inattendue")
        if len(texts) > 1 and all(v == vectors[0] for v in vectors):
            raise LlmError("embeddings dégénérés (textes différents, vecteurs identiques)")
        return vectors
