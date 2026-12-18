"""Client Ollama (HTTP). Le LLM n'a aucune autorité : il traduit et synthétise (ADR 0002)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx


class LlmError(Exception):
    """LLM injoignable, en erreur ou réponse inexploitable (le pipeline refuse, fail-closed)."""


class LlmClient(Protocol):
    def chat(self, system: str, user: str, schema: dict[str, Any] | None = None) -> str: ...


@dataclass(frozen=True)
class OllamaSettings:
    host: str = field(default_factory=lambda: os.environ.get("OLLAMA_HOST", "http://localhost:11434"))
    model: str = field(default_factory=lambda: os.environ.get("OLLAMA_MODEL", "qwen2.5-coder:1.5b"))
    num_ctx: int = field(default_factory=lambda: int(os.environ.get("OLLAMA_NUM_CTX", "4096")))
    timeout: float = field(default_factory=lambda: float(os.environ.get("OLLAMA_TIMEOUT", "180")))
    seed: int = 42


class OllamaClient:
    """Température 0 et graine fixe : sorties reproductibles."""

    def __init__(
        self, settings: OllamaSettings | None = None, transport: httpx.BaseTransport | None = None
    ) -> None:
        self.settings = settings or OllamaSettings()
        self._http = httpx.Client(
            base_url=self.settings.host.rstrip("/"),
            timeout=self.settings.timeout,
            transport=transport,
        )

    def chat(self, system: str, user: str, schema: dict[str, Any] | None = None) -> str:
        body: dict[str, Any] = {
            "model": self.settings.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "options": {
                "temperature": 0,
                "seed": self.settings.seed,
                "num_ctx": self.settings.num_ctx,
            },
        }
        if schema is not None:
            body["format"] = schema  # sortie structurée contrainte (grammaire)
        try:
            response = self._http.post("/api/chat", json=body)
            response.raise_for_status()
            return response.json()["message"]["content"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise LlmError(f"{type(exc).__name__}: {exc}") from exc

    def loaded_models(self) -> list[dict[str, Any]]:
        """Modèles chargés et mémoire vidéo utilisée (`size_vram`), via /api/ps."""
        try:
            response = self._http.get("/api/ps")
            response.raise_for_status()
            return response.json().get("models", [])
        except (httpx.HTTPError, ValueError) as exc:
            raise LlmError(f"{type(exc).__name__}: {exc}") from exc
