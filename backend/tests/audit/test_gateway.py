import json
from datetime import timedelta

import pytest

from sga.audit.chain import verify_chain
from sga.audit.store import InMemoryAuditStore
from sga.iam.models import Role
from sga.pdp import Verdict, decide_fast
from sga.pep.gateway import GovernanceGateway, build_payload

from ..pdp.helpers import NOW, req

AM, DS = Role.ANALYSTE_MARKETING, Role.DATA_SCIENTIST


class FakeHistory:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def record(self, seq, payload):
        self.calls.append((seq, payload))
        if self.fail:
            raise ConnectionError("neo4j indisponible")


class BrokenAudit:
    def append(self, *args):
        raise OSError("postgres indisponible")

    def entries(self):
        return iter(())


def requests():
    return [
        req(AM, ["libelle_segment"]),                            # accordé
        req(DS, ["radical", "age"], aggregated=False),           # accordé avec masquage
        req(AM, ["debit_janv"], aggregated=False),               # refusé (agrégat requis)
        req(AM, ["libelle_segment"], valid_until=NOW - timedelta(days=1)),  # refusé (UCON)
        req(AM, ["libelle_segment"], cohort=None),               # refusé (k)
    ]  # fmt: skip


def test_une_decision_egale_une_entree_chainee():
    audit = InMemoryAuditStore()
    gw = GovernanceGateway(audit, decider=decide_fast)
    results = [gw.evaluate(r) for r in requests()]
    entries = list(audit.entries())
    assert len(entries) == len(results) == 5  # refus inclus
    assert [g.audit_seq for g in results] == [1, 2, 3, 4, 5]
    assert [g.audit_hash for g in results] == [e.hash for e in entries]
    assert verify_chain(entries).ok
    verdicts = [json.loads(e.payload)["decision"]["verdict"] for e in entries]
    assert verdicts == ["GRANTED", "GRANTED_WITH_MASKING", "DENIED", "DENIED", "DENIED"]
    assert [g.decision.verdict.name for g in results] == verdicts


def test_entree_d_audit_decrit_acteur_et_requete():
    audit = InMemoryAuditStore()
    GovernanceGateway(audit, decider=decide_fast).evaluate(requests()[1])
    entry = next(audit.entries())
    assert (entry.actor_sub, entry.actor_role, entry.event_type) == (
        "u-1", "Data_Scientist", "pdp_decision",
    )  # fmt: skip
    payload = json.loads(entry.payload)
    assert payload["request"]["columns"] == ["radical", "age"]
    assert payload["request"]["aggregated"] is False
    assert payload["request"]["cohort_size"] == 100
    assert payload["request"]["identity"]["mls"] == "Restreint-Analytique"
    assert payload["request"]["identity"]["valid_until"] is None
    assert payload["request"]["at"] == NOW.isoformat()


def test_valid_until_et_cohorte_absente_dans_la_charge_utile():
    r = req(AM, ["libelle_segment"], cohort=None, valid_until=NOW + timedelta(days=1))
    payload = build_payload(r, decide_fast(r))
    assert payload["request"]["cohort_size"] is None
    assert payload["request"]["identity"]["valid_until"] == (NOW + timedelta(days=1)).isoformat()


def test_decision_z3_par_defaut():
    audit = InMemoryAuditStore()
    out = GovernanceGateway(audit).evaluate(requests()[0])
    assert out.decision.verdict is Verdict.GRANTED and out.audit_seq == 1


def test_historique_recoit_la_meme_charge_utile_que_l_audit():
    audit, history = InMemoryAuditStore(), FakeHistory()
    gw = GovernanceGateway(audit, history, decider=decide_fast)
    gw.evaluate(requests()[0])
    seq, payload = history.calls[0]
    entry = next(audit.entries())
    assert seq == entry.seq and payload == json.loads(entry.payload)


def test_echec_historique_n_empeche_ni_decision_ni_audit(caplog):
    audit, history = InMemoryAuditStore(), FakeHistory(fail=True)
    gw = GovernanceGateway(audit, history, decider=decide_fast)
    out = gw.evaluate(requests()[0])
    assert out.audit_seq == 1 and len(list(audit.entries())) == 1
    assert "historique Neo4j non enregistré" in caplog.text


def test_echec_audit_fail_closed():
    history = FakeHistory()
    gw = GovernanceGateway(BrokenAudit(), history, decider=decide_fast)
    with pytest.raises(OSError, match="postgres"):
        gw.evaluate(requests()[0])  # aucune décision retournée
    assert history.calls == []
