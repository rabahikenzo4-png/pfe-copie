"""Client Ollama (HTTP). Le LLM n'a aucune autorité : il traduit et synthétise (ADR 0002)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

import httpx


class LlmError(Exception):
    """LLM injoignable, en erreur ou réponse inexploitable (le pipeline refuse, fail-closed)."""


class LlmClient(Protocol):
    mode: str  # "mock" | "local" | "remote" : inscrit dans le journal d'audit et les mesures

    def chat(self, system: str, user: str, schema: dict[str, Any] | None = None) -> str: ...

    def disponible(self) -> bool:
        """Le moteur répond-il ? Ne lève jamais ; borné par le délai de connexion."""
        ...


CONNECT_TIMEOUT_S = 5.0  # station éteinte ou injoignable : échec en quelques secondes (défaut P4)


@dataclass(frozen=True)
class OllamaSettings:
    """Réglages du client. Aucune lecture de l'environnement ici : `sga.settings` les fournit."""

    base_url: str
    model: str
    num_ctx: int = 4096
    connect_timeout: float = CONNECT_TIMEOUT_S
    read_timeout: float = 180.0  # génération
    seed: int = 42

    def timeout(self) -> httpx.Timeout:
        return httpx.Timeout(
            self.read_timeout, connect=self.connect_timeout, pool=self.connect_timeout
        )


class OllamaClient:
    """Température 0 et graine fixe : sorties reproductibles. `local` et `remote` sont la même
    classe : seule l'URL change (rapport v2, 15.4)."""

    def __init__(
        self,
        settings: OllamaSettings,
        transport: httpx.BaseTransport | None = None,
        mode: str = "local",
    ) -> None:
        self.settings, self.mode = settings, mode
        self._http = httpx.Client(
            base_url=settings.base_url.rstrip("/"), timeout=settings.timeout(), transport=transport
        )

    def disponible(self) -> bool:
        try:
            self._http.get("/api/tags").raise_for_status()
        except httpx.HTTPError:
            return False
        return True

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
