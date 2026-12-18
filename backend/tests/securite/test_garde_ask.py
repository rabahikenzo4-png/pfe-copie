"""Garde de /ask : limite par sub (429), file bornée (503), et la route elle-même."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from sga.auth.erreurs import ErreurApi
from sga.auth.limite import LimiteDebit
from sga.llm.wiring import get_llm
from sga.main import creer_app
from sga.pep.entry import current_identity, current_principal
from sga.pep.wiring import get_pipeline
from sga.securite.file_attente import FileAttente
from sga.securite.garde_ask import GardeAsk, get_garde_ask


class Horloge:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_dixieme_passe_onzieme_refusee_puis_reprise():
    h = Horloge()
    g = GardeAsk(LimiteDebit(10, 60.0), FileAttente(1, 0, 1.0), h)
    for _ in range(10):
        with g.entrer("u1"):
            pass
    with pytest.raises(ErreurApi) as e, g.entrer("u1"):
        pass
    assert (e.value.statut, e.value.erreur, e.value.entetes) == (
        429, "trop_de_requetes", {"Retry-After": "60"},
    )  # fmt: skip
    with g.entrer("u2"):  # un autre utilisateur n'est pas touché
        pass
    h.t = 60.0
    with g.entrer("u1"):
        pass


def test_file_saturee_donne_503():
    g = GardeAsk(LimiteDebit(10, 60.0), FileAttente(1, 0, 1.0), Horloge())
    with g.entrer("u1"), pytest.raises(ErreurApi) as e, g.entrer("u2"):
        pass
    assert (e.value.statut, e.value.erreur) == (503, "file_saturee")


def test_un_refus_de_limite_ne_prend_pas_de_place_dans_la_file():
    g = GardeAsk(LimiteDebit(1, 60.0), FileAttente(1, 0, 1.0), Horloge())
    with g.entrer("u1"):
        pass
    with pytest.raises(ErreurApi), g.entrer("u1"):
        pass
    with g.entrer("u2"):  # la place n'a pas été gardée par le refus
        pass


class PipelineFactice:
    def ask(self, identity, question):
        if question == "panne":
            return SimpleNamespace(code="llm_indisponible", message="Moteur indisponible.")
        return SimpleNamespace(
            code="ok", to_dict=lambda: {"sub": identity.sub, "question": question}
        )


@pytest.fixture
def client():
    app = creer_app()
    garde = GardeAsk(LimiteDebit(2, 60.0), FileAttente(1, 0, 1.0), Horloge())
    app.dependency_overrides[current_identity] = lambda: SimpleNamespace(sub="u-mkt-01")
    app.dependency_overrides[get_pipeline] = PipelineFactice
    app.dependency_overrides[get_garde_ask] = lambda: garde
    return TestClient(app)


def test_route_ask_limitee_par_sub(client):
    corps = {"question": "combien de clients ?"}
    assert client.post("/ask", json=corps).json() == {
        "sub": "u-mkt-01", "question": "combien de clients ?",
    }  # fmt: skip
    assert client.post("/ask", json=corps).status_code == 200
    r = client.post("/ask", json=corps)
    assert (r.status_code, r.json()["erreur"], r.headers["Retry-After"]) == (
        429, "trop_de_requetes", "60",
    )  # fmt: skip


def test_llm_injoignable_donne_503_et_non_200(client):
    r = client.post("/ask", json={"question": "panne"})
    assert (r.status_code, r.json()["erreur"]) == (503, "llm_indisponible")


def test_garde_par_defaut_est_unique_et_configuree():
    g = get_garde_ask()
    assert g is get_garde_ask() and g.limite.maximum == 10 and g.limite.fenetre == 60.0


def test_etat_llm_donne_le_mode_et_la_disponibilite():
    class Llm:
        mode, up = "remote", False

        def disponible(self):
            return self.up

    llm = Llm()
    app = creer_app()
    app.dependency_overrides[current_principal] = lambda: SimpleNamespace(sub="u1")
    app.dependency_overrides[get_llm] = lambda: llm
    c = TestClient(app)
    assert c.get("/etat-llm").json() == {"mode": "remote", "disponible": False}
    llm.up = True
    assert c.get("/etat-llm").json() == {"mode": "remote", "disponible": True}
