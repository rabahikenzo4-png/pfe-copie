"""Objectifs : couverture, exposition, complexité (P7.2)."""

import numpy as np

from sga.optimiseur.espace import FAMILLES
from sga.optimiseur.objectifs import POIDS_MODE, Evaluateur
from sga.pdp.acces.modele import Mode


def test_valeurs_de_la_matrice_actuelle(espace, evaluateur, matrice):
    o = evaluateur.evaluer(espace.depuis_matrice(matrice))
    assert o.par_famille == {"DIR": 1.0, "MKT": 1.0, "PRD": 1.0, "DAT": 15 / 22}
    assert o.couverture == (3 + 15 / 22) / 4
    assert o.exposition == 704.0 and o.complexite == 15
    assert o.minimiser() == (1 - o.couverture, 704.0, 15.0)


def test_exposition_recalculee_a_la_main_sur_la_matrice_actuelle(evaluateur, matrice, modele):
    """Somme explicite colonnes x rang x (poids du mode + 2 si exportable) sur les 4 familles."""
    total = 0
    for f in FAMILLES:
        for g, regle in matrice.acces[f].items():
            info = modele.catalogue.groupes[g]
            colonnes = sum(c.groupe == g for c in modele.catalogue.colonnes)
            rang = info.rang if info.rang is not None else 5
            total += colonnes * rang * (POIDS_MODE[regle.mode] + (2 if regle.exportable else 0))
    assert total == evaluateur.exposition(
        {f: {g: r.mode for g, r in matrice.acces[f].items()} for f in FAMILLES}
    )


def test_relever_un_gene_d_un_cran_augmente_strictement_l_exposition(espace, evaluateur):
    x = [0] * len(espace.genes)
    base = evaluateur.evaluer(x).exposition
    for i, borne in enumerate(espace.bornes):
        for cran in range(1, borne + 1):
            y = list(x)
            y[i] = cran
            assert evaluateur.evaluer(y).exposition > base
            assert (
                evaluateur.evaluer(y).exposition
                > evaluateur.evaluer([*y[:i], cran - 1, *y[i + 1 :]]).exposition
            )


def test_la_couverture_ne_baisse_jamais_quand_on_ouvre_un_gene_sauf_generalise_sur_exact(
    espace, evaluateur
):
    """Monotonie : ouvrir un cran ne retire aucune question, hors passage AGREGE -> GENERALISE (la
    forme exacte disparaît, c'est justement l'écart que mesure DAT)."""
    rng = np.random.default_rng(7)
    for _ in range(100):
        x = list(espace.aleatoire(rng))
        i = int(rng.integers(len(x)))
        if x[i] == espace.bornes[i]:
            continue
        gene = espace.genes[i]
        y = list(x)
        y[i] += 1
        avant, apres = evaluateur.evaluer(x).couverture, evaluateur.evaluer(y).couverture
        if gene.modes[y[i]] is not Mode.GENERALISE:
            assert apres >= avant, (gene, x, y)


def test_complexite_se_reduit_aux_modes_imposes_si_toutes_les_familles_sont_alignees(
    espace, evaluateur
):
    """Tous les gènes au plus protecteur commun du groupe : il ne reste que les exceptions
    imposées. IDENTIFIANT : DIR et PRD refusent, MKT exporte, DAT pseudonymise (majorité REFUSE,
    deux exceptions) ; FLUX : refusé partout. Plus les colonnes exportables et la portée."""
    x = [0] * len(espace.genes)
    for groupe in espace.groupes:
        positions = [i for i, g in enumerate(espace.genes) if g.groupe == groupe]
        if positions:
            communs = set.intersection(*(set(espace.genes[i].modes) for i in positions))
            mode = min(communs, key=POIDS_MODE.get)
            for i in positions:
                x[i] = espace.genes[i].modes.index(mode)
    modes = espace.modes(x)
    for g in espace.groupes:
        if g != "IDENTIFIANT":
            assert len({modes[f][g] for f in FAMILLES}) == 1, g
    assert evaluateur.complexite(modes) - evaluateur._complexite_fixe == 2


def test_une_exception_de_plus_coute_exactement_un(espace, evaluateur):
    x = [0] * len(espace.genes)
    base = evaluateur.complexite(espace.modes(x))
    i = next(k for k, g in enumerate(espace.genes) if g.famille == "DIR" and g.groupe == "ACTIVITE")
    y = list(x)
    y[i] = 2  # CLAIR chez DIR seul, alors que les trois autres familles restent au minimum
    assert evaluateur.complexite(espace.modes(y)) == base + 1


def test_egalite_de_majorite_depart_au_mode_le_moins_expose(espace, evaluateur):
    """Deux familles en REFUSE, deux en CLAIR : le majoritaire retenu est REFUSE (moins exposé),
    donc deux exceptions et non pas deux dans l'autre sens, à coût égal : on vérifie la valeur."""
    x = [0] * len(espace.genes)
    positions = [i for i, g in enumerate(espace.genes) if g.groupe == "ACTIVITE"]
    for i in positions[:2]:
        x[i] = 2
    modes = espace.modes(x)
    base = evaluateur.complexite(espace.modes([0] * len(espace.genes)))
    assert evaluateur.complexite(modes) == base + 2


def test_evaluateur_deterministe_et_independant_de_l_ordre(espace, evaluateur):
    rng = np.random.default_rng(3)
    xs = [espace.aleatoire(rng) for _ in range(20)]
    premier = [evaluateur.evaluer(x) for x in xs]
    second = [evaluateur.evaluer(x) for x in reversed(xs)][::-1]
    assert premier == second


def test_la_matrice_actuelle_n_est_pas_dominee_par_une_matrice_aleatoire_sur_les_trois_objectifs(
    espace, evaluateur, matrice
):
    """Sanity : le tirage aléatoire ne produit pas de matrice qui la domine trivialement."""
    ref = evaluateur.evaluer(espace.depuis_matrice(matrice)).minimiser()
    rng = np.random.default_rng(42)
    dominantes = 0
    for _ in range(2000):
        v = evaluateur.evaluer(espace.aleatoire(rng)).minimiser()
        dominantes += all(a <= b for a, b in zip(v, ref, strict=True)) and v != ref
    assert dominantes == 0


def test_evaluateur_reconstruit_donne_les_memes_valeurs(espace, couverture, matrice):
    ev = Evaluateur(espace, couverture)
    assert ev.complexite(espace.modes(espace.depuis_matrice(matrice))) == 15
