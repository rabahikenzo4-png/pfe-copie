"""Phase 8 sur la stack réelle (midPoint -> Keycloak + Neo4j) : scénarios Nazim et Sarah.

Nécessite SGA_TEST_MIDPOINT_URL, SGA_TEST_KEYCLOAK_URL et SGA_TEST_NEO4J_URI (sinon ignoré). Les
comptes de test portent un nom aléatoire et sont supprimés (midPoint, Keycloak, Neo4j) en fin de
test. Aucun accès à la base de données clients ; journal d'audit en mémoire. Les délais de
propagation sont écrits dans `reports/phase8_propagation.json` (variable SGA_PROPAGATION_RUNS).
"""

import json
import os
import random
import statistics
import string
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from sga.audit.store import InMemoryAuditStore
from sga.graph.client import GraphSettings, get_driver
from sga.graph.identity_store import GraphIdentityStore
from sga.iam.hr_rules import KNOWN_DIRECTIONS
from sga.iam.hr_service import HrService
from sga.iam.jwt import JwtVerifier, OidcSettings
from sga.iam.keycloak_admin import KeycloakAdmin
from sga.iam.midpoint import MidpointClient
from sga.iam.models import DIRECTION_AUDIT, Role
from sga.iam.provisioning import Provisioner
from sga.main import app
from sga.pdp import DecisionRequest, decide
from sga.pep.entry import get_revocations
from sga.pep.gateway import GovernanceGateway

pytestmark = pytest.mark.integration

PASSWORD = "Test-Pw-12345"
RUNS = int(os.environ.get("SGA_PROPAGATION_RUNS", "3"))
REPORT = Path(__file__).resolve().parents[3] / "reports" / "phase8_propagation.json"
MEASURES: dict[str, list[float]] = {}


def need(name):
    value = os.environ.get(name)
    if not value:
        pytest.skip(f"{name} non défini")
    return value


@pytest.fixture(scope="module")
def stack():
    midpoint = MidpointClient(
        need("SGA_TEST_MIDPOINT_URL"), "administrator",
        os.environ.get("SGA_MIDPOINT_PASSWORD", "Change-me-1"),
    )  # fmt: skip
    keycloak_url = need("SGA_TEST_KEYCLOAK_URL")
    secret = os.environ.get("SGA_PROVISIONING_SECRET", "change-me-prov")
    keycloak = KeycloakAdmin(keycloak_url, secret)
    driver = get_driver(GraphSettings(uri=need("SGA_TEST_NEO4J_URI")))
    try:
        midpoint.ensure_catalog([r.value for r in Role], sorted(KNOWN_DIRECTIONS))
        keycloak.find_user("analyste.marketing")  # compte de service opérationnel (bootstrap)
        driver.verify_connectivity()
    except Exception as exc:
        driver.close()
        pytest.skip(f"stack IGA indisponible : {exc}")
    yield midpoint, keycloak, driver, keycloak_url
    driver.close()


class Scripted:
    def __init__(self):
        self.raw = "{}"

    def chat(self, system, user, schema=None):
        return self.raw


class Env:
    def __init__(self, stack):
        self.midpoint, self.keycloak, self.driver, self.url = stack
        self.graph = GraphIdentityStore(self.driver)
        self.clock = {"now": None}  # None : horloge réelle ; sinon instant simulé (fin de CDD)
        self.provisioner = Provisioner(self.midpoint, self.keycloak, self.graph, self.now)
        self.llm, self.audit = Scripted(), InMemoryAuditStore()
        gateway = GovernanceGateway(self.audit)
        self.hr = HrService(
            self.llm, self.provisioner,
            lambda kind, payload: gateway.record_actor_event("sga-hr", "HR_Service", kind, payload),
            self.now,
        )  # fmt: skip
        self.created: list[str] = []

    def now(self):
        return self.clock["now"] or datetime.now(UTC)

    @staticmethod
    def text_for(raw):
        """Texte d'instruction qui confirme le rôle et la direction (contrôle déterministe)."""
        from sga.iam.hr_rules import DIRECTION_ALIASES, ROLE_ALIASES

        words = [raw["action"]]
        if raw.get("role"):
            words.append(ROLE_ALIASES[Role(raw["role"])][0])
        if raw.get("direction"):
            words.append(DIRECTION_ALIASES[raw["direction"]][0])
        return " ".join(words)

    def instruct(self, **raw):
        self.llm.raw = json.dumps(raw)
        outcome = self.hr.handle(self.text_for(raw))
        if raw.get("action") == "hire":
            self.created.append(f"{raw['first_name']}.{raw['last_name']}".lower())
        return outcome

    def token(self, username, expect_ok=True):
        response = httpx.post(
            f"{self.url}/realms/sga/protocol/openid-connect/token",
            data={"grant_type": "password", "client_id": "sga-test", "username": username,
                  "password": PASSWORD},
        )  # fmt: skip
        if expect_ok:
            response.raise_for_status()
            return response.json()["access_token"]
        return response

    def wait_for(self, predicate, timeout=20.0, step=0.1):
        start = time.perf_counter()
        while time.perf_counter() - start < timeout:
            value = predicate()
            if value:
                return time.perf_counter() - start, value
            time.sleep(step)
        raise AssertionError("délai dépassé")

    def cleanup(self):
        for username in self.created:
            user = self.midpoint.find_user(username)
            if user:
                self.midpoint.delete_user(user.oid)
            kc_user = self.keycloak.find_user(username)
            if kc_user:
                with self.driver.session() as session:
                    session.run("MATCH (u:User {sub: $sub}) DETACH DELETE u", sub=kc_user["id"])
                self.keycloak.delete_user(kc_user["id"])


