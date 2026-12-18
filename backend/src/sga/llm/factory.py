"""Fabriques du client LLM et des embeddings, pilotées par `sga.settings` (P5).

Changer `LLM_MODE` (ou `OLLAMA_BASE_URL` et `OLLAMA_MODEL`) ne modifie aucun autre fichier.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from types import SimpleNamespace

from sga.llm.client import LlmClient, OllamaClient, OllamaSettings
from sga.llm.embed import OllamaEmbedder
from sga.llm.mock import MockEmbedder, MockLlmClient
from sga.settings import Settings, SettingsError, reglages_llm
from sga.tools.rag import Embedder


def build_llm_client(settings: Settings) -> LlmClient:
    if settings.llm_mode == "mock":
        return MockLlmClient(settings.llm_fixtures_dir)
    return OllamaClient(
        OllamaSettings(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
            num_ctx=settings.ollama_num_ctx,
            read_timeout=settings.ollama_timeout,
        ),
        mode=settings.llm_mode,
    )


def build_embedder(settings: Settings) -> Embedder:
    if settings.embed_mode == "mock":
        return MockEmbedder()
    return OllamaEmbedder(
        OllamaSettings(
            base_url=settings.embed_base_url,
            model=settings.embed_model,
            read_timeout=settings.ollama_timeout,
        ),
        settings.embed_model,
        num_gpu=settings.embed_num_gpu,
    )


def build_embedder_depuis_env(env: Mapping[str, str] | None = None) -> Embedder:
    """Embeddings seuls (outil d'ingestion hors API : aucun secret requis)."""
    env = os.environ if env is None else env
    reglages, problemes = reglages_llm(env, env.get("SGA_ENV", "prod"))
    if problemes:
        raise SettingsError(problemes)
    return build_embedder(SimpleNamespace(**reglages))  # type: ignore[arg-type]
