"""`inference_ok` est obligatoire et toujours passé explicitement (ADR 0010, fail-closed).

Le modèle n'a pas de valeur par défaut : oublier le paramètre casse l'appel au lieu d'ouvrir
silencieusement l'accès. Ce fichier garantit aussi que le pipeline (et tout code de `src/`)
le fournit toujours.
"""

import ast
import json
from pathlib import Path

import pytest

from sga.audit.store import InMemoryAuditStore
from sga.iam.models import Role
from sga.pdp import DecisionRequest
from sga.pep.gateway import GovernanceGateway
from sga.pep.pipeline import CopilotPipeline
from sga.tools.executor import QueryResult

from .pdp.helpers import NOW, ident

SRC = Path(__file__).resolve().parents[1] / "src" / "sga"
V = "v_clients_39_vars"


# --- le modèle exige le paramètre -----------------------------------------------------------
def test_inference_ok_est_obligatoire():
    with pytest.raises(TypeError, match="inference_ok"):
        DecisionRequest(ident(Role.ANALYSTE_MARKETING), ("age",), True, 100, NOW)  # type: ignore[call-arg]


@pytest.mark.parametrize("junk", [None, 1, 0, "True", ""])
def test_inference_ok_doit_etre_un_booleen(junk):
    with pytest.raises(TypeError, match="booléen"):
        DecisionRequest(ident(Role.ANALYSTE_MARKETING), ("age",), True, 100, NOW, junk)


# --- tout appel de `src/` passe inference_ok -------------------------------------------------
def _decision_request_calls(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name == "DecisionRequest":
                yield node


def _passes_inference(call: ast.Call) -> bool:
    return any(k.arg == "inference_ok" for k in call.keywords) or len(call.args) >= 6


def test_chaque_construction_de_decisionrequest_dans_src_passe_inference_ok():
    seen = 0
    for path in SRC.rglob("*.py"):
        for call in _decision_request_calls(ast.parse(path.read_text(encoding="utf-8"))):
            seen += 1
            assert _passes_inference(call), f"{path.name}:{call.lineno} omet inference_ok"
    assert seen >= 4  # pipeline (2) et optimiseur (2) : le détecteur voit bien les appels


def test_le_detecteur_ast_attrape_un_oubli():
    bad = ast.parse("DecisionRequest(i, c, True, 5, now)")
    good_kw = ast.parse("DecisionRequest(i, c, True, 5, now, inference_ok=True)")
    good_pos = ast.parse("DecisionRequest(i, c, True, 5, now, False)")
    assert [_passes_inference(c) for c in _decision_request_calls(bad)] == [False]
    assert [_passes_inference(c) for c in _decision_request_calls(good_kw)] == [True]
    assert [_passes_inference(c) for c in _decision_request_calls(good_pos)] == [True]


# --- comportement du pipeline ------------------------------------------------------------------
class FakeLlm:
    def chat(self, system, user, schema=None):
        if "aggregated" in schema["properties"]:
            return json.dumps({"aggregated": True, "columns": ["libelle_segment"]})
        sql = f"SELECT libelle_segment, COUNT(*) AS n FROM {V} GROUP BY libelle_segment"
        return json.dumps({"sql": sql})


class FakeExecutor:
    def __init__(self):
        self.runs = 0

    def cohort(self, guarded):
        return 20

    def run(self, guarded):
        self.runs += 1
        return QueryResult(("libelle_segment", "n"), [("Premium", 20)], 20)


class SpyGateway(GovernanceGateway):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.requests: list[DecisionRequest] = []

    def evaluate(self, request):
        self.requests.append(request)
        return super().evaluate(request)


def _pipeline():
    gateway = SpyGateway(InMemoryAuditStore())
    executor = FakeExecutor()
    pipeline = CopilotPipeline(FakeLlm(), executor, gateway, hash_salt="s", clock=lambda: NOW)
    return pipeline, gateway, executor


def test_pipeline_passe_toujours_inference_ok_explicitement():
    pipeline, gateway, _ = _pipeline()
    answer = pipeline.ask(ident(Role.ANALYSTE_MARKETING), "Combien de clients par segment ?")
    assert answer.status == "answered"
    assert gateway.requests, "le pipeline doit passer par la passerelle"
    assert all(isinstance(r.inference_ok, bool) for r in gateway.requests)


def test_pipeline_applique_le_verdict_du_detecteur(monkeypatch):
    """Le verdict `False` du détecteur arrive au PDP, qui refuse : rien n'est exécuté."""
    pipeline, gateway, executor = _pipeline()
    monkeypatch.setattr(CopilotPipeline, "_inference_ok", lambda *a, **kw: False)
    answer = pipeline.ask(ident(Role.ANALYSTE_MARKETING), "Combien de clients par segment ?")
    assert [r.inference_ok for r in gateway.requests] == [False]
    assert answer.status == "refused" and answer.code == "pdp_denied"
    assert "déduire" in answer.message
    assert executor.runs == 0


# --- marqueur : le détecteur n'est pas encore branché ----------------------------------------
@pytest.mark.xfail(
    strict=True,
    reason="PROVISOIRE (ADR 0010) : _inference_ok renvoie True sans détecteur branché. "
    "Brancher sga.tools.inference puis supprimer ce marqueur.",
)
def test_detecteur_d_inference_est_branche():
    pipeline, _, _ = _pipeline()
    assert pipeline.inference_detector is not None
