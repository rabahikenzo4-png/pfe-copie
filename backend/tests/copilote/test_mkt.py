"""Campagnes et exports de ciblage (P9.5) : droits, SoD S2, seuils, trace avant effet, fichier."""

import json

import pytest
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient

from sga.auth.erreurs import ErreurApi, gerer_erreur_api, gerer_validation
from sga.auth.limite import LimiteDebit
from sga.auth.routes import current_principal
from sga.auth.wiring import get_audit
from sga.pdp.acces import Principal
from sga.pep import mkt as m
from sga.pep.copilote.execution import ErreurExecution
from sga.pep.copilote.wiring import get_copilote
from sga.pep.mkt_depot import DepotMemoire
from sga.securite.garde_ask import get_limite_requetes
from sga.semantique.export import compiler_export
from sga.semantique.validation import Filtre

AUTEUR = Principal("u-mkt-01", "MKT", "RESP_CRM")
AUTRE = Principal("u-mkt-02", "MKT", "CHARGE_CAMPAGNES")
AUD = Principal("u-aud-01", "AUD", "DPO")
CRITERES = [{"champ": "score_appetence_epargne", "op": ">=", "valeur": 0.7}]
REQUETE = {"outil": "donnees", "filtres": CRITERES}
FICHIER = ("radical", "tranche_age", "wilaya", "score_appetence_epargne")


class LecteurExport:
    def __init__(self, n=20, colonnes=FICHIER, erreur=None):
        self.n, self.colonnes, self.erreur, self.appels = n, colonnes, erreur, []

    def lire(self, requetes):
        self.appels.append(requetes)
        if self.erreur:
            raise self.erreur
        return [(self.colonnes, [(f"{i:08d}", "30-39", "Oran", 0.8) for i in range(self.n)])]


class Banc:
    def __init__(self, monde, fabriquer, effectif=120):
        monde.lecteur.colonnes = ("nb_clients", "n")
        monde.lecteur.lignes = [(effectif, effectif)]
        self.audit, self.depot, self.lecteur = monde.audit, DepotMemoire(), LecteurExport()
        self.qui, self.limite = AUTEUR, LimiteDebit(100, 60.0)
        copilote = fabriquer()
        app = FastAPI()
        app.add_exception_handler(ErreurApi, gerer_erreur_api)
        app.add_exception_handler(RequestValidationError, gerer_validation)
        app.include_router(m.mkt)
        app.dependency_overrides |= {
            current_principal: lambda: self.qui,
            get_audit: lambda: self.audit.append,
            get_copilote: lambda: copilote,
            get_limite_requetes: lambda: self.limite,
            m.get_depot: lambda: self.depot,
            m.get_lecteur_export: lambda: self.lecteur,
        }
        self.http = TestClient(app)

    def campagne(self):
        return self.http.post("/mkt/campagnes", json={"nom": "Épargne 2027"}).json()["id_campagne"]

    def demander(self, requete=REQUETE, id_campagne=None):
        corps = {"id_campagne": id_campagne or self.campagne(), "requete_semantique": requete}
        return self.http.post("/mkt/exports", json=corps)

    def evenements(self):
        return [e.event_type for e in self.audit.entries()]


@pytest.fixture
def banc(monde, fabriquer):
    return Banc(monde, fabriquer)


def test_parcours_complet_avec_double_validation(banc):
    r = banc.demander().json()
    assert r["statut"] == "ok" and r["nb_lignes"] == 120
    url = f"/mkt/exports/{r['id_export']}"

    assert banc.http.get(f"{url}/fichier").json()["erreur"] == "non_valide"
    auto = banc.http.post(f"{url}/valider")
    assert auto.status_code == 403 and auto.json()["erreur"] == "sod_violation"

    banc.qui = AUTRE
    assert banc.http.post(f"{url}/valider").json() == {"id_export": 1, "valide_par": "u-mkt-02"}
    assert banc.http.post(f"{url}/valider").status_code == 409
    assert banc.http.get(f"{url}/fichier").status_code == 403  # réservé à l'auteur

    banc.qui = AUTEUR
    f = banc.http.get(f"{url}/fichier")
    lignes = f.content.decode("utf-8-sig").splitlines()
    assert f.status_code == 200 and f.headers["cache-control"] == "no-store"
    assert lignes[0] == ";".join(FICHIER) and len(lignes) == 21
    for evenement in ("mkt_campagne", "mkt_export_demande", "mkt_export_validation",
                      "mkt_export_telechargement", "mkt_export_refus"):  # fmt: skip
        assert evenement in banc.evenements()
    sql, params = banc.lecteur.appels[-1][0]
    assert "core.client_identite" in sql and 0.7 in params.values() and "0.7" not in sql

    (campagne,) = banc.http.get("/mkt/campagnes").json()["campagnes"]
    assert campagne["exports"][0]["criteres"] == CRITERES
    banc.qui = AUD
    (export,) = banc.http.get("/aud/exports").json()["exports"]
    assert export["campagne"] == "Épargne 2027" and export["valide_par"] == "u-mkt-02"


@pytest.mark.parametrize("famille", ["DIR", "PRD", "DAT", "AUD"])
def test_reserve_a_mkt(banc, famille):
    banc.qui = Principal("u-x", famille, "p")
    for methode, url, corps in (
        ("get", "/mkt/campagnes", None),
        ("post", "/mkt/campagnes", {"nom": "abc"}),
        ("post", "/mkt/exports", {"id_campagne": 1, "requete_semantique": REQUETE}),
        ("post", "/mkt/exports/1/valider", None),
        ("get", "/mkt/exports/1/fichier", None),
    ):
        r = banc.http.request(methode, url, json=corps)
        assert r.status_code == 403, url
    assert banc.evenements() == []


