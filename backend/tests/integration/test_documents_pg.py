"""`DocumentsPg` (P8.4) : recherche réelle sous le rôle lecteur, et pannes converties en 503."""

import psycopg
import pytest

from sga.connexions import fermer_tout
from sga.llm.client import LlmError
from sga.llm.mock import MockEmbedder
from sga.pep.copilote.documents_pg import DocumentsPg
from sga.pep.copilote.erreurs import ComposantIndisponible
from sga.rag.corpus import charger_corpus
from sga.rag.decoupe import decouper
from sga.rag.fusion import Contexte
from sga.rag.ingestion import ingerer

pytestmark = pytest.mark.integration

CORPUS = {d.id: d for d in charger_corpus()}


@pytest.fixture
def dsn_lecteur(make_db):
    dsn = make_db(False)
    with psycopg.connect(dsn) as conn:
        ingerer(conn, list(CORPUS.values()), MockEmbedder())
    yield f"{dsn} options='-c role=sga_rag_reader'"
    fermer_tout()


def test_recherche_reelle_par_le_pool(dsn_lecteur):
    docs = DocumentsPg(dsn_lecteur, MockEmbedder(), CORPUS, seuil=0.99)
    question = decouper(CORPUS["politique-rbac"])[0]
    res = docs.rechercher(question, Contexte("DIR", 3))
    assert res.pertinent and res.extraits[0].id_document == "politique-rbac"
    assert docs.corpus is CORPUS and docs.seuil == 0.99
    # un autre profil ne voit pas ce qui ne lui est pas ouvert
    sans = docs.rechercher(decouper(CORPUS["fiche-detail-pack"])[0], Contexte("MKT", 1))
    assert all(e.id_document != "fiche-detail-pack" for e in sans.extraits)


def test_embeddings_en_panne_donne_llm_indisponible(dsn_lecteur):
    class Casse(MockEmbedder):
        def embed(self, texts, kind):
            raise LlmError("Ollama arrêté")

    with pytest.raises(ComposantIndisponible) as e:
        DocumentsPg(dsn_lecteur, Casse(), CORPUS).rechercher("politique", Contexte("DIR", 3))
    assert e.value.composant == "llm"


def test_base_injoignable_donne_documents_indisponible():
    docs = DocumentsPg("postgresql://x:y@127.0.0.1:1/z", MockEmbedder(), CORPUS)
    try:
        with pytest.raises(ComposantIndisponible) as e:
            docs.rechercher("politique", Contexte("DIR", 3))
        assert e.value.composant == "documents"
    finally:
        fermer_tout()
