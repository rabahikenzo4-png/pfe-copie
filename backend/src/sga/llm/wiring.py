"""Client LLM unique de l'API (un seul objet, partagé par le pipeline et `/etat-llm`)."""

from __future__ import annotations

from functools import lru_cache

from sga.llm.client import LlmClient
from sga.llm.factory import build_llm_client
from sga.settings import get_settings


@lru_cache
def get_llm() -> LlmClient:
    return build_llm_client(get_settings())
