"""Parties pures de la recherche (P8.3) : RRF, seuil, modèle, ensure_visible."""

import pytest

from sga.rag.corpus import Document
from sga.rag.fusion import (
    SEUIL_DEFAUT,
    Contexte,
    Extrait,
    ExtraitNonVisible,
    ModeleIncompatible,
    RechercheError,
    appliquer_seuil,
    ensure_visible,
    fusionner,
    verifier_modele,
)


def ex(i, sim=0.6, doc="d", modele="m"):
    return Extrait(i, doc, 0, f"texte {i}", modele, sim)


def test_rrf_somme_les_rangs_des_deux_listes():
    # a : rang 1 et rang 2 ; b : rang 2 et rang 1 ; c : rang 3 dans une seule liste
    res = fusionner([ex(1), ex(2), ex(3)], [ex(2), ex(1)], k=60)
    assert [e.id for e in res[:2]] == [1, 2] or [e.id for e in res[:2]] == [2, 1]
    attendu = 1 / 61 + 1 / 62
    assert res[0].score == pytest.approx(attendu) and res[1].score == pytest.approx(attendu)
    assert res[2].id == 3 and res[2].score == pytest.approx(1 / 63)


def test_rrf_un_extrait_dans_les_deux_listes_passe_devant():
    res = fusionner([ex(1), ex(9)], [ex(2), ex(9)], k=60)
    assert res[0].id == 9  # 1/62 + 1/62 > 1/61


def test_rrf_depart_par_similarite_puis_identifiant():
    res = fusionner([ex(5, 0.4)], [ex(3, 0.9)], k=60)  # même score 1/61
    assert [e.id for e in res] == [3, 5]
    egaux = fusionner([ex(7, 0.5)], [ex(4, 0.5)])
    assert [e.id for e in egaux] == [4, 7]


def test_rrf_limite_et_doublons():
    res = fusionner([ex(i) for i in range(1, 9)], [], limite=4)
    assert [e.id for e in res] == [1, 2, 3, 4]
    doublon = fusionner([ex(1), ex(1)], [])
    assert len(doublon) == 1 and doublon[0].score == pytest.approx(1 / 61)


def test_rrf_listes_vides_et_parametres_invalides():
    assert fusionner([], []) == []
    with pytest.raises(ValueError):
        fusionner([], [], k=0)
    with pytest.raises(ValueError):
        fusionner([], [], limite=0)


def test_seuil_garde_ce_qui_l_atteint():
    extraits = [ex(1, 0.9), ex(2, SEUIL_DEFAUT), ex(3, SEUIL_DEFAUT - 0.01)]
    assert [e.id for e in appliquer_seuil(extraits)] == [1, 2]
    assert appliquer_seuil(extraits, 0.95) == []
    assert [e.id for e in appliquer_seuil(extraits, -1.0)] == [1, 2, 3]


def test_modele_different_refuse():
    verifier_modele([ex(1, modele="a")], "a")
    with pytest.raises(ModeleIncompatible, match="extrait 2"):
        verifier_modele([ex(1, modele="a"), ex(2, modele="b")], "a")
    assert issubclass(ModeleIncompatible, RechercheError)


def doc(id_, familles=("DIR",), rang=0, produit=None):
    return Document(id_, "t", "regle_metier", familles, rang, 1, "corps", produit)


def test_ensure_visible_accepte_le_visible():
    corpus = {"a": doc("a", ("DIR", "MKT"), 1), "p": doc("p", ("PRD",), 2, "pack")}
    ensure_visible([ex(1, doc="a")], corpus, Contexte("MKT", 1))
    ensure_visible([ex(2, doc="p")], corpus, Contexte("PRD", 2, "pack"))
    ensure_visible([], corpus, Contexte("MKT", 0))


@pytest.mark.parametrize(
    "contexte",
    [Contexte("PRD", 3), Contexte("DIR", 0), Contexte("MKT", 3, "pack")],
    ids=["famille", "rang", "famille-avec-produit"],
)
def test_ensure_visible_refuse_sans_filtrer_en_silence(contexte):
    corpus = {"a": doc("a", ("DIR",), 1)}
    with pytest.raises(ExtraitNonVisible, match="non visible"):
        ensure_visible([ex(1, doc="a")], corpus, contexte)


def test_ensure_visible_refuse_mauvais_produit_et_document_inconnu():
    corpus = {"p": doc("p", ("PRD",), 2, "pack")}
    with pytest.raises(ExtraitNonVisible):
        ensure_visible([ex(1, doc="p")], corpus, Contexte("PRD", 2, "carte"))
    with pytest.raises(ExtraitNonVisible):
        ensure_visible([ex(1, doc="p")], corpus, Contexte("PRD", 2, None))
    with pytest.raises(ExtraitNonVisible, match="inconnu"):
        ensure_visible([ex(1, doc="fantome")], corpus, Contexte("PRD", 2, "pack"))


def test_un_seul_extrait_non_visible_suffit_a_tout_refuser():
    corpus = {"a": doc("a", ("DIR",)), "b": doc("b", ("AUD",), 0)}
    with pytest.raises(ExtraitNonVisible):
        ensure_visible([ex(1, doc="a"), ex(2, doc="b")], corpus, Contexte("DIR", 3))
