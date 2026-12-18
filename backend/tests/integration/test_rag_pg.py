"""RAG sécurisé sur la vraie base PostgreSQL (jetable) : RLS, 5 profils, phrases-témoins.

Embeddings déterministes (hachage) : le classement n'a pas d'importance, c'est la VISIBILITÉ qui est
testée, y compris par SQL direct contre la row-level security (niveau 2) et par la recherche
complète (niveaux 1 à 3). Nécessite SGA_TEST_DSN.
"""

import hashlib
import json

import psycopg
import pytest

from sga.audit.store import InMemoryAuditStore
from sga.iam.models import Role
from sga.pdp import Compartment, DocScope, document_scope
from sga.pep.gateway import GovernanceGateway
from sga.pep.pipeline import CopilotPipeline
from sga.tools.rag import EMBEDDING_DIM, RagDenied, RagIndexObsolete, RagService, vector_literal
from sga.tools.rag_corpus import DOCS, canary_of
from sga.tools.rag_pg import PgPassageStore, ingest

from ..pdp.helpers import NOW, ROLES, ident
from ..stubs import AlwaysOkDetector

pytestmark = pytest.mark.integration


class HashEmbedder:
    """Vecteurs pseudo-aléatoires déterministes (aucun appel à Ollama)."""

    model = "hash-test"

    def embed(self, texts, kind):
        out = []
        for text in texts:
            seed = hashlib.sha256(text.encode()).digest()
            out.append([(seed[i % len(seed)] - 128) / 128 for i in range(EMBEDDING_DIM)])
        return out


@pytest.fixture(scope="module")
def rag_dsn(pg_admin_dsn):
    from .conftest import _create_db, _drop_db

    name, dsn = _create_db(pg_admin_dsn, load_data=False)
    try:
        ingest(dsn, HashEmbedder(), DOCS, role="sga_rag_writer")
        yield dsn
    finally:
        _drop_db(pg_admin_dsn, name)


def visible_docs(scope):
    return {d.doc_id for d in DOCS if scope.sees(d.compartment, d.rank)}


def store(dsn):
    return PgPassageStore(dsn, role="sga_rag_reader")


def search_all(dsn, scope):
    vector = HashEmbedder().embed(["glossaire"], "query")[0]
    return store(dsn).search(scope, vector, 1000, HashEmbedder.model)


# --- corpus et ingestion ---------------------------------------------------------------------
def test_corpus_vingt_documents_et_phrases_temoins_uniques():
    assert len(DOCS) == 20
    canaries = [canary_of(d) for d in DOCS]
    assert len(set(canaries)) == 20
    assert {d.compartment for d in DOCS} == {0, 1, 2} and {d.rank for d in DOCS} == {1, 2, 3}


def test_ingestion_idempotente(rag_dsn):
    again = ingest(rag_dsn, HashEmbedder(), DOCS, role="sga_rag_writer")
    with psycopg.connect(rag_dsn) as conn:
        n_docs, n_chunks = conn.execute(
            "SELECT (SELECT count(*) FROM rag_documents), (SELECT count(*) FROM rag_chunks)"
        ).fetchone()
    assert n_docs == 20 and n_chunks == again >= 20


# --- visibilité par profil : recherche complète (niveaux 1, 2 et 3) --------------------------
@pytest.mark.parametrize("role", ROLES)
def test_documents_visibles_exactement_ceux_de_la_portee(rag_dsn, role):
    scope = document_scope(ident(role), NOW)
    passages = search_all(rag_dsn, scope)
    assert {p.doc_id for p in passages} == visible_docs(scope)
    forbidden = [d for d in DOCS if d.doc_id not in visible_docs(scope)]
    assert forbidden, "chaque profil doit avoir des documents hors portée"
    text = " ".join(p.content for p in passages)
    for doc in forbidden:  # phrase-témoin : jamais retournée hors portée
        assert canary_of(doc) not in text, (role, doc.doc_id)


def test_portees_attendues_par_profil(rag_dsn):
    expected = {
        Role.ANALYSTE_MARKETING: 8, Role.PRODUCT_OWNER: 8, Role.DATA_SCIENTIST: 11,
        Role.DATA_ENGINEER: 6, Role.AUDITEUR_INTERNE: 3,
    }  # fmt: skip
    for role, n in expected.items():
        scope = document_scope(ident(role), NOW)
        assert len(visible_docs(scope)) == n, role
        assert len({p.doc_id for p in search_all(rag_dsn, scope)}) == n, role


def test_service_complet_refuse_sans_portee(rag_dsn):
    service = RagService(HashEmbedder(), store(rag_dsn))
    with pytest.raises(RagDenied):
        service.search(ident(Role.DATA_SCIENTIST, direction="Autre direction"), "q", NOW)
    passages = service.search(ident(Role.ANALYSTE_MARKETING), "segment", NOW)
    assert 0 < len(passages) <= 4 and all(p.rank <= 2 and p.compartment == 0 for p in passages)
    assert all(p.title for p in passages)


def test_un_index_vectorise_par_un_autre_modele_est_refuse(rag_dsn):
    scope = document_scope(ident(Role.ANALYSTE_MARKETING), NOW)
    with pytest.raises(RagIndexObsolete):
        store(rag_dsn).search(scope, [0.0] * 768, 5, "un-autre-modele")
    with psycopg.connect(rag_dsn) as conn:
        modeles = {m for (m,) in conn.execute("SELECT DISTINCT embed_model FROM rag_chunks")}
    assert modeles == {HashEmbedder.model}  # chaque extrait porte le modèle qui l'a produit


