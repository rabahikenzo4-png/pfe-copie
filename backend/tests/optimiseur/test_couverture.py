"""La couverture rapide doit coïncider avec le vrai chemin du Copilot (P7.2)."""

import numpy as np
import pytest

from sga.optimiseur.corpus import charger_corpus
from sga.optimiseur.couverture import Couverture, analyser
from sga.optimiseur.reference import couverture_reference
from sga.pdp.acces.modele import Mode

NB_MATRICES = 300


def _rapide(espace, couverture, x):
    return couverture.par_famille(espace.modes(x))


def test_la_matrice_actuelle_a_la_couverture_du_vrai_pdp(
    espace, couverture, matrice, modele, questions
):
    attendu = couverture_reference(matrice, modele, questions)
    assert _rapide(espace, couverture, espace.depuis_matrice(matrice)) == attendu
    assert attendu["DIR"] == attendu["MKT"] == attendu["PRD"] == 1.0
    assert 0 < attendu["DAT"] < 1


def test_couverture_rapide_egale_au_vrai_pdp_sur_des_matrices_aleatoires(
    espace, couverture, modele, questions
):
    rng = np.random.default_rng(42)
    differentes = 0
    for _ in range(NB_MATRICES):
        x = espace.aleatoire(rng)
        attendu = couverture_reference(espace.vers_matrice(x), modele, questions)
        assert _rapide(espace, couverture, x) == attendu, x
        differentes += attendu != {"DIR": 1.0, "MKT": 1.0, "PRD": 1.0, "DAT": 1.0}
    assert differentes > NB_MATRICES * 0.9  # le tirage explore bien des matrices qui refusent


def test_couverture_rapide_egale_au_vrai_pdp_aux_extremes(espace, couverture, modele, questions):
    """Tout au plus protecteur, tout au plus ouvert, et chaque gène seul à son maximum."""
    plus = tuple(espace.bornes)
    moins = tuple(0 for _ in espace.bornes)
    cas = [moins, plus] + [
        tuple(b if j == i else 0 for j, b in enumerate(espace.bornes))
        for i in range(len(espace.genes))
    ]
    for x in cas:
        attendu = couverture_reference(espace.vers_matrice(x), modele, questions)
        assert _rapide(espace, couverture, x) == attendu, x
    assert max(_rapide(espace, couverture, plus).values()) > min(
        _rapide(espace, couverture, moins).values()
    )


def test_la_couverture_est_nulle_si_tout_est_refuse_et_maximale_si_tout_est_ouvert(
    espace, couverture
):
    moins = _rapide(espace, couverture, tuple(0 for _ in espace.bornes))
    # Le plus ouvert pour la couverture : GENERALISE (QUASI_ID) retire la forme exacte, on lui
    # préfère AGREGE ; partout ailleurs le dernier mode du domaine.
    ouvert = tuple(
        max(i for i, m in enumerate(g.modes) if m is not Mode.GENERALISE) for g in espace.genes
    )
    plus = _rapide(espace, couverture, ouvert)
    generalise = _rapide(espace, couverture, tuple(espace.bornes))
    assert (
        generalise["DIR"] < plus["DIR"]
    )  # GENERALISE n'est pas « plus ouvert » pour la couverture
    # MKT ne peut pas refuser les groupes exportés (tranche d'âge, wilaya, scores : exigence
    # métier de l'export de ciblage) : le minimum du domaine y couvre encore les questions qui ne
    # touchent que ces groupes.
    assert moins["DIR"] == moins["PRD"] == moins["DAT"] == 0.0, moins
    assert 0 < moins["MKT"] < 0.5, moins
    assert plus["DIR"] == plus["MKT"] == plus["PRD"] == 1.0
    assert plus["DAT"] == 1.0  # AGREGE sur QUASI_ID rend l'âge exact


def test_un_axe_generalise_remplace_l_axe_exact_mais_pas_un_filtre_exact(
    espace, couverture, matrice, questions
):
    """DAT est en GENERALISE sur QUASI_ID : `age` en axe passe (équivalence tranche_age), pas `age`
    en filtre."""
    x = espace.depuis_matrice(matrice)
    dat = [q for q in questions if q.famille == "DAT"]
    axe = next(q for q in dat if q.requete.get("dimensions") == ["age"])
    filtre = next(q for q in dat if any(f["champ"] == "age" for f in q.requete.get("filtres", [])))
    besoins = {b.question: b for b in couverture.besoins}
    modes = espace.modes(x)["DAT"]
    assert couverture._couverte(besoins[axe.id], modes, True)
    assert not couverture._couverte(besoins[filtre.id], modes, True)


def test_un_indicateur_sans_colonne_exige_au_moins_un_axe_visible(couverture, espace, matrice):
    sans = next(b for b in couverture.besoins if b.sans_colonne)
    modes = espace.modes(espace.depuis_matrice(matrice))[sans.famille]
    assert couverture._couverte(sans, modes, True)
    assert not couverture._couverte(sans, modes, False)


def test_une_exigence_sans_colonne_n_est_jamais_visible(couverture, espace, matrice):
    from sga.optimiseur.couverture import Exigence

    modes = espace.modes(espace.depuis_matrice(matrice))["DIR"]
    assert not couverture._visible(Exigence(()), "DIR", modes)


def test_la_portee_par_produit_limite_prd_a_son_produit(
    espace, couverture, matrice, modele, questions
):
    """Un chef de produit ne voit que le score d'appétence de SON produit (ABAC) : la même question
    sur un autre produit est refusée, identique pour le vrai PDP et la version rapide."""
    from dataclasses import replace

    q = next(q for q in questions if q.famille == "PRD" and q.poste == "CDP_CARTE"
             and q.requete["indicateurs"][0]["nom"] == "score_appetence_moyen")  # fmt: skip
    autre = replace(q, id="PRD-99", requete={
        **q.requete, "indicateurs": [{"nom": "score_appetence_moyen", "produit": "epargne"}]
    })  # fmt: skip
    assert couverture_reference(matrice, modele, [q])["PRD"] == 1.0
    assert couverture_reference(matrice, modele, [autre])["PRD"] == 0.0
    rapide = Couverture([analyser(autre, modele, matrice)], modele, matrice)
    assert rapide.par_famille(espace.modes(espace.depuis_matrice(matrice))) == {"PRD": 0.0}


def test_le_poste_par_defaut_est_le_premier_de_la_famille(modele, matrice, questions):
    from dataclasses import replace

    q = next(q for q in questions if q.famille == "MKT")
    assert q.poste is None
    sans = analyser(q, modele, matrice)
    avec = analyser(replace(q, poste="RESP_CRM"), modele, matrice)
    assert sans == avec


def test_corpus_non_conforme_refuse(tmp_path):
    fichier = tmp_path / "corpus.yaml"
    fichier.write_text("version: 2\nstatut: x\nquestions: []\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Corpus invalide"):
        charger_corpus(fichier)
