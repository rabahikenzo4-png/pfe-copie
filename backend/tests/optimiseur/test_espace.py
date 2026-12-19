"""Codage des matrices en gènes, domaines et réparation (P7.2)."""

import numpy as np
import pytest

from sga.optimiseur.espace import FAMILLES, GROUPE_FIXE, Espace
from sga.pdp.acces.matrice import CONTRAINTES_METIER, verifier_matrice
from sga.pdp.acces.modele import Mode


def test_un_gene_par_cellule_libre_des_quatre_familles(espace, modele):
    attendu = len(FAMILLES) * (len(modele.catalogue.groupes) - 1) - len(CONTRAINTES_METIER)
    assert len(espace.genes) == attendu == 26
    cellules = {(g.famille, g.groupe) for g in espace.genes}
    assert len(cellules) == 26
    assert all(g.groupe != GROUPE_FIXE and g.famille != "AUD" for g in espace.genes)
    assert not cellules & set(CONTRAINTES_METIER)


def test_le_domaine_d_un_gene_est_exactement_l_ensemble_de_ses_modes_valides(
    espace, matrice, modele
):
    """Pour chaque gène et chaque mode applicable : valide pour `verifier_matrice` si et seulement
    si le mode figure dans le domaine (la vérité reste l'invariant dur, pas notre copie)."""
    from dataclasses import replace

    for g in espace.genes:
        for valeur in modele.catalogue.groupes[g.groupe].modes_applicables:
            acces = {f: dict(ligne) for f, ligne in matrice.acces.items()}
            acces[g.famille][g.groupe] = replace(acces[g.famille][g.groupe], mode=Mode(valeur))
            valide = not verifier_matrice(replace(matrice, acces=acces), modele.catalogue)
            assert (Mode(valeur) in g.modes) == valide, (g.famille, g.groupe, valeur)
    # Des modes sont bel et bien exclus (sinon la réparation serait sans objet).
    assert any(len(g.modes) < len(modele.catalogue.groupes[g.groupe].modes_applicables)
               for g in espace.genes)  # fmt: skip


def test_taille_exacte_et_ordre_de_grandeur(espace):
    produit = 1
    for g in espace.genes:
        produit *= len(g.modes)
    assert espace.taille == produit
    assert 10**11 < espace.taille < 10**13  # ~5.0e11 : l'ADR 0017 annonçait à tort 10^24


def test_la_matrice_actuelle_est_dans_l_espace_et_se_reconstruit(espace, matrice, modele):
    x = espace.depuis_matrice(matrice)
    reconstruite = espace.vers_matrice(x)
    assert reconstruite == matrice
    assert not verifier_matrice(reconstruite, modele.catalogue)


def test_tout_individu_dans_les_bornes_est_une_matrice_valide(espace, modele):
    rng = np.random.default_rng(42)
    for _ in range(300):
        matrice = espace.vers_matrice(espace.aleatoire(rng))
        assert not verifier_matrice(matrice, modele.catalogue)


def test_les_extremes_de_chaque_gene_sont_valides(espace, matrice, modele):
    base = list(espace.depuis_matrice(matrice))
    for i, borne in enumerate(espace.bornes):
        for valeur in (0, borne):
            x = list(base)
            x[i] = valeur
            assert not verifier_matrice(espace.vers_matrice(x), modele.catalogue)


def test_les_cellules_fixes_ne_bougent_jamais(espace, matrice):
    rng = np.random.default_rng(1)
    for _ in range(50):
        m = espace.vers_matrice(espace.aleatoire(rng))
        assert m.acces["AUD"] == matrice.acces["AUD"]
        for f in FAMILLES:
            assert m.acces[f][GROUPE_FIXE] == matrice.acces[f][GROUPE_FIXE]
        for (f, g), mode in CONTRAINTES_METIER.items():
            assert m.acces[f][g].mode is mode
        # export et portée conservés partout
        for f, ligne in matrice.acces.items():
            for g, regle in ligne.items():
                assert (m.acces[f][g].export, m.acces[f][g].portee) == (regle.export, regle.portee)


def test_reparation_ramene_dans_les_bornes_et_est_idempotente(espace):
    hors = [-5] + [99] * (len(espace.genes) - 1)
    r = espace.reparer(hors)
    assert r[0] == 0 and r[1:] == espace.bornes[1:]
    assert espace.reparer(r) == r
    assert espace.reparer(list(map(float, r))) == r  # pymoo fournit parfois des flottants


def test_reparation_refuse_un_individu_de_mauvaise_longueur(espace):
    with pytest.raises(ValueError, match="26 gènes attendus"):
        espace.reparer([0, 1])


def test_un_mode_hors_domaine_est_refuse_au_codage(espace, matrice):
    from dataclasses import replace

    acces = {f: dict(ligne) for f, ligne in matrice.acces.items()}
    acces["DIR"]["REFERENTIEL"] = replace(acces["DIR"]["REFERENTIEL"], mode=Mode.GENERALISE)
    with pytest.raises(ValueError, match="DIR/REFERENTIEL"):
        espace.depuis_matrice(replace(matrice, acces=acces))


def test_les_modes_sont_ranges_du_plus_protecteur_au_plus_expose(espace):
    from sga.optimiseur.objectifs import POIDS_MODE

    for g in espace.genes:
        poids = [POIDS_MODE[m] for m in g.modes]
        assert poids == sorted(poids) and len(set(poids)) == len(poids), g


def test_espace_est_deterministe(modele, matrice):
    a, b = Espace(modele.catalogue, matrice), Espace(modele.catalogue, matrice)
    assert a.genes == b.genes
    rng1, rng2 = np.random.default_rng(42), np.random.default_rng(42)
    assert a.aleatoire(rng1) == b.aleatoire(rng2)
