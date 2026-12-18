"""Projection du graphe sémantique (P6.2), sans Neo4j : ce qui sera écrit dans le graphe."""

from sga.graph.semantique import empreinte, lignes
from sga.pdp.acces.matrice import charger_matrice
from sga.semantique.modele import charger_modele


def test_projection_complete_et_deterministe():
    m, mat = charger_modele(), charger_matrice()
    d = lignes(m, mat)
    assert len(d["tables"]) == len(m.tables) and len(d["colonnes"]) == len(m.catalogue.colonnes)
    assert len(d["peut_voir"]) == 5 * 8 and len(d["postes"]) == len(mat.postes)
    assert empreinte(d) == empreinte(lignes(m, mat))


def test_le_radical_n_est_dans_aucune_table_du_graphe():
    d = lignes(charger_modele(), charger_matrice())
    (radical,) = [c for c in d["colonnes"] if c["nom"] == "radical"]
    assert radical["table"] is None


def test_indicateur_par_produit_relie_a_tous_ses_produits():
    d = lignes(charger_modele(), charger_matrice())
    (taux,) = [i for i in d["indicateurs"] if i["nom"] == "taux_detention"]
    assert len(taux["produits"]) == 11 and "top_epargne" in taux["colonnes"]
    (nb,) = [i for i in d["indicateurs"] if i["nom"] == "nb_clients"]
    assert nb["colonnes"] == [] and nb["produits"] == []
