"""Z3 : invariants prouvés pour toutes les demandes, et équivalence avec le moteur Python."""

import itertools
import random
from datetime import timedelta

import pytest
import z3

from sga.pdp.acces import Demande, Principal
from sga.pdp.acces.modele import Mode
from sga.pdp.acces.z3_preuves import INDEX, Prouveur, prouver_invariants

from .conftest import FAMILLES, NOW, POSTES, demande

PASSE = NOW - timedelta(microseconds=1)
INVARIANTS = {
    "habilitation_0_aucun_acces", "identifiant_jamais_en_clair", "expiration_bloque_tout",
    "inference_bloque_tout", "k_anonymat_bloque_agregats_et_generalises",
    "agregat_jamais_hors_requete_agregee", "nominatif_exige_une_finalite",
    "export_exige_la_finalite_campagne", "export_plafonne", "export_jamais_dans_le_chat",
    "export_n_est_pas_agrege", "habilitation_maximale_sans_export",
    "mls_jamais_au_dessus_de_l_habilitation",
    "score_par_produit_limite_au_produit_du_poste", "exigence_metier_sans_montants",
}  # fmt: skip


@pytest.fixture(scope="module")
def prouveur(matrice, catalogue):
    return Prouveur(matrice, catalogue)


# --- Preuves -------------------------------------------------------------------------------------
def test_tous_les_invariants_sont_prouves_sur_la_vraie_matrice(prouveur):
    resultat = prouveur.invariants()
    assert set(resultat) == INVARIANTS
    assert [nom for nom, prouve in resultat.items() if not prouve] == []


def test_raccourci_pour_l_optimiseur(matrice, catalogue):
    assert all(prouver_invariants(matrice, catalogue).values())


def test_une_preuve_peut_echouer_la_machinerie_n_est_pas_vide(prouveur):
    # « DIR obtient une colonne en agrégé » est satisfiable : l'absence de preuve est détectée.
    e = prouveur.enc
    assert prouveur._prouvee(z3.And(e.est("DIR"), e.permis("segment"))) is False
    assert prouveur._prouvee(z3.And(e.est("AUD"), e.permis("segment"))) is True


def modifie(variante, prouver, modif):
    return prouver(variante(modif))


@pytest.mark.parametrize(
    ("invariant", "modif"),
    [
        ("exigence_metier_sans_montants", lambda d: d["acces"]["MKT"].update(FLUX="AGREGE")),
        ("identifiant_jamais_en_clair", lambda d: d["acces"]["DAT"].update(IDENTIFIANT="CLAIR")),
        (
            "habilitation_maximale_sans_export",
            lambda d: (
                d["familles"]["DAT"].update(finalites=["etude", "campagne"]),
                d["acces"]["DAT"].update(SCORE_ATTRITION={"mode": "CLAIR", "export": True}),
            ),
        ),
        (
            "score_par_produit_limite_au_produit_du_poste",
            lambda d: d["acces"]["PRD"].update(SCORES_APPETENCE="AGREGE"),
        ),
    ],
    ids=["sans_montants", "identifiant_en_clair", "dat_exporte", "prd_voit_tous_les_scores"],
)
def test_les_preuves_echouent_sur_une_matrice_qui_viole_la_regle(
    variante, catalogue, invariant, modif
):
    candidate = variante(modif)
    resultat = prouver_invariants(candidate, catalogue)
    assert resultat[invariant] is False
    assert [n for n, ok in resultat.items() if not ok] == [invariant]  # et seulement celle-là


def test_une_matrice_sans_famille_sans_donnee_ni_sans_export_reste_prouvable(variante, catalogue):
    def modif(d):
        d["familles"]["AUD"]["habilitation"] = 1
        d["familles"]["DAT"]["habilitation"] = 3

    resultat = prouver_invariants(variante(modif), catalogue)
    assert resultat["habilitation_0_aucun_acces"] and resultat["habilitation_maximale_sans_export"]


# --- Équivalence Python / Z3 ----------------------------------------------------------------------
def principaux():
    """Un principal par famille, plus des cas limites sur le produit du poste."""
    liste = [Principal(f"u-{f}", f, POSTES[f][0], POSTES[f][1]) for f in FAMILLES]
    liste.append(Principal("u-prd-2", "PRD", "CDP_PPI", "ppi"))
    liste.append(Principal("u-prd-3", "PRD", "CDP_PPI", None))
    liste.append(Principal("u-prd-4", "PRD", "CDP_PPI", "crypto"))
    return liste


PRINCIPAUX = principaux()
DRAPEAUX = [(True, False), (False, False), (False, True), (True, True)]  # (agrege, export)


def comparer(moteur, prouveur, d: Demande):
    attendu = moteur.decider(d)
    assert prouveur.decider(d) == attendu, d


def test_equivalence_structure_des_regles(moteur, prouveur, catalogue):
    """Chaque colonne x principal x agrégé/export x finalité : 7 x 39 x 4 x 5 décisions."""
    for p, c, (agrege, export), finalite in itertools.product(
        PRINCIPAUX, [c.nom for c in catalogue.colonnes], DRAPEAUX,
        [None, "campagne", "etude", "pilotage", "inconnue"],
    ):  # fmt: skip
        comparer(
            moteur, prouveur,
            Demande(p, (c,), agrege, NOW, True, export, finalite, 15, 100),
        )  # fmt: skip


def test_equivalence_regles_globales(moteur, prouveur):
    """Taille de groupe, limite, expiration, inférence : 3 000 combinaisons tirées (graine fixe)."""
    ensembles = [("segment",), ("radical", "age"), ("debit_janv", "score_attrition"),
                 ("score_appetence_epargne", "top_epargne", "cpt_ccp_128")]  # fmt: skip
    grille = list(itertools.product(
        PRINCIPAUX, ensembles, DRAPEAUX, [None, 0, 14, 15, 40], [None, 0, 100, 5000, 5001],
        [None, PASSE, NOW, NOW + timedelta(days=1)], [True, False],
        [None, "campagne", "etude", "pilotage", "aucune", "autre"],
    ))  # fmt: skip
    for p, colonnes, (agrege, export), taille, limite, fin, inference, finalite in random.Random(
        42
    ).sample(grille, 3000):
        principal = Principal(p.sub, p.famille, p.poste, p.produit, fin)
        comparer(
            moteur, prouveur,
            Demande(principal, colonnes, agrege, NOW, inference, export, finalite, taille, limite),
        )  # fmt: skip


def test_equivalence_des_refus_prealables(moteur, prouveur):
    comparer(moteur, prouveur, demande("DIR", ()))
    comparer(moteur, prouveur, demande("DIR", ("segment", "inconnue")))
    inconnu = Demande(Principal("u", "ADM", "RH"), ("segment",), True, NOW, True, taille_groupe=40)
    comparer(moteur, prouveur, inconnu)


def test_une_finalite_nommee_comme_une_valeur_du_solveur_n_est_pas_confondue_avec_l_absence(
    moteur, prouveur
):
    for nom in ("aucune", "inconnue", "autre", "aucun"):
        d = demande("DAT", ("segment",), agrege=False, finalite=nom)
        assert not moteur.decider(d).accordee
        comparer(moteur, prouveur, d)


def test_index_des_modes_est_stable():
    assert [m.value for m in Mode] == [
        "REFUSE", "AGREGE", "GENERALISE", "PSEUDONYMISE", "CLAIR", "EXPORT_FINALISE"
    ]
    assert INDEX[Mode.REFUSE] == 0
