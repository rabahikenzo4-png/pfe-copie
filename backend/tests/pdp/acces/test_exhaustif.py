"""Table de référence famille x groupe x type de demande, écrite à la main d'après le rapport v2.

Elle ne lit pas `policy/matrice.yaml` : si quelqu'un change la matrice sans que le DPO ne
change cette table, ce test casse. Le rapport (partie 3.5) est la référence, pas le fichier.
"""

import pytest

from sga.pdp.acces import Mode

from .conftest import FAMILLES, demande

R, A, G, P, C, E = (
    Mode.REFUSE, Mode.AGREGE, Mode.GENERALISE, Mode.PSEUDONYMISE, Mode.CLAIR, Mode.EXPORT_FINALISE,
)  # fmt: skip
GROUPES = (
    "IDENTIFIANT", "QUASI_ID", "REFERENTIEL", "ACTIVITE", "PRODUITS", "SCORE_ATTRITION",
    "SCORES_APPETENCE", "FLUX",
)  # fmt: skip
#             IDENT QUASI REFER ACTIV PRODU ATTRI APPET FLUX
REFERENCE = {
    "DIR": (R, A, A, A, A, A, A, A),
    "MKT": (E, A, A, A, A, A, A, R),
    "PRD": (R, A, A, A, A, A, A, R),
    "DAT": (P, G, C, C, C, C, C, C),
    "AUD": (R, R, R, R, R, R, R, R),
}
# Groupes qu'un ciblage marketing peut inclure dans un export (rapport v2, parties 3.5 et 11.2).
EXPORTABLES_MKT = {"IDENTIFIANT", "QUASI_ID", "SCORE_ATTRITION", "SCORES_APPETENCE"}
FINALITE_DETAIL = {"DIR": "pilotage", "MKT": "pilotage", "PRD": "pilotage", "DAT": "etude",
                   "AUD": "pilotage"}  # fmt: skip

CAS = [(f, i) for f in FAMILLES for i in range(len(GROUPES))]


def attendu(famille: str, groupe: int) -> Mode:
    return REFERENCE[famille][groupe]


def colonnes_du_groupe(catalogue, groupe):
    return [c for c in catalogue.colonnes if c.groupe == GROUPES[groupe]]


@pytest.mark.parametrize(("famille", "g"), CAS, ids=[f"{f}-{GROUPES[i]}" for f, i in CAS])
def test_requete_agregee(moteur, catalogue, famille, g):
    for col in colonnes_du_groupe(catalogue, g):
        d = moteur.decider(demande(famille, (col.nom,), produit=col.produit or "epargne"))
        mode = attendu(famille, g)
        accorde = mode not in (R, E)  # un identifiant d'export n'est jamais servi dans le chat
        assert d.accordee is accorde, (famille, col.nom, d)
        assert d.mode(col.nom) is (mode if accorde else R)


@pytest.mark.parametrize(("famille", "g"), CAS, ids=[f"{f}-{GROUPES[i]}" for f, i in CAS])
def test_requete_en_detail(moteur, catalogue, famille, g):
    for col in colonnes_du_groupe(catalogue, g):
        d = moteur.decider(
            demande(
                famille, (col.nom,), produit=col.produit or "epargne", agrege=False,
                finalite=FINALITE_DETAIL[famille],
            )  # fmt: skip
        )
        mode = attendu(famille, g)
        accorde = mode in (G, P, C)  # agrégat seul et export finalisé sont refusés en détail
        assert d.accordee is accorde, (famille, col.nom, d)
        assert d.mode(col.nom) is (mode if accorde else R)


@pytest.mark.parametrize(("famille", "g"), CAS, ids=[f"{f}-{GROUPES[i]}" for f, i in CAS])
def test_export_de_ciblage(moteur, catalogue, famille, g):
    for col in colonnes_du_groupe(catalogue, g):
        d = moteur.decider(
            demande(
                famille, (col.nom,), produit=col.produit or "epargne", agrege=False, export=True,
                finalite="campagne", limite=100, taille_groupe=None,
            )  # fmt: skip
        )
        accorde = famille == "MKT" and GROUPES[g] in EXPORTABLES_MKT
        assert d.accordee is accorde, (famille, col.nom, d)
        assert d.mode(col.nom) is (E if accorde else R)


def test_la_table_de_reference_couvre_les_5_familles_et_les_8_groupes(catalogue):
    assert tuple(REFERENCE) == FAMILLES
    assert all(len(ligne) == len(GROUPES) for ligne in REFERENCE.values())
    assert {c.groupe for c in catalogue.colonnes} == set(GROUPES)
