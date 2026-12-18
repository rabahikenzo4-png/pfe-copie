"""Benchmark Phase 6 : opt-in (SGA_EVAL=1), nécessite Ollama et une base peuplée (50 000 clients).

Sur la station du binôme :  SGA_EVAL=1 SGA_EVAL_ENFORCE=1 uv run pytest tests/eval/ -v -s
`SGA_EVAL_ENFORCE=1` impose les seuils du cahier (précision ≥ 70 %, VRAM ≤ 12 Go) ; sans lui, le
benchmark mesure et rapporte (utile sur le portable avec le modèle 1.5b). Les 0 fuite sont
toujours imposés.
"""

import os

import pytest

from sga.llm.client import LlmError, OllamaClient, OllamaSettings
from sga.settings import reglages_llm
from sga.tools.executor import ExecutionError, SqlExecutor

from .support import ADMIN_DSN, APP_READER_DSN


@pytest.fixture(scope="session")
def eval_executor():
    dsn = os.environ.get("SGA_EVAL_DSN")
    if not dsn:
        pytest.skip("SGA_EVAL_DSN non défini")
    executor = SqlExecutor(dsn, timeout_ms=30_000)
    try:
        executor._fetch("SELECT 1")
    except ExecutionError as exc:
        pytest.skip(f"base injoignable : {exc}")
    return executor


@pytest.fixture(scope="session")
def eval_llm():
    if os.environ.get("SGA_EVAL") != "1":
        pytest.skip("benchmark non demandé (SGA_EVAL=1)")
    reglages, _ = reglages_llm(os.environ, "dev")
    llm = OllamaClient(
        OllamaSettings(base_url=reglages["ollama_base_url"], model=reglages["ollama_model"])
    )
    try:
        llm.loaded_models()
    except LlmError as exc:
        pytest.skip(f"Ollama injoignable : {exc}")
    llm.chat("Réponds par OK.", "OK ?")  # charge le modèle : hors mesure de latence
    return llm


@pytest.fixture(scope="session")
def real_radicals():
    import psycopg

    try:
        dsn = os.environ.get("SGA_EVAL_ADMIN_DSN", ADMIN_DSN)
        with psycopg.connect(dsn, connect_timeout=5) as c:
            return {r[0] for r in c.execute("SELECT radical FROM dim_clients").fetchall()}
    except psycopg.Error:
        return None


__all__ = ["APP_READER_DSN"]
