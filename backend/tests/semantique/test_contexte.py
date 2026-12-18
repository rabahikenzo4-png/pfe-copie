"""Contexte visible (P6.3) : ce que le LLM a le droit de connaître, famille par famille."""

from dataclasses import replace

from sga.pdp.acces import Mode
from sga.semantique.contexte import Sonde, calculer_contexte
from tests.semantique.conftest import NOW, principal


def test_dir_voit_tout_y_compris_les_mouvements(contexte):
    c = contexte("DIR")
    assert {"mois", "agence", "age", "wilaya"} <= c.dimensions
    assert {"debit_moyen", "freq_credit_moyenne"} <= set(c.indicateurs)
    assert not c.vide and c.equivalences == {}


def test_mkt_ne_voit_pas_les_mouvements(contexte):
    c = contexte("MKT")
    assert "mois" not in c.dimensions and "debit_moyen" not in c.indicateurs
    assert "taux_detention" in c.indicateurs and "wilaya" in c.dimensions


def test_prd_est_limite_a_son_produit_pour_les_scores(contexte):
    c = contexte("PRD")
    assert c.indicateurs["score_appetence_moyen"] == ("epargne",)
    assert c.produit_poste == "epargne" and c.poste == "CDP_EPARGNE" and c.famille == "PRD"
    assert "score_appetence_carte" not in c.filtres and "score_appetence_epargne" in c.filtres


def test_dat_ne_voit_que_les_formes_generalisees(contexte):
    c = contexte("DAT")
    assert "age" not in c.dimensions and "tranche_age" in c.dimensions
    assert "age" not in c.filtres and "tranche_age" in c.filtres
    assert "wilaya" not in c.dimensions and "agence" not in c.dimensions
    assert set(c.equivalences) == {"age"} and c.equivalences["age"].vers == "tranche_age"


def test_aud_ne_voit_aucune_donnee(contexte):
    c = contexte("AUD")
    assert c.vide and not c.dimensions and not c.filtres and c.synonymes == ()


def test_les_synonymes_ne_portent_que_sur_le_visible(contexte):
    for famille in ("DIR", "DAT", "PRD"):
        c = contexte(famille)
        for _texte, cible, valeur in c.synonymes:
            visibles = {
                "indicateur": set(c.indicateurs), "dimension": set(c.dimensions),
                "produit": {p for ps in c.indicateurs.values() for p in ps},
            }  # fmt: skip
            assert valeur in visibles[cible]
    assert contexte("DIR").synonymes == tuple(sorted(contexte("DIR").synonymes))


def test_les_candidats_de_neo4j_restreignent_le_contexte(modele, moteur):
    candidats = {"Indicateur": {"nb_clients", "taux_detention"}, "Dimension": {"segment"}}
    c = calculer_contexte(modele, moteur, principal("DIR"), NOW, candidats=candidats)
    assert set(c.indicateurs) == {"nb_clients", "taux_detention"}
    assert c.dimensions == {"segment"} and c.filtres == frozenset()


def test_nb_clients_exige_un_axe_visible(modele, moteur):
    candidats = {"Indicateur": {"nb_clients"}}  # aucune dimension candidate
    c = calculer_contexte(modele, moteur, principal("DIR"), NOW, candidats=candidats)
    assert c.vide and c.indicateurs == {}


def test_les_synonymes_peuvent_etre_fournis(modele, moteur):
    donnes = [("clientele", "dimension", "segment"), ("x", "dimension", "mois_inconnu")]
    c = calculer_contexte(modele, moteur, principal("DIR"), NOW, synonymes=donnes)
    assert c.synonymes == (("clientele", "dimension", "segment"),)


def test_la_sonde_memoise_et_signale_les_refus(modele, moteur):
    sonde = Sonde(moteur, principal("DIR"), NOW)
    premier = sonde.modes(["segment", "wilaya"])
    assert premier is sonde.modes(["wilaya", "segment", "wilaya"])  # même ensemble : même objet
    assert premier is not None and all(isinstance(m, Mode) for m in premier.values())
    assert Sonde(moteur, principal("AUD"), NOW).modes(["segment"]) is None


def test_un_contexte_sans_indicateur_est_vide(contexte):
    assert replace(contexte("DIR"), indicateurs={}).vide
