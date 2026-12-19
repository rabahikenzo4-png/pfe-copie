"""Client Ollama (transport simulé), intention, génération SQL, besoins."""

import json

import httpx
import pytest

from sga.llm.client import LlmError, OllamaClient, OllamaSettings


def client_with(handler) -> OllamaClient:
    settings = OllamaSettings(base_url="http://ollama.test", model="m", num_ctx=2048, seed=42)
    return OllamaClient(settings, transport=httpx.MockTransport(handler))


def test_requete_ollama_deterministe_et_sortie_contrainte():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"message": {"content": '{"x": 1}'}})

    out = client_with(handler).chat("sys", "usr", {"type": "object"})
    body = seen["body"]
    assert out == '{"x": 1}' and seen["url"] == "http://ollama.test/api/chat"
    assert body["model"] == "m" and body["stream"] is False and body["format"] == {"type": "object"}
    assert body["options"] == {"temperature": 0, "seed": 42, "num_ctx": 2048}
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def test_requete_sans_schema_n_envoie_pas_format():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"message": {"content": "ok"}})

    client_with(handler).chat("s", "u")
    assert "format" not in seen["body"]


@pytest.mark.parametrize(
    "handler",
    [
        lambda r: httpx.Response(500, text="boom"),
        lambda r: httpx.Response(200, json={"pas": "de message"}),
        lambda r: httpx.Response(200, text="pas du json"),
        lambda r: (_ for _ in ()).throw(httpx.ConnectError("refus")),
    ],
)
def test_erreurs_llm_levent_llm_error(handler):
    with pytest.raises(LlmError):
        client_with(handler).chat("s", "u")


def test_modeles_charges_et_vram():
    ok = client_with(
        lambda r: httpx.Response(200, json={"models": [{"name": "m", "size_vram": 123}]})
    )
    assert ok.loaded_models() == [{"name": "m", "size_vram": 123}]
    assert client_with(lambda r: httpx.Response(200, json={})).loaded_models() == []
    with pytest.raises(LlmError):
        client_with(lambda r: httpx.Response(503)).loaded_models()
