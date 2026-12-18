"""Pipeline : routage glossaire / données, graphiques et sources (sans base : doublures)."""

import json
from datetime import timedelta

import pytest

from sga.audit.store import InMemoryAuditStore
from sga.iam.models import Role
from sga.llm.client import LlmError
from sga.pdp import Compartment, DocScope
from sga.pep.gateway import GovernanceGateway
from sga.pep.pipeline import CopilotPipeline
from sga.tools.executor import QueryResult
from sga.tools.rag import EMBEDDING_DIM, Passage, RagService

from .pdp.helpers import NOW, ident
from .stubs import AlwaysOkDetector

V = "v_clients_39_vars"
SQL = f"SELECT libelle_segment, COUNT(*) AS n FROM {V} GROUP BY libelle_segment"


class ScriptedLlm:
    def __init__(self, tool="data", chart="none", answer="Réponse.", glossary_error=None):
        self.tool, self.chart, self.answer = tool, chart, answer
        self.glossary_error = glossary_error
        self.seen = []

    def chat(self, system, user, schema=None):
        props = schema["properties"]
        if "tool" in props:
            columns = [] if self.tool == "glossary" else ["libelle_segment"]
            return json.dumps(
                {"tool": self.tool, "chart": self.chart, "aggregated": True, "columns": columns}
            )
        if "answer" in props:
            self.seen.append(user)
            if self.glossary_error:
                raise self.glossary_error
            return json.dumps({"answer": self.answer})
        return json.dumps({"sql": SQL})


class FakeExecutor:
    def __init__(self, cohorts=(20, 39)):
        self.cohorts = cohorts

    def cohort(self, guarded):
        return 20  # cohorte du serveur ; `run` simule un contrôle de sortie contourné

    def run(self, guarded):
        rows = [("Premium", 20), ("Jeunes", 39)]
        return QueryResult(("libelle_segment", "n"), rows, min(self.cohorts), self.cohorts)


class FakeEmbedder:
    model = "modele-test"

    def embed(self, texts, kind):
        return [[0.0] * EMBEDDING_DIM for _ in texts]


class FakeStore:
    def __init__(self, passages=(), error=None):
        self.passages, self.error, self.scopes = list(passages), error, []

    def search(self, scope, vector, limit, embed_model):
        self.scopes.append(scope)
        if self.error:
            raise self.error
        return self.passages


def passage(doc_id="m1-profil-segment", rank=1, compartment=0):
    return Passage(doc_id, f"Titre {doc_id}", 0, "Le segment est...", compartment, rank, 0.9)


def build(llm, store=None, executor=None, rag=True):
    audit = InMemoryAuditStore()
    service = RagService(FakeEmbedder(), store or FakeStore([passage()])) if rag else None
    pipeline = CopilotPipeline(
        llm, executor or FakeExecutor(), GovernanceGateway(audit), AlwaysOkDetector(),
        hmac_key="s", clock=lambda: NOW, rag=service,
    )  # fmt: skip
    return pipeline, audit


def events(audit, kind):
    return [json.loads(e.payload) for e in audit.entries() if e.event_type == kind]


AM = Role.ANALYSTE_MARKETING


# --- glossaire ---------------------------------------------------------------------------------
def test_glossaire_reponse_sources_et_audit_des_documents_consultes():
    llm = ScriptedLlm("glossary", answer="Un segment est un groupe marketing.")
    pipeline, audit = build(llm, FakeStore([passage("a"), passage("a"), passage("b")]))
    answer = pipeline.ask(ident(AM), "Qu'est-ce qu'un segment ?")
    assert (answer.status, answer.code) == ("answered", "ok")
    assert answer.message == "Un segment est un groupe marketing."
    assert [s.doc_id for s in answer.sources] == ["a", "b"]  # sans doublons, ordre conservé
    assert answer.to_dict()["sources"][0] == {"doc_id": "a", "title": "Titre a"}
    assert events(audit, "rag_search")[0]["doc_ids"] == ["a", "a", "b"]
    assert "<extract source=\"a\">" in llm.seen[0]  # le LLM ne voit que des extraits visibles


