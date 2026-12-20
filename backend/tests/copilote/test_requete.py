"""`requete` (tableaux de bord), « Mes accès » et « Mes questions »."""

import json
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta

import pytest

from sga.audit.historique import historique, lire_pg
from sga.auth.erreurs import ErreurApi
from sga.pdp.acces import Principal
from sga.pep.copilote.mes_acces import mes_acces
from sga.securite.garde_ask import get_limite_requetes
from tests.copilote.conftest import DIR, NOW

PAR_SEGMENT = {"outil": "donnees", "indicateurs": [{"nom": "nb_clients"}],
               "dimensions": ["segment"], "graphique": "barres"}  # fmt: skip
AUD = Principal("u-aud-01", "AUD", "DPO")


def charges(monde, evenement):
    return [json.loads(e.payload) for e in monde.audit.entries() if e.event_type == evenement]


def test_requete_sans_llm(monde, fabriquer):
    copilote = fabriquer()
    copilote.llm = type("SansAppel", (), {"mode": "mock"})()
    r = copilote.requete(DIR, PAR_SEGMENT)
    assert r["statut"] == "ok" and r["colonnes"] == ["segment", "nb_clients"]
    (entree,) = charges(monde, "copilote_requete")
    assert entree["origine"] == "requete" and entree["question"] == ""


@pytest.mark.parametrize(
    "brute",
    [{}, {"outil": "document", "question_documentaire": "x"},
     {"outil": "donnees", "indicateurs": [{"nom": "inconnu"}]}],
)  # fmt: skip
def test_requete_invalide_refusee_et_auditee(monde, fabriquer, brute):
    r = fabriquer().requete(DIR, brute)
    assert (r["statut"], r["motif"]) == ("refus", "hors_perimetre")
    assert charges(monde, "copilote_refus")[0]["origine"] == "requete"
    assert monde.lecteur.appels == []


def test_requete_aud_refusee(fabriquer):
    assert fabriquer().requete(AUD, PAR_SEGMENT)["motif"] == "rbac"


def test_requete_contrat_expire_refusee(monde, fabriquer):
    expire = replace(DIR, valid_until=NOW - timedelta(days=1))
    r = fabriquer().requete(expire, PAR_SEGMENT)
    assert r["statut"] == "refus" and monde.lecteur.appels == []


def test_requete_neo4j_arrete(monde, fabriquer):
    monde.graphe.panne = True
    with pytest.raises(ErreurApi) as e:
        fabriquer().requete(DIR, PAR_SEGMENT)
    assert e.value.erreur == "semantique_indisponible"


def test_mes_acces_dir_aud_prd(modele, moteur):
    d = mes_acces(DIR, moteur, modele, NOW)
    modes = {g["groupe"]: g["mode"] for g in d["groupes"]}
    assert modes["IDENTIFIANT"] == "REFUSE" and modes["FLUX"] == "AGREGE"
    assert d["k"] == 15 and d["valid_until"] is None and d["indicateurs"] and d["dimensions"]
    a = mes_acces(AUD, moteur, modele, NOW)
    assert {g["mode"] for g in a["groupes"]} == {"REFUSE"} and a["indicateurs"] == []
    p = Principal("u-prd-01", "PRD", "CDP_EPARGNE", "epargne", NOW + timedelta(days=9))
    r = mes_acces(p, moteur, modele, NOW)
    scores = next(g for g in r["groupes"] if g["groupe"] == "SCORES_APPETENCE")
    assert "produit de votre poste" in scores["explication"] and r["valid_until"]


def test_historique_de_bout_en_bout(monde, fabriquer):
    copilote = fabriquer()
    copilote.ask(DIR, "Combien de clients par segment ?")
    copilote.requete(DIR, PAR_SEGMENT)
    copilote.requete(DIR, {})
    lignes = [(e.seq, e.ts, e.event_type, e.payload) for e in monde.audit.entries()]
    (q,) = historique([li for li in lignes if li[2] != "copilote_resultat"])
    assert (q["question"], q["statut"], q["motif"]) == (
        "Combien de clients par segment ?", "ok", None,
    )  # fmt: skip


def test_historique_refus_apres_admission_et_refus_direct():
    def e(seq, evenement, **charge):
        return (seq, "2026-12-20T10:00:00Z", evenement, json.dumps(charge))

    lignes = [
        e(1, "copilote_requete", question="a"),
        e(2, "copilote_refus", question="a", statut="refus", motif="inference",
          requete_audit_seq=1),
        e(3, "copilote_refus", question="b", statut="refus", motif="rbac"),
        e(4, "copilote_document", question="c"),
        e(5, "copilote_refus", question="", statut="refus", motif="rbac"),
    ]  # fmt: skip
    r = historique(lignes)
    assert [(v["question"], v["statut"], v["motif"]) for v in r] == [
        ("c", "ok", None), ("b", "refus", "rbac"), ("a", "refus", "inference"),
    ]  # fmt: skip
    assert len(historique(lignes, limite=1)) == 1


def test_historique_lecture_filtree_sur_l_utilisateur(monkeypatch):
    vus = []

    class Connexion:
        def execute(self, sql, params):
            vus.append((sql, params))
            return type("R", (), {"fetchall": lambda self: []})()

    @contextmanager
    def connexion(dsn):
        yield Connexion()

    monkeypatch.setattr("sga.connexions.connexion", connexion)
    assert lire_pg("postgresql://x", "u-dir-01") == []
    assert "actor_sub = %s" in vus[0][0] and vus[0][1][0] == "u-dir-01"


def test_limite_propre_aux_tableaux_de_bord():
    assert get_limite_requetes().maximum == 60
