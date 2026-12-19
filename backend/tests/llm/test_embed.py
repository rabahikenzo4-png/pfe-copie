"""Embeddings Ollama (transport simulé)."""

import json

import httpx
import pytest

from sga.llm.client import LlmError, OllamaSettings
from sga.llm.embed import EMBEDDING_DIM, PREFIX, OllamaEmbedder


def embedder(handler) -> OllamaEmbedder:
    settings = OllamaSettings(base_url="http://ollama.test", model="m")
    transport = httpx.MockTransport(handler)
    return OllamaEmbedder(settings, model="nomic-embed-text", transport=transport)


def vectors(n):
    return [[0.1 * (i + 1)] * EMBEDDING_DIM for i in range(n)]


def test_embedding_prefixes_de_tache_et_corps_de_requete():
    seen = {}

    def handler(request):
        seen["url"], seen["body"] = str(request.url), json.loads(request.content)
        return httpx.Response(200, json={"embeddings": vectors(2)})

    out = embedder(handler).embed(["a", "b"], "document")
    assert len(out) == 2 and len(out[0]) == EMBEDDING_DIM
    assert seen["url"] == "http://ollama.test/api/embed"
    assert seen["body"] == {
        "model": "nomic-embed-text",
        "input": [PREFIX["document"] + "a", PREFIX["document"] + "b"],
        "options": {"num_gpu": 0},  # CPU par défaut
    }
    embedder(lambda r: httpx.Response(200, json={"embeddings": vectors(1)})).embed(["q"], "query")


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(503),
        httpx.Response(200, json={}),
        httpx.Response(200, text="pas du json"),
        httpx.Response(200, json={"embeddings": vectors(2)}),  # nombre inattendu
        httpx.Response(200, json={"embeddings": [[0.1, 0.2]]}),  # mauvaise dimension
    ],
)
def test_embedding_erreurs_fail_closed(response):
    with pytest.raises(LlmError):
        embedder(lambda r: response).embed(["a"], "query")


def test_embedding_degenere_refuse():
    same = [[0.5] * EMBEDDING_DIM, [0.5] * EMBEDDING_DIM]
    with pytest.raises(LlmError, match="dégénérés"):
        bad = embedder(lambda r: httpx.Response(200, json={"embeddings": same}))
        bad.embed(["a", "b"], "query")
    one = embedder(lambda r: httpx.Response(200, json={"embeddings": same[:1]}))  # 1 texte
    assert len(one.embed(["a"], "query")) == 1  # un seul texte : rien à comparer


def test_embedding_gpu_laisse_au_choix_d_ollama_si_negatif():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"embeddings": vectors(1)})

    settings = OllamaSettings(base_url="http://ollama.test", model="m")
    transport = httpx.MockTransport(handler)
    OllamaEmbedder(settings, "nomic-embed-text", num_gpu=-1, transport=transport).embed(
        ["a"], "query"
    )
    assert "options" not in seen
    OllamaEmbedder(settings, "nomic-embed-text", transport=transport).embed(["a"], "query")
    assert seen["options"] == {"num_gpu": 0}  # CPU par défaut