@pytest.fixture
def env(stack):
    e = Env(stack)
    app.dependency_overrides[get_revocations] = lambda: e.graph
    yield e
    app.dependency_overrides.pop(get_revocations, None)
    e.cleanup()


def surname():
    return "Test" + "".join(random.choices(string.ascii_lowercase, k=8))


def hire(env, first, last, role="Analyste_Marketing", contract="CDI", months=None):
    raw = {"action": "hire", "first_name": first, "last_name": last, "role": role,
           "contract": contract}  # fmt: skip
    if months:
        raw["duration_months"] = months
    start = time.perf_counter()
    outcome = env.instruct(**raw)
    assert outcome.status == "applied", outcome
    user = env.keycloak.find_user(outcome.username)
    env.keycloak.set_password(user["id"], PASSWORD)
    return outcome, user["id"], time.perf_counter() - start


def me(token):
    return TestClient(app).get("/me", headers={"Authorization": f"Bearer {token}"})


def identity_of(env, token):
    return JwtVerifier(OidcSettings()).verify(token)


def pdp(identity, now):
    return decide(DecisionRequest(identity, ("age",), True, 100, now, True))


# --- Scénario 1 : embauche CDD de Nazim, blocage UCON après expiration ---------------------------
@pytest.mark.parametrize("run", range(RUNS))
def test_nazim_cdd_6_mois_ucon_et_fin_de_contrat(env, run):
    last = surname()
    start = time.perf_counter()
    outcome, sub, handled = hire(env, "Nazim", last, "Analyste_Marketing", "CDD", 6)
    username = outcome.username
    # midPoint est la source de vérité : l'utilisateur, son rôle et sa fin de validité y existent.
    mp = env.midpoint.find_user(username)
    assert (mp.role, mp.direction) == ("Analyste_Marketing", "Pôle Commercial Retail & Marketing")
    assert mp.valid_to is not None and mp.admin_status == "enabled"
    # ... et le jeton réel porte les attributs propagés dans Keycloak.
    delay, token = env.wait_for(lambda: env.token(username))
    ident = identity_of(env, token)
    MEASURES.setdefault("embauche_jusqu_au_premier_jeton_s", []).append(
        round(time.perf_counter() - start, 3)
    )
    assert ident.role is Role.ANALYSTE_MARKETING and ident.valid_until == mp.valid_to
    assert me(token).status_code == 200
    graph_state = env.graph.state(sub)
    assert graph_state["roles"] == ["Analyste_Marketing"] and graph_state["active"] is True
    # UCON (PDP) : valide jusqu'à valid_until inclus, refusé juste après.
    assert pdp(ident, ident.valid_until).verdict.name != "DENIED"
    after = pdp(ident, ident.valid_until + timedelta(seconds=1))
    assert after.verdict.name == "DENIED" and "ucon" in after.violations
    # Fin de contrat : la réconciliation désactive le compte et révoque les sessions.
    env.clock["now"] = mp.valid_to + timedelta(seconds=1)
    t = time.perf_counter()
    (result,) = [r for r in env.provisioner.reconcile_expired() if r.username == username]
    MEASURES.setdefault("fin_cdd_reconciliation_s", []).append(round(time.perf_counter() - t, 3))
    assert not result.enabled and result.revoked
    assert env.token(username, expect_ok=False).status_code in (400, 401)
    assert me(token).status_code == 401  # jeton déjà émis : révoqué immédiatement
    assert env.keycloak.sessions(sub) == 0
    assert env.graph.state(sub)["active"] is False
    assert handled >= 0 and delay >= 0


