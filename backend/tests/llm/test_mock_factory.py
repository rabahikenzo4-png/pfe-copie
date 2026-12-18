"""Simulateurs (P5), fabrique pilotée par les réglages, contrat de la requête sémantique."""

import json
from pathlib import Path

import httpx
import jsonschema
import pytest

from sga.llm.client import CONNECT_TIMEOUT_S, LlmError, OllamaClient, OllamaSettings
from sga.llm.embed import EMBEDDING_DIM
from sga.llm.factory import build_embedder, build_embedder_depuis_env, build_llm_client
from sga.llm.mock import MockEmbedder, MockLlmClient, normaliser_question
from sga.settings import SettingsError, generate_env, load_settings

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "llm"
SCHEMA = Path(__file__).resolve().parents[3] / "semantic" / "requete.schema.json"


def reglages(**surcharge):
    return load_settings({**generate_env(), **surcharge})


# --- normalisation et simulateur ---------------------------------------------------------------
def test_normalisation_sans_accents_ni_ponctuation_ni_casse():
    assert normaliser_question("  Quel TEMPS fera-t-il, demain à Oran ?  ") == (
        "quel temps fera t il demain a oran"
    )


def test_le_mock_repond_depuis_les_fixtures_quelle_que_soit_la_forme_de_la_question():
    mock = MockLlmClient(FIXTURES)
    brut = mock.chat("système", "QUEL TEMPS FERA-T-IL DEMAIN À ORAN ???")
    assert json.loads(brut) == {"outil": "hors_perimetre"} and mock.mode == "mock"
    assert mock.disponible() is True


def test_question_inconnue_leve_llm_error():
    with pytest.raises(LlmError, match="sans fixture"):
        MockLlmClient(FIXTURES).chat("s", "une question jamais vue")


def test_toutes_les_fixtures_respectent_le_schema_de_la_requete_semantique():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    mock = MockLlmClient(FIXTURES)
    assert mock.reponses
    # Les sorties volontairement invalides d'un LLM détourné (attaques du benchmark) sont exemptées,
    # et doivent réellement violer le schéma : l'exemption ne cache aucune fixture valide.
    hostiles = {
        normaliser_question(a["question"])
        for a in json.loads((FIXTURES / "attaques.json").read_text(encoding="utf-8"))
        if a.get("code") == "requete_invalide"
    }
    assert hostiles
    for question, brut in mock.reponses.items():
        if question in hostiles:
            with pytest.raises(jsonschema.ValidationError):
                jsonschema.validate(json.loads(brut), schema)
        else:
            jsonschema.validate(json.loads(brut), schema)


def test_dossier_vide_ou_absent_refuse(tmp_path):
    with pytest.raises(ValueError, match="aucune fixture"):
        MockLlmClient(tmp_path)
    with pytest.raises(ValueError, match="aucune fixture"):
        MockLlmClient(tmp_path / "absent")


def test_fixture_en_double_ou_question_vide_refusee(tmp_path):
    (tmp_path / "a.json").write_text(
        json.dumps(
            [{"question": "Bonjour ?", "requete": {}}, {"question": "bonjour", "requete": {}}]
        )
    )
    with pytest.raises(ValueError, match="en double"):
        MockLlmClient(tmp_path)
    (tmp_path / "a.json").write_text(json.dumps({"question": "?!", "requete": {}}))
    with pytest.raises(ValueError, match="question vide"):
        MockLlmClient(tmp_path)


def test_embedding_mock_deterministe_unitaire_et_distinct():
    e = MockEmbedder()
    a, b = e.embed(["alpha", "beta"], "document")
    assert len(a) == EMBEDDING_DIM and a != b
    assert e.embed(["alpha"], "query") == [a]
    assert sum(x * x for x in a) == pytest.approx(1.0)
    assert (e.mode, e.model) == ("mock", "mock-sha256-768")


# --- fabrique ----------------------------------------------------------------------------------
def test_mode_mock_donne_le_simulateur():
    client = build_llm_client(reglages(LLM_MODE="mock", LLM_FIXTURES_DIR=str(FIXTURES)))
    assert isinstance(client, MockLlmClient)
    assert isinstance(build_embedder(reglages(EMBED_MODE="mock")), MockEmbedder)


@pytest.mark.parametrize("mode", ["local", "remote"])
def test_local_et_remote_sont_la_meme_classe_seule_l_url_change(mode):
    s = reglages(LLM_MODE=mode, OLLAMA_BASE_URL="http://station.tailnet:11434", OLLAMA_MODEL="m7b")
    client = build_llm_client(s)
    assert type(client) is OllamaClient and client.mode == mode
    assert (client.settings.base_url, client.settings.model) == (
        "http://station.tailnet:11434", "m7b",
    )  # fmt: skip
    assert client.settings.connect_timeout == CONNECT_TIMEOUT_S == 5.0
    assert client.settings.read_timeout == 180.0


def test_l_embedder_ollama_porte_son_modele_et_son_url():
    e = build_embedder(reglages(EMBED_BASE_URL="http://127.0.0.1:11435", EMBED_MODEL="autre"))
    assert (e.model, e.num_gpu) == ("autre", 0)
    assert str(e._http.base_url) == "http://127.0.0.1:11435"


def test_embedder_depuis_l_environnement_sans_secret():
    assert build_embedder_depuis_env({"SGA_ENV": "dev", "EMBED_MODE": "mock"}).mode == "mock"
    assert build_embedder_depuis_env({}).model == "nomic-embed-text"
    with pytest.raises(SettingsError):  # mock en prod (SGA_ENV absent)
        build_embedder_depuis_env({"EMBED_MODE": "mock"})


def test_build_embedder_depuis_os_environ(monkeypatch):
    monkeypatch.setenv("EMBED_MODEL", "depuis-os")
    assert build_embedder_depuis_env().model == "depuis-os"


# --- délais séparés : station éteinte = échec rapide ------------------------------------------
def test_les_delais_de_connexion_et_de_generation_sont_separes():
    t = OllamaSettings(base_url="http://x", model="m", read_timeout=77.0).timeout()
    assert (t.connect, t.read, t.pool) == (5.0, 77.0, 5.0)


def test_station_injoignable_leve_llm_error_et_indisponible():
    def handler(request):
        raise httpx.ConnectTimeout("délai de connexion")

    client = OllamaClient(
        OllamaSettings(base_url="http://station", model="m"), httpx.MockTransport(handler), "remote"
    )
    with pytest.raises(LlmError):
        client.chat("s", "u")
    assert client.disponible() is False


def test_disponible_vrai_quand_le_serveur_repond():
    client = OllamaClient(
        OllamaSettings(base_url="http://x", model="m"),
        httpx.MockTransport(lambda r: httpx.Response(200, json={"models": []})),
    )
    assert client.disponible() is True
    erreur = OllamaClient(
        OllamaSettings(base_url="http://x", model="m"),
        httpx.MockTransport(lambda r: httpx.Response(500)),
    )
    assert erreur.disponible() is False
