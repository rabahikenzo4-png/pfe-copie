"""Métriques, réglage et mesure du seuil (P8.6) ; cohérence du jeu de 30 questions."""

import json

import pytest

from sga.pdp.acces.matrice import charger_matrice
from sga.rag.corpus import charger_corpus
from sga.rag.evaluation import (
    EvaluationError,
    Question,
    Resultat,
    bonne_reponse,
    charger_questions,
    exactitude,
    metriques,
    mrr,
    rang,
    rappel_a_4,
    rapport,
    regler_seuil,
)

CORPUS = {d.id: d for d in charger_corpus()}


def q(id_, attendus=("a",), jeu="reglage"):
    return Question(id_, jeu, "DIR", None, "?", tuple(attendus))


def res(id_, classes, attendus=("a",), jeu="reglage"):
    return Resultat(q(id_, attendus, jeu), tuple(classes))


# --- le jeu de questions -----------------------------------------------------------------------
def test_trente_questions_dix_pour_regler_vingt_pour_mesurer():
    questions = charger_questions()
    assert len(questions) == 30
    assert sum(x.jeu == "reglage" for x in questions) == 10
    assert sum(x.jeu == "mesure" for x in questions) == 20
    assert 0 < sum(x.negative for x in questions if x.jeu == "reglage") < 10
    assert 0 < sum(x.negative for x in questions if x.jeu == "mesure") < 20
    assert len({x.question for x in questions}) == 30


def test_documents_attendus_existent_et_sont_visibles_du_profil_qui_demande():
    habilitations = {c: f.habilitation for c, f in charger_matrice().familles.items()}
    for x in charger_questions():
        for id_ in x.attendus:
            assert id_ in CORPUS, (x.id, id_)
            assert CORPUS[id_].visible_par(x.famille, habilitations[x.famille], x.produit), x.id


def test_les_questions_ne_recopient_pas_un_titre_de_document():
    titres = {d.titre.lower() for d in CORPUS.values()}
    assert not [x.id for x in charger_questions() if x.question.lower().rstrip(" ?.") in titres]


def test_jeu_invalide_refuse(tmp_path):
    base = {"id": "A", "jeu": "reglage", "famille": "DIR", "produit": None, "question": "?",
            "attendus": []}  # fmt: skip
    chemin = tmp_path / "q.json"
    chemin.write_text(json.dumps([base, base, {**base, "id": "B", "jeu": "autre"}]))
    with pytest.raises(EvaluationError, match="en double : A.*jeu inconnu 'autre'"):
        charger_questions(chemin)


# --- métriques ---------------------------------------------------------------------------------
def test_rang_du_premier_document_attendu():
    assert rang(res("1", [("x", 0.9), ("a", 0.8)])) == 2
    assert rang(res("2", [("x", 0.9)])) is None
    assert rang(res("3", [("b", 0.9), ("a", 0.5)], attendus=("a", "b"))) == 1


def test_rappel_et_mrr_ignorent_les_negatives():
    rs = [
        res("1", [("a", 0.9)]),                                   # rang 1
        res("2", [("x", 0.9), ("y", 0.8), ("a", 0.7)]),            # rang 3
        res("3", [("x", 0.9)] * 4 + [("a", 0.5)]),                 # rang 5 : hors des 4 premiers
        res("4", [("x", 0.9)]),                                   # absent
        res("5", [("x", 0.9)], attendus=()),                      # négative
    ]  # fmt: skip
    assert rappel_a_4(rs) == pytest.approx(2 / 4)
    assert mrr(rs) == pytest.approx((1 + 1 / 3 + 1 / 5 + 0) / 4)


def test_metriques_sans_positive_refusees():
    negatives = [res("1", [], attendus=())]
    with pytest.raises(EvaluationError):
        rappel_a_4(negatives)
    with pytest.raises(EvaluationError):
        mrr(negatives)


# --- seuil -------------------------------------------------------------------------------------
def test_bonne_reponse_selon_le_seuil():
    positive = res("1", [("x", 0.7), ("a", 0.6)])
    assert bonne_reponse(positive, 0.6) and not bonne_reponse(positive, 0.61)
    negative = res("2", [("x", 0.55)], attendus=())
    assert bonne_reponse(negative, 0.6) and not bonne_reponse(negative, 0.55)
    hors_quatre = res("3", [("x", 0.9)] * 4 + [("a", 0.9)])
    assert not bonne_reponse(hors_quatre, 0.0)  # le document attendu est au 5e rang


def test_regler_le_seuil_au_milieu_des_optimaux():
    rs = [
        res("1", [("a", 0.80)]), res("2", [("a", 0.70)]),
        res("3", [("x", 0.50)], attendus=()), res("4", [("x", 0.40)], attendus=()),
    ]  # fmt: skip
    # les 4 réponses sont correctes pour tout seuil de 0,51 à 0,70 : on prend le milieu
    seuil = regler_seuil(rs)
    assert exactitude(rs, seuil) == 1.0 and 0.51 <= seuil <= 0.70
    assert seuil == pytest.approx(0.61, abs=0.02)
    assert regler_seuil(rs, grille=[0.1, 0.65]) == 0.65
    with pytest.raises(EvaluationError):
        regler_seuil([])


def test_rapport_regle_sur_un_jeu_et_mesure_sur_l_autre():
    rs = [
        res("R1", [("a", 0.8)]), res("R2", [("x", 0.3)], attendus=()),
        res("M1", [("a", 0.9)], jeu="mesure"), res("M2", [("x", 0.9)], jeu="mesure"),
        res("M3", [("x", 0.2)], attendus=(), jeu="mesure"),
    ]  # fmt: skip
    r = rapport(rs)
    assert 0.31 <= r["seuil_regle"] <= 0.8
    assert r["reglage"]["questions"] == 2 and r["reglage"]["exactitude"] == 1.0
    m = r["mesure"]
    assert (m["questions"], m["positives"], m["negatives"]) == (3, 2, 1)
    assert m["rappel_a_4"] == 0.5 and m["mrr"] == 0.5
    assert (m["positives_repondues"], m["negatives_ecartees"]) == (1, 1)
    assert [e["id"] for e in r["echecs_mesure"]] == ["M2"]
    assert metriques(rs[:2], 0.5)["seuil"] == 0.5


def test_detail_par_question():
    from sga.rag.evaluation import detail

    d = detail(res("1", [("x", 0.5), ("a", 0.8), ("a", 0.6)]))
    assert d == {"id": "1", "jeu": "reglage", "negative": False, "rang": 2,
                 "sim_attendu": 0.8, "sim_max": 0.8}  # fmt: skip
    vide = detail(res("2", [], attendus=()))
    assert (vide["rang"], vide["sim_attendu"], vide["sim_max"], vide["negative"]) == (
        None, None, 0.0, True,
    )
    deux = [res("R", [("a", 0.9)]), res("M", [("a", 0.9)], jeu="mesure")]
    assert len(rapport(deux)["detail"]) == 2
