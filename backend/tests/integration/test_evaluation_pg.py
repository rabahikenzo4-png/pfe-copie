"""`python -m sga.rag evaluer` de bout en bout (embeddings mock : mécanique seulement)."""

import json
from urllib.parse import quote

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict

from sga.llm.mock import MockEmbedder
from sga.rag.cli import main
from sga.rag.corpus import charger_corpus
from sga.rag.ingestion import ingerer

pytestmark = pytest.mark.integration


def test_evaluer_ecrit_le_rapport_pour_les_trois_modes(make_db, monkeypatch, tmp_path, capsys):
    dsn = make_db(False)
    with psycopg.connect(dsn) as conn:
        ingerer(conn, charger_corpus(), MockEmbedder())
    c = conninfo_to_dict(dsn)
    url = f"postgresql://{c['user']}:{quote(c['password'])}@{c['host']}:{c['port']}/{c['dbname']}"
    monkeypatch.setenv("SGA_RAG_DSN", url + "?options=-c%20role%3Dsga_rag_reader")
    sortie = tmp_path / "rapport.json"
    assert main(["evaluer", "--sortie", str(sortie)], embedder=MockEmbedder()) == 0
    rapport = json.loads(sortie.read_text(encoding="utf-8"))
    assert rapport["mode_embedding"] == "mock"
    for mode in ("hybride", "texte", "vecteur"):
        assert rapport[mode]["reglage"]["questions"] == 10
        assert rapport[mode]["mesure"]["questions"] == 20 and len(rapport[mode]["detail"]) == 30
    assert "ATTENTION : embeddings mock" in capsys.readouterr().out


def test_evaluer_sans_dsn_echoue_proprement(monkeypatch, capsys):
    monkeypatch.delenv("SGA_RAG_DSN", raising=False)
    assert main(["evaluer"], embedder=MockEmbedder()) == 1
    assert "Erreur" in capsys.readouterr().err