# --- Scénario 2 : mutation de Sarah (Retail -> Audit), révocation en cascade ----------------------
@pytest.mark.parametrize("run", range(RUNS))
def test_sarah_mutation_retail_vers_audit_revocation_en_cascade(env, run):
    last = surname()
    outcome, sub, _ = hire(env, "Sarah", last, "Analyste_Marketing")
    username = outcome.username
    old_token = env.token(username)
    assert me(old_token).status_code == 200 and env.keycloak.sessions(sub) >= 1

    t0 = time.perf_counter()
    mutation = env.instruct(action="mutate", first_name="Sarah", last_name=last,
                            direction=DIRECTION_AUDIT)  # fmt: skip
    assert mutation.status == "applied" and mutation.revoked
    assert (mutation.role, mutation.direction) == ("Auditeur_Interne", DIRECTION_AUDIT)
    handled = time.perf_counter() - t0
    # Cascade : (1) midPoint n'a plus l'ancien rôle ni l'ancienne direction ;
    mp = env.midpoint.find_user(username)
    assert (mp.role, mp.direction) == ("Auditeur_Interne", DIRECTION_AUDIT)
    # (2) sessions Keycloak révoquées ; (3) Neo4j : anciennes relations retirées ;
    assert env.keycloak.sessions(sub) == 0
    state = env.graph.state(sub)
    assert state["roles"] == ["Auditeur_Interne"] and state["directions"] == [DIRECTION_AUDIT]
    # (4) le jeton émis AVANT la mutation est refusé immédiatement par le PEP.
    t1 = time.perf_counter()
    resp = me(old_token)
    MEASURES.setdefault("mutation_ancien_jeton_refuse_s", []).append(
        round(handled + time.perf_counter() - t1, 3)
    )
    assert (resp.status_code, resp.json()["detail"]) == (401, "token_revoked")
    # Un nouveau jeton (émis après l'instant de révocation) porte le nouveau profil.
    waited, new_token = env.wait_for(lambda: _fresh_token(env, username))
    MEASURES.setdefault("mutation_nouveau_jeton_s", []).append(round(handled + waited, 3))
    ident = identity_of(env, new_token)
    assert ident.role is Role.AUDITEUR_INTERNE and ident.direction == DIRECTION_AUDIT
    # Le nouveau rôle n'ouvre aucun accès aux données clients (SoD) : le PDP refuse.
    verdict = pdp(ident, datetime.now(UTC))
    assert verdict.verdict.name == "DENIED" and "sod" in verdict.columns[0].violations


def _fresh_token(env, username):
    token = env.token(username)
    return token if me(token).status_code == 200 else None


@pytest.mark.parametrize("run", range(RUNS))
def test_depart_revoque_immediatement(env, run):
    last = surname()
    outcome, sub, _ = hire(env, "Amine", last, "Data_Scientist")
    token = env.token(outcome.username)
    assert me(token).status_code == 200
    t = time.perf_counter()
    result = env.instruct(action="terminate", first_name="Amine", last_name=last)
    assert result.status == "applied" and result.revoked
    assert me(token).status_code == 401
    MEASURES.setdefault("depart_jeton_refuse_s", []).append(round(time.perf_counter() - t, 3))
    assert env.token(outcome.username, expect_ok=False).status_code in (400, 401)
    assert env.midpoint.find_user(outcome.username).admin_status == "disabled"


def test_hire_en_double_et_mutation_d_un_inconnu_refusees(env):
    last = surname()
    hire(env, "Karim", last, "Data_Engineer")
    again = env.instruct(action="hire", first_name="Karim", last_name=last,
                         role="Data_Engineer", contract="CDI")  # fmt: skip
    assert (again.status, again.code) == ("rejected", "utilisateur_existant")
    unknown = env.instruct(action="mutate", first_name="Inconnu", last_name=surname(),
                           role="Data_Engineer")  # fmt: skip
    assert unknown.code == "utilisateur_inconnu"
    events = [e.event_type for e in env.audit.entries()]
    assert "hr_applied" in events and events.count("hr_rejected") == 2


def test_rapport_des_delais_de_propagation():
    """Répète les scénarios (SGA_PROPAGATION_RUNS) puis écrit le rapport (voir ADR 0011)."""
    if not MEASURES:  # midPoint absent (CI) : les scénarios ont été ignorés, rien à rapporter
        pytest.skip("aucune mesure : stack IGA indisponible")
    report = {
        "runs_par_scenario": RUNS,
        "mesures_secondes": {
            name: {"n": len(values), "min": min(values), "p50": statistics.median(values),
                   "max": max(values)}
            for name, values in MEASURES.items() if values
        },
        "note": "délais de bout en bout sur le portable (midPoint, Keycloak, Neo4j en local)",
    }  # fmt: skip
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