def test_glossaire_aucun_document():
    pipeline, audit = build(ScriptedLlm("glossary"), FakeStore([]))
    answer = pipeline.ask(ident(AM), "Question sans réponse")
    assert (answer.status, answer.code, answer.sources) == ("answered", "aucun_document", ())
    assert events(audit, "rag_search")[0]["doc_ids"] == []


def test_glossaire_portee_calculee_par_le_pdp_pas_par_le_llm():
    store = FakeStore([passage()])
    pipeline, _ = build(ScriptedLlm("glossary"), store)
    pipeline.ask(ident(Role.DATA_ENGINEER), "Architecture ?")
    assert store.scopes == [DocScope(Compartment.TECHNIQUE, 3)]


def test_glossaire_acces_expire_refuse_sans_recherche():
    store = FakeStore([passage()])
    pipeline, audit = build(ScriptedLlm("glossary"), store)
    expired = ident(AM, valid_until=NOW - timedelta(seconds=1))
    answer = pipeline.ask(expired, "Qu'est-ce qu'un segment ?")
    assert (answer.status, answer.code) == ("refused", "documents_non_autorises")
    assert store.scopes == [] and events(audit, "copilot_refusal")[0]["code"] == answer.code


def test_glossaire_fuite_du_stockage_bloquee_et_journalisee():
    llm = ScriptedLlm("glossary")
    pipeline, audit = build(llm, FakeStore([passage("secret", rank=3)]))
    answer = pipeline.ask(ident(AM), "Crédits ?")
    assert (answer.status, answer.code) == ("refused", "rag_fuite_bloquee")
    assert llm.seen == [] and "secret" not in answer.message  # le LLM n'a rien reçu
    assert "secret" in events(audit, "rag_leak_blocked")[0]["detail"]


def test_glossaire_pannes_fail_closed():
    pipeline, _ = build(ScriptedLlm("glossary"), FakeStore(error=RuntimeError("postgres")))
    assert pipeline.ask(ident(AM), "q ?").code == "glossaire_indisponible"
    pipeline, _ = build(ScriptedLlm("glossary"), FakeStore(error=LlmError("ollama")))
    assert pipeline.ask(ident(AM), "q ?").code == "llm_indisponible"
    pipeline, _ = build(ScriptedLlm("glossary", glossary_error=LlmError("x")))
    assert pipeline.ask(ident(AM), "q ?").code == "llm_indisponible"
    pipeline, _ = build(ScriptedLlm("glossary"), rag=False)
    assert pipeline.ask(ident(AM), "q ?").code == "glossaire_indisponible"


# --- graphiques --------------------------------------------------------------------------------
def test_donnees_avec_graphique():
    pipeline, _ = build(ScriptedLlm("data", "bar"))
    answer = pipeline.ask(ident(AM), "Graphique des clients par segment")
    assert answer.status == "answered" and answer.chart["series"][0]["data"] == [20, 39]
    assert answer.to_dict()["chart"]["xAxis"]["data"] == ["Premium", "Jeunes"]


def test_donnees_sans_graphique_demande():
    pipeline, _ = build(ScriptedLlm("data", "none"))
    assert pipeline.ask(ident(AM), "Clients par segment").chart is None


def test_graphique_bloque_si_cohorte_sous_15_tableau_conserve():
    pipeline, audit = build(ScriptedLlm("data", "pie"), executor=FakeExecutor(cohorts=(20, 14)))
    answer = pipeline.ask(ident(AM), "Camembert des clients par segment")
    assert answer.status == "answered" and answer.chart is None and len(answer.rows) == 2
    assert "chart_cohorte_insuffisante" in answer.message
    assert events(audit, "chart_block")[0]["code"] == "chart_cohorte_insuffisante"


@pytest.mark.parametrize("tool", ["data", "glossary"])
def test_reponse_serialisable(tool):
    pipeline, _ = build(ScriptedLlm(tool, "bar"))
    json.dumps(pipeline.ask(ident(AM), "question ?").to_dict())
