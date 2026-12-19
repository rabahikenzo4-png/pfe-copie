"""Définitions du dictionnaire et documents d'explication des refus (P8.5)."""

import pytest

from sga.pep.copilote.erreurs import MOTIFS
from sga.rag.corpus import Document, charger_corpus
from sga.rag.explication import (
    INDICATEUR_DOCUMENT,
    MOTIF_DOCUMENT,
    SANS_DEFINITION,
    corps_utile,
    definitions,
    reference_politique,
)
from sga.semantique.modele import charger_modele

CORPUS = {d.id: d for d in charger_corpus()}


def test_chaque_indicateur_du_modele_a_une_definition_ou_une_exception():
    noms = set(charger_modele().indicateurs)
    assert noms == set(INDICATEUR_DOCUMENT) | SANS_DEFINITION
    assert not set(INDICATEUR_DOCUMENT) & SANS_DEFINITION


def test_les_documents_de_definition_existent_et_sont_du_dictionnaire():
    for nom, id_ in INDICATEUR_DOCUMENT.items():
        assert id_ in CORPUS and CORPUS[id_].categorie == "dictionnaire", nom


def test_chaque_motif_a_un_document_de_politique_du_meme_motif():
    assert set(MOTIF_DOCUMENT) <= set(MOTIFS)
    assert set(MOTIFS) - set(MOTIF_DOCUMENT) == {"sod", "hors_perimetre"}
    for motif, id_ in MOTIF_DOCUMENT.items():
        assert CORPUS[id_].categorie == "politique_acces" and CORPUS[id_].motif == motif


def test_les_politiques_sont_visibles_de_toutes_les_familles():
    for id_ in MOTIF_DOCUMENT.values():
        for famille in ("DIR", "MKT", "PRD", "DAT", "AUD"):
            assert CORPUS[id_].visible_par(famille, 0, "pack" if famille == "PRD" else None)


def test_corps_utile_sans_titre_ni_pied():
    texte = corps_utile(CORPUS["politique-k-anonymat"])
    assert texte.startswith("Un résultat n'est affiché") and "\n" not in texte
    assert "Document synthétique" not in texte and "# " not in texte


def test_definition_donnee_seulement_si_le_document_est_visible():
    visibles = definitions(["taux_detention", "nb_clients"], CORPUS, "MKT", 1, None)
    assert set(visibles) == {"taux_detention"} and "part des clients" in visibles["taux_detention"]
    # flux mensuels : réservé à DIR et DAT, rang 4
    assert definitions(["debit_moyen"], CORPUS, "MKT", 4, None) == {}
    assert definitions(["debit_moyen"], CORPUS, "DIR", 3, None) == {}
    assert set(definitions(["debit_moyen"], CORPUS, "DIR", 4, None)) == {"debit_moyen"}
    assert definitions(["inconnu"], CORPUS, "DIR", 4, None) == {}
    assert definitions(["taux_detention"], {}, "DIR", 4, None) == {}


def test_definition_coupee_a_la_limite():
    court = definitions(["taux_detention"], CORPUS, "DIR", 4, None, limite=120)
    assert len(court["taux_detention"]) <= 121
    long = corps_utile(CORPUS["dico-taux-detention"])
    assert definitions(["taux_detention"], CORPUS, "DIR", 4, None, limite=10_000) == {
        "taux_detention": long
    }
    sans_phrase = Document("dico-x", "t", "dictionnaire", ("DIR",), 0, 1, "a" * 300)
    coupe = definitions(["taux_detention"], {"dico-taux-detention": sans_phrase}, "DIR", 0, None,
                        limite=100)  # fmt: skip
    assert coupe["taux_detention"] == "a" * 100 + "…"


@pytest.mark.parametrize("motif", sorted(MOTIF_DOCUMENT))
def test_reference_politique_citee_pour_chaque_motif(motif):
    ref = reference_politique(motif, CORPUS, "MKT", 1, None)
    assert ref["document"] == MOTIF_DOCUMENT[motif] and ref["texte"] and ref["titre"]


def test_reference_absente_sans_document_ou_sans_visibilite():
    assert reference_politique("sod", CORPUS, "DIR", 4, None) is None
    assert reference_politique("hors_perimetre", CORPUS, "DIR", 4, None) is None
    assert reference_politique("rbac", {}, "DIR", 4, None) is None
    assert reference_politique("rbac", CORPUS, "XXX", 4, None) is None
