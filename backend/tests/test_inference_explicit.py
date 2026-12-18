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
from sga.tools.inference import (
    DIFFERENCE,
    OK,
    UNAVAILABLE,
    Conflict,
    InferenceDetector,
    InferenceVerdict,
)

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


class ScriptedDetector:
    """Détecteur dont le verdict est imposé ; trace les libérations."""

    def __init__(self, verdict, release_error=None):
        self.verdict, self.release_error, self.released = verdict, release_error, []

    def check(self, identity, guarded, now):
        return self.verdict

    def release(self, identity, audit_seq, verdict, now):
        if self.release_error:
            raise self.release_error
        self.released.append(audit_seq)


def _pipeline(detector):
    audit = InMemoryAuditStore()
    gateway = SpyGateway(audit)
    executor = FakeExecutor()
    pipeline = CopilotPipeline(
        FakeLlm(), executor, gateway, detector, hmac_key="s", clock=lambda: NOW
    )
    return pipeline, gateway, executor, audit


def _ask(pipeline):
    return pipeline.ask(ident(Role.ANALYSTE_MARKETING), "Combien de clients par segment ?")


def _events(audit, kind):
    return [json.loads(e.payload) for e in audit.entries() if e.event_type == kind]


def test_pipeline_passe_toujours_inference_ok_explicitement_et_libere_les_groupes():
    detector = ScriptedDetector(InferenceVerdict(True, OK))
    pipeline, gateway, executor, _ = _pipeline(detector)
    answer = _ask(pipeline)
    assert answer.status == "answered" and executor.runs == 1
    assert [r.inference_ok for r in gateway.requests] == [True]
    assert detector.released == [answer.audit_seq]


def test_difference_detectee_bloque_et_ne_libere_rien():
    conflict = Conflict(diff=9, with_audit_seq=3, new_size=20, old_size=29)
    detector = ScriptedDetector(InferenceVerdict(False, DIFFERENCE, (), conflict))
    pipeline, gateway, executor, audit = _pipeline(detector)
    answer = _ask(pipeline)
    assert [r.inference_ok for r in gateway.requests] == [False]
    assert answer.status == "refused" and answer.code == "inference_bloquee"
    assert "déduire" in answer.message and executor.runs == 0 and detector.released == []
    event = _events(audit, "inference_block")[0]
    assert (event["reason"], event["diff"], event["with_audit_seq"]) == (DIFFERENCE, 9, 3)


def test_detecteur_indisponible_refuse_fail_closed():
    detector = ScriptedDetector(InferenceVerdict(False, UNAVAILABLE))
    pipeline, gateway, executor, audit = _pipeline(detector)
    answer = _ask(pipeline)
    assert answer.code == "inference_indisponible" and "indisponible" in answer.message
    assert executor.runs == 0 and detector.released == []
    event = _events(audit, "inference_block")[0]
    assert event["reason"] == UNAVAILABLE and event["diff"] is None


def test_echec_d_enregistrement_de_l_historique_ne_rend_aucune_donnee():
    detector = ScriptedDetector(InferenceVerdict(True, OK), release_error=RuntimeError("neo4j"))
    pipeline, _, executor, audit = _pipeline(detector)
    answer = _ask(pipeline)
    assert answer.status == "refused" and answer.code == "inference_indisponible"
    assert answer.rows == () and executor.runs == 1
    assert _events(audit, "sql_executed") == []


def test_le_pipeline_exige_un_detecteur():
    with pytest.raises(TypeError, match="inference"):
        CopilotPipeline(FakeLlm(), FakeExecutor(), GovernanceGateway(InMemoryAuditStore()))


# --- la production branche le vrai détecteur (marqueur remplaçant le xfail provisoire) --------
def test_le_cablage_de_production_construit_le_vrai_detecteur():
    from sga.graph.inference_store import GraphReleaseHistory
    from sga.pep.wiring import build_inference_detector
    from sga.tools.inference_pg import PgGroupSource

    detector = build_inference_detector(driver=object(), dsn="postgresql://u:pw@h/db")
    assert isinstance(detector, InferenceDetector)
    assert isinstance(detector.source, PgGroupSource)
    assert isinstance(detector.history, GraphReleaseHistory)
    assert detector.k == 15
