"""Cœur pur du RAG : découpage, vecteurs, contrôle final et service (100 % des branches)."""

import pytest

from sga.iam.models import Role
from sga.pdp import Compartment, DocScope
from sga.tools.rag import (
    EMBEDDING_DIM,
    Passage,
    RagDenied,
    RagLeak,
    RagService,
    chunk_text,
    ensure_visible,
    vector_literal,
)

from ..pdp.helpers import NOW, ident


def passage(doc_id="d", compartment=0, rank=1):
    return Passage(doc_id, "t", 0, "c", compartment, rank, 0.5)


def test_decoupage_regroupe_les_paragraphes_et_coupe_les_longs():
    assert chunk_text("") == [] and chunk_text("\n\n  \n\n") == []
    assert chunk_text("a\n\nb") == ["a\n\nb"]
    assert chunk_text("aaaa\n\nbbbb", max_chars=8) == ["aaaa", "bbbb"]  # 4+2+4 > 8
    assert chunk_text("xxxxxxxxxxxx", max_chars=5) == ["xxxxx", "xxxxx", "xx"]
    # texte accumulé puis paragraphe trop long : le courant est d'abord vidé
    assert chunk_text("ab\n\ncdefghij", max_chars=5) == ["ab", "cdefg", "hij"]


def test_litteral_vectoriel_et_dimension():
    assert vector_literal([0.5] * EMBEDDING_DIM).startswith("[0.5,0.5")
    with pytest.raises(ValueError, match="dimension"):
        vector_literal([0.1, 0.2])


def test_controle_final_detecte_toute_fuite():
    scope = DocScope(Compartment.METIER, 2)
    ensure_visible(scope, [])
    ensure_visible(scope, [passage(rank=1), passage(rank=2)])
    for leak in (passage("haut", rank=3), passage("autre", compartment=1), passage("a", 2, 1)):
        with pytest.raises(RagLeak, match=leak.doc_id):
            ensure_visible(scope, [passage(), leak])


class Embedder:
    model = "modele-test"

    def __init__(self):
        self.calls = []

    def embed(self, texts, kind):
        self.calls.append((tuple(texts), kind))
        return [[0.0] * EMBEDDING_DIM for _ in texts]


class Store:
    def __init__(self, passages):
        self.passages, self.calls = passages, []

    def search(self, scope, vector, limit, embed_model):
        self.calls.append((scope, len(vector), limit, embed_model))
        return self.passages


def test_service_nominal_portee_calculee_par_le_pdp():
    embedder, store = Embedder(), Store([passage(rank=2)])
    service = RagService(embedder, store, limit=3)
    result = service.search(ident(Role.ANALYSTE_MARKETING), "qu'est-ce qu'un segment ?", NOW)
    assert result == store.passages
    assert embedder.calls == [(("qu'est-ce qu'un segment ?",), "query")]
    assert store.calls == [(DocScope(Compartment.METIER, 2), EMBEDDING_DIM, 3, "modele-test")]
    # le modèle d'embedding de la requête est transmis au stockage, qui refuse un autre modèle


def test_service_sans_portee_n_interroge_ni_embedding_ni_base():
    embedder, store = Embedder(), Store([])
    service = RagService(embedder, store)
    with pytest.raises(RagDenied):
        service.search(ident(Role.ANALYSTE_MARKETING, direction="Autre"), "q", NOW)
    assert embedder.calls == [] and store.calls == []


def test_service_refuse_un_stockage_defaillant():
    service = RagService(Embedder(), Store([passage(rank=3)]))
    with pytest.raises(RagLeak):
        service.search(ident(Role.ANALYSTE_MARKETING), "q", NOW)