@pytest.mark.parametrize(
    ("requete", "code"),
    [
        ({"outil": "donnees", "filtres": []}, "critere_requis"),
        ({"outil": "donnees"}, "critere_requis"),
        ({"outil": "donnees", "filtres": CRITERES, "limite": 10}, "requete_invalide"),
        ({"outil": "document"}, "requete_invalide"),
        ({"outil": "donnees", "filtres": [{"champ": "age", "op": "=", "valeur": 37}]},
         "critere_interdit"),
        ({"outil": "donnees",
          "filtres": [{"champ": "detient_epargne", "op": "=", "valeur": False}]},
         "critere_interdit"),
        ({"outil": "donnees", "filtres": [{"champ": "segment", "op": "=", "valeur": "Premium"}]},
         "critere_interdit"),
        ({"outil": "donnees", "filtres": [{"champ": "inconnu", "op": "=", "valeur": 1}]},
         "filtre_inconnu"),
    ],
)  # fmt: skip
def test_criteres_refuses_sans_demande(banc, requete, code):
    r = banc.demander(requete)
    assert r.status_code == 422 and r.json()["erreur"] == code
    assert banc.depot.exports() == [] and banc.lecteur.appels == []


@pytest.mark.parametrize(("effectif", "motif"), [(14, "k_anonymat"), (5001, "plafond")])
def test_segment_trop_petit_ou_trop_grand(monde, fabriquer, effectif, motif):
    banc = Banc(monde, fabriquer, effectif)
    r = banc.demander().json()
    assert r["statut"] == "refus" and r["motif"] == motif and banc.depot.exports() == []


def test_apercu_refuse_par_la_chaine_normale(banc, monde):
    monde.lecteur.erreur = ErreurExecution("panne")
    r = banc.demander().json()
    assert r["statut"] != "ok" and banc.depot.exports() == []


def test_apercu_sans_ligne(banc, monde):
    monde.lecteur.lignes = []
    assert banc.demander().json()["motif"] == "k_anonymat"


def test_campagne_et_export_inconnus(banc):
    assert banc.demander(id_campagne=99).json()["erreur"] == "campagne_inconnue"
    assert banc.http.post("/mkt/exports/99/valider").status_code == 404
    assert banc.http.post("/mkt/campagnes", json={"nom": "  "}).status_code == 422


def test_limite_de_debit(banc):
    banc.limite = LimiteDebit(0, 60.0)
    assert banc.demander().status_code == 429


@pytest.mark.parametrize(
    "lecteur",
    [LecteurExport(n=14), LecteurExport(n=5001), LecteurExport(colonnes=("radical",)),
     LecteurExport(erreur=ErreurExecution("panne"))],
)  # fmt: skip
def test_fichier_incoherent_non_livre(banc, lecteur):
    banc.demander()
    banc.qui = AUTRE
    banc.http.post("/mkt/exports/1/valider")
    banc.qui, banc.lecteur = AUTEUR, lecteur
    r = banc.http.get("/mkt/exports/1/fichier")
    assert r.status_code in (409, 503)
    assert "mkt_export_telechargement" not in banc.evenements()


def test_droits_reverifies_au_telechargement(banc, monkeypatch):
    banc.demander()
    banc.qui = AUTRE
    banc.http.post("/mkt/exports/1/valider")
    banc.qui = AUTEUR
    moteur = banc.http.app.dependency_overrides[get_copilote]().moteur
    refus = type("Refus", (), {"accordee": False})()
    monkeypatch.setattr(moteur, "decider", lambda demande: refus if demande.export else
                        type(moteur).decider(moteur, demande))  # fmt: skip
    assert banc.http.get("/mkt/exports/1/fichier").status_code == 403
    assert banc.lecteur.appels == []


def test_sans_audit_aucun_effet(banc):
    def panne(*_):
        raise RuntimeError("base arrêtée")

    banc.http.app.dependency_overrides[get_audit] = lambda: panne
    assert banc.http.post("/mkt/campagnes", json={"nom": "abc"}).status_code == 503
    assert banc.depot.campagnes() == []


def test_depot_en_panne_ou_absent(banc, monkeypatch):
    class Casse(DepotMemoire):
        def campagnes(self):
            raise OSError("base arrêtée")

    banc.depot = Casse()
    r = banc.http.get("/mkt/campagnes")
    assert r.status_code == 503 and "base" not in json.dumps(r.json()).replace("indisponibles", "")
    monkeypatch.delenv("SGA_MKT_DSN", raising=False)
    for fabrique in (m.get_depot, m.get_lecteur_export):
        with pytest.raises(ErreurApi):
            fabrique()
    monkeypatch.setenv("SGA_MKT_DSN", "postgresql://sga_mkt:Zq8_fT0wLm3-VxNc7b1Y@127.0.0.1/sga")
    assert m.get_depot() and m.get_lecteur_export()


def test_aucun_export_sans_critere(modele):
    for filtres in ([], [Filtre("age", "=", 30)]):
        with pytest.raises(ValueError, match="critères"):
            compiler_export(filtres, modele, 10)


def test_second_export_et_critere_generalise(banc, modele):
    banc.demander()
    banc.demander()
    banc.qui = AUTRE
    assert banc.http.post("/mkt/exports/2/valider").json()["id_export"] == 2
    export = compiler_export([Filtre("wilaya", "=", "Oran")], modele, 10)
    assert export.colonnes == ("radical", "tranche_age", "wilaya")
