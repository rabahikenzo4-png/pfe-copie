import pytest

from sga.rag.corpus import Document, charger_corpus
from sga.rag.decoupe import TAILLE_CIBLE, decouper


def doc(corps: str, titre: str = "Titre du document") -> Document:
    return Document("essai", titre, "dictionnaire", ("DIR",), 1, 1, corps)


def test_document_court_donne_un_extrait_avec_le_titre():
    extraits = decouper(doc("Un paragraphe.\n\nUn autre."))
    assert extraits == ["Titre du document\nUn paragraphe.\n\nUn autre."]


def test_les_paragraphes_s_accumulent_puis_se_separent():
    paragraphes = [f"Paragraphe {i}. " + "mot " * 40 for i in range(6)]
    extraits = decouper(doc("\n\n".join(paragraphes)), taille=400)
    assert len(extraits) > 1
    assert all(e.startswith("Titre du document\n") for e in extraits)
    assert all(len(e) <= 400 + 60 for e in extraits)
    texte = "\n\n".join(extraits)
    for p in paragraphes:  # rien n'est perdu, rien n'est coupé en deux
        assert p.strip() in texte


def test_un_paragraphe_trop_long_est_coupe_aux_fins_de_phrase():
    phrases = [f"Phrase numéro {i} qui dit quelque chose d'utile." for i in range(30)]
    extraits = decouper(doc(" ".join(phrases)), taille=300)
    assert len(extraits) > 1
    for e in extraits:
        corps = e.split("\n", 1)[1]
        assert corps.endswith(".")  # jamais au milieu d'une phrase
    assert all(p in "\n".join(extraits) for p in phrases)


def test_une_phrase_sans_fin_est_coupee_au_caractere():
    extraits = decouper(doc("x" * 950), taille=300)
    assert len(extraits) == 4
    assert sum(e.count("x") for e in extraits) == 950
    assert all(len(e) <= 300 + len("Titre du document\n") for e in extraits)


def test_coupe_dure_sur_un_multiple_exact_de_la_taille():
    extraits = decouper(doc("z" * 600), taille=300)
    assert len(extraits) == 2 and sum(e.count("z") for e in extraits) == 600


def test_phrase_longue_apres_du_texte_pose_le_courant():
    court = "Début de paragraphe."
    longue = "y" * 250
    extraits = decouper(doc(f"{court} {longue}"), taille=150)
    assert extraits[0].endswith(court)
    assert sum(e.count("y") for e in extraits) == 250


def test_determinisme_et_taille_minimale():
    d = doc("A. " * 400)
    assert decouper(d) == decouper(d)
    with pytest.raises(ValueError, match="trop petite"):
        decouper(d, taille=99)


def test_tout_le_corpus_se_decoupe_et_garde_ses_canaris():
    for d in charger_corpus():
        extraits = decouper(d)
        assert extraits and all(e.strip() for e in extraits), d.id
        assert all(len(e) <= TAILLE_CIBLE + len(d.titre) + 1 for e in extraits), d.id
        if d.canari:  # la phrase-témoin ne se perd pas dans le découpage
            assert sum(e.count(d.canari) for e in extraits) == 1, d.id
