"""Routes AUD de lecture (P9.3) : autorisation, trace avant lecture, filtres, chaîne."""

import json

import pytest
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient

from sga.audit.chain import Entry
from sga.audit.consultation import alertes, journal, refus_par_motif, verdict
from sga.audit.store import InMemoryAuditStore
from sga.auth.erreurs import ErreurApi, gerer_erreur_api, gerer_validation
from sga.auth.routes import current_principal
from sga.auth.wiring import get_audit
from sga.pdp.acces import Principal
from sga.pep import conformite as c

AUD = Principal("u-aud-01", "AUD", "DPO")
ROUTES = [
    "/aud/journal", "/aud/journal/verification", "/aud/refus",
    "/aud/alertes-inference", "/aud/optimiseur/front",
]  # fmt: skip


def magasin() -> InMemoryAuditStore:
    jours = (f"2026-12-{j:02d}T10:00:00.000000Z" for j in range(1, 30))
    m = InMemoryAuditStore(clock=jours.__next__)
    m.append("u-dir-01", "DIR", "copilote_requete", {"question": "Q1"})
    m.append("u-dir-01", "DIR", "copilote_requete", {"question": "Q2"})
    m.append("u-dir-01", "DIR", "copilote_inference",
             {"raison": "difference", "diff": 3, "requete_audit_seq": 2, "avec_audit_seq": 1})
    m.append("u-dir-01", "DIR", "copilote_refus", {"motif": "inference", "statut": "refus"})
    m.append("u-prd-01", "PRD", "copilote_refus", {"motif": "rbac", "statut": "refus"})
    m.append("u-prd-01", "PRD", "copilote_refus", {"motif": "rbac", "statut": "refus"})
    m.append("u-mkt-01", "MKT", "auth_echec", {"login": "x"})
    m.append("u-mkt-01", "MKT", "copilote_inference", {"raison": "unavailable"})
    return m


def client(principal, store, *, front=None, lire=None, audit=None) -> TestClient:
    app = FastAPI()
    app.add_exception_handler(ErreurApi, gerer_erreur_api)
    app.add_exception_handler(RequestValidationError, gerer_validation)
    app.include_router(c.conformite)
    app.dependency_overrides[current_principal] = lambda: principal
    app.dependency_overrides[get_audit] = lambda: audit or store.append
    app.dependency_overrides[c.lecteur_journal] = lambda: lire or (lambda: list(store.entries()))
    if front is not None:
        app.dependency_overrides[c.chemin_front] = lambda: front
    return TestClient(app)


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("famille", ["DIR", "MKT", "PRD", "DAT"])
def test_reserve_a_aud_sans_lecture(route, famille):
    def interdit():
        raise AssertionError("le journal ne doit pas être lu")

    store = magasin()
    r = client(Principal("u", famille, "p"), store, lire=interdit).get(route)
    assert r.status_code == 403 and r.json()["motif"] == ["famille"]


@pytest.mark.parametrize("route", ROUTES)
def test_sans_journal_pas_de_consultation(route):
    def panne(*_):
        raise RuntimeError("base arrêtée")

    r = client(AUD, magasin(), audit=panne).get(route)
    assert r.status_code == 503 and r.json()["erreur"] == "audit_indisponible"


def test_journal_filtre_et_trace():
    store = magasin()
    api = client(AUD, store)
    r = api.get("/aud/journal", params={"sub": "u-prd-01", "du": "2026-12-06"}).json()
    assert (r["total"], [e["seq"] for e in r["entrees"]]) == (1, [6])
    assert "auth_echec" in r["types"]
    trace = list(store.entries())[-1]
    assert trace.event_type == "audit_consultation"
    assert json.loads(trace.payload)["sub"] == "u-prd-01"
    assert api.get("/aud/journal?verdict=alerte").json()["total"] == 1
    assert api.get("/aud/journal?type=auth_echec&au=2026-12-06").json()["total"] == 0
    assert api.get("/aud/journal?verdict=tout").status_code == 422


def test_verification_refus_alertes():
    api = client(AUD, magasin())
    v = api.get("/aud/journal/verification").json()
    assert v["ok"] and v["entrees"] == 9  # 8 entrées et la trace de cette consultation
    motifs = api.get("/aud/refus").json()["motifs"]
    assert [(m["motif"], m["total"]) for m in motifs] == [("rbac", 2), ("inference", 1)]
    (a,) = api.get("/aud/alertes-inference").json()["alertes"]
    assert (a["ecart"], a["question"], a["avec_question"]) == (3, "Q2", "Q1")


def test_chaine_alteree_signalee():
    entrees = list(magasin().entries())
    faux = Entry(**{**entrees[2].__dict__, "payload": "{}"})
    entrees[2] = faux
    v = client(AUD, magasin(), lire=lambda: entrees).get("/aud/journal/verification").json()
    assert (v["ok"], v["seq_rompue"], v["erreur"]) == (False, 3, "hash_mismatch")


def test_front(tmp_path):
    fichier = tmp_path / "front.json"
    api = client(AUD, magasin(), front=fichier)
    assert api.get("/aud/optimiseur/front").status_code == 404
    fichier.write_text('{"version": 1}', encoding="utf-8")
    assert api.get("/aud/optimiseur/front").json() == {"version": 1}


def test_journal_illisible(monkeypatch):
    monkeypatch.delenv("SGA_AUDITOR_DSN", raising=False)
    with pytest.raises(ErreurApi) as e:
        c.lecteur_journal()()
    assert e.value.statut == 503
    assert c.chemin_front() == c.FRONT_PATH


def test_pur_pagination_et_verdicts():
    entrees = list(magasin().entries())
    page = journal(entrees, page=2, taille=3)
    assert [e["seq"] for e in page["entrees"]] == [5, 4, 3]
    assert verdict("auth_verrouillage", {}) == "echec" and verdict("iam_chargement", {}) == "ok"
    assert verdict("copilote_inference", {"raison": "unavailable"}) == "erreur"
    assert refus_par_motif([]) == [] and alertes([]) == []


def test_un_export_refuse_est_un_refus_au_journal():
    assert verdict("mkt_export_refus", {"motif": "sod"}) == "refus"