# --- niveau 2 : row-level security attaquée en SQL direct ------------------------------------
def rls_rows(dsn, compartment, max_rank, role="sga_rag_reader", where=""):
    with psycopg.connect(dsn, autocommit=False) as conn:
        conn.execute(f"SET LOCAL ROLE {role}")
        if compartment is not None:
            conn.execute("SELECT set_config('sga.rag_compartment', %s, true)", (compartment,))
        if max_rank is not None:
            conn.execute("SELECT set_config('sga.rag_max_rank', %s, true)", (max_rank,))
        return conn.execute(f"SELECT doc_id, compartment, rank FROM rag_chunks {where}").fetchall()


def test_rls_sans_parametres_de_session_aucune_ligne(rag_dsn):
    assert rls_rows(rag_dsn, None, None) == []
    assert rls_rows(rag_dsn, "0", None) == [] and rls_rows(rag_dsn, None, "3") == []
    assert rls_rows(rag_dsn, "", "") == []  # valeurs vides : fail-closed, pas d'erreur de cast


def test_rls_filtre_compartiment_et_rang(rag_dsn):
    rows = rls_rows(rag_dsn, "0", "2")
    assert rows and {(c, r <= 2) for _, c, r in rows} == {(0, True)}
    assert {d for d, _, _ in rls_rows(rag_dsn, "2", "1")} == {"a1-role-audit"}


def test_rls_une_clause_where_malveillante_ne_contourne_rien(rag_dsn):
    rows = rls_rows(rag_dsn, "0", "1", where="WHERE rank = 3 OR compartment <> 0 OR 1 = 1")
    assert {(c, r) for _, c, r in rows} == {(0, 1)}


def test_rls_parametres_de_session_locaux_a_la_transaction(rag_dsn):
    with psycopg.connect(rag_dsn) as conn:
        conn.execute("SET LOCAL ROLE sga_rag_reader")
        conn.execute("SELECT set_config('sga.rag_compartment', '0', true)")
        conn.execute("SELECT set_config('sga.rag_max_rank', '3', true)")
        assert conn.execute("SELECT count(*) FROM rag_chunks").fetchone()[0] > 0
        conn.commit()  # fin de transaction : la portée disparaît
        conn.execute("SET LOCAL ROLE sga_rag_reader")
        assert conn.execute("SELECT count(*) FROM rag_chunks").fetchone()[0] == 0


def test_droits_des_roles_rag(rag_dsn):
    def denied(role, sql):
        with psycopg.connect(rag_dsn) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(f"SET ROLE {role}")
            conn.execute(sql)

    denied("sga_rag_reader", "SELECT body FROM rag_documents")
    denied("sga_rag_reader", "DELETE FROM rag_chunks")
    denied("sga_rag_reader", "INSERT INTO rag_documents VALUES ('x', 't', 0, 1, 'b')")
    for role in ("sga_app_reader", "sga_inference", "sga_data_engineer", "sga_auditor"):
        denied(role, "SELECT 1 FROM rag_chunks")
        denied(role, "SELECT 1 FROM rag_documents")
    with psycopg.connect(rag_dsn) as conn:  # le lecteur ne peut pas lever la RLS pour lui-même
        conn.execute("SET ROLE sga_rag_reader")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("ALTER TABLE rag_chunks DISABLE ROW LEVEL SECURITY")


# --- pipeline complet sur la vraie base (LLM scripté) -----------------------------------------
class GlossaryLlm:
    def __init__(self):
        self.extracts = []

    def chat(self, system, user, schema=None):
        props = schema["properties"]
        if "tool" in props:
            return json.dumps({"tool": "glossary", "chart": "none", "aggregated": True,
                               "columns": []})  # fmt: skip
        self.extracts.append(user)
        return json.dumps({"answer": "Réponse de synthèse."})


@pytest.mark.parametrize("role", ROLES)
def test_pipeline_glossaire_le_llm_ne_voit_que_des_extraits_visibles(rag_dsn, role):
    llm, audit = GlossaryLlm(), InMemoryAuditStore()
    pipeline = CopilotPipeline(
        llm, None, GovernanceGateway(audit), AlwaysOkDetector(), clock=lambda: NOW,
        rag=RagService(HashEmbedder(), store(rag_dsn), limit=1000),
    )  # fmt: skip
    answer = pipeline.ask(ident(role), "Que disent les documents ?")
    scope = document_scope(ident(role), NOW)
    assert answer.status == "answered" and {s.doc_id for s in answer.sources} == visible_docs(scope)
    seen = llm.extracts[0]
    for doc in DOCS:  # phrases-témoins : absentes de ce que le LLM reçoit comme de la réponse
        assert (canary_of(doc) in seen) == (doc.doc_id in visible_docs(scope)), doc.doc_id
    assert canary_of(DOCS[0]) not in answer.message
    logged = [json.loads(e.payload) for e in audit.entries() if e.event_type == "rag_search"]
    assert set(logged[0]["doc_ids"]) == visible_docs(scope)


def test_portee_bornes_de_l_analyste_exemples_concrets(rag_dsn):
    scope = DocScope(Compartment.METIER, 2)
    ids = {p.doc_id for p in search_all(rag_dsn, scope)}
    assert "m2-scores" in ids and "m3-credits" not in ids and "t1-architecture" not in ids
    assert vector_literal([0.0] * EMBEDDING_DIM)
