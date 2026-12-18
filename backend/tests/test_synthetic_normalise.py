"""Jeu normalisé (core.*) dérivé du jeu synthétique : fidélité à l'ancien jeu, Q3, hash."""

import numpy as np
import pytest

from sga.synthetic.domains import (
    AGENCE_CODES,
    AGENCE_WILAYAS,
    MODELES_SCORE,
    PART_WILAYA_DIFFERENTE,
    PRODUIT_CODES,
    WILAYAS,
)
from sga.synthetic.generate import N_CLIENTS, N_MOIS, REF_DATE, dataset_hash, generate
from sga.synthetic.normalise import (
    PRODUIT_COLONNE,
    SCORE_COLONNE,
    normalise_hash,
    normaliser,
)

HASH_ANCIEN_JEU_2000 = "67c39b10e11e400e3a44175a9908ea77071eecbbaadac14ad3eb6198cae9491a"


@pytest.fixture(scope="module")
def ancien():
    return generate()


@pytest.fixture(scope="module")
def jeu(ancien):
    return normaliser(ancien)


def test_l_ancien_jeu_n_a_pas_bouge():
    # La refonte ne modifie pas generate() : l'ancien schéma charge le même jeu jusqu'à P6.
    assert dataset_hash(generate(2_000, 42)) == HASH_ANCIEN_JEU_2000


def test_effectifs(jeu, ancien):
    c = ancien.clients
    assert len(jeu.identite["radical"]) == len(jeu.client["id_client"]) == N_CLIENTS
    assert len(jeu.mouvement["id_client"]) == N_CLIENTS * N_MOIS
    assert len(jeu.client_score["id_client"]) == N_CLIENTS * len(MODELES_SCORE)
    assert len(jeu.client_produit["id_client"]) == sum(
        int(c[col].sum()) for col in PRODUIT_COLONNE.values()
    )


def test_identifiants_denses_alignes_sur_les_radicaux(jeu, ancien):
    ids = jeu.identite["id_client"]
    assert (ids == np.arange(1, N_CLIENTS + 1)).all()
    assert (jeu.identite["radical"] == ancien.clients["radical"]).all()
    assert (jeu.client["id_client"] == ids).all()


def test_produits_detenus_identiques_a_l_ancien_jeu(jeu, ancien):
    cp = jeu.client_produit
    for code, colonne in PRODUIT_COLONNE.items():
        detenteurs = cp["id_client"][cp["code_produit"] == code]
        attendus = np.flatnonzero(ancien.clients[colonne] == 1) + 1
        assert (np.sort(detenteurs) == attendus).all(), code
    assert set(np.unique(cp["code_produit"]).tolist()) == set(PRODUIT_CODES)


def test_cle_primaire_des_produits_et_pack_implique_compte_cheque(jeu):
    cp = jeu.client_produit
    paires = list(zip(cp["id_client"].tolist(), cp["code_produit"].tolist(), strict=True))
    assert len(paires) == len(set(paires))
    assert paires == sorted(paires)
    pack = set(cp["id_client"][cp["code_produit"] == "pack"].tolist())
    cheque = set(cp["id_client"][cp["code_produit"] == "cheque_115"].tolist())
    assert pack <= cheque


def test_date_de_souscription_entre_l_entree_en_relation_et_la_date_de_reference(jeu):
    cp, client = jeu.client_produit, jeu.client
    entree = client["date_entree_relation"][cp["id_client"] - 1]
    assert (cp["date_souscription"] >= entree).all()
    assert (cp["date_souscription"] <= REF_DATE).all()


def test_scores_identiques_a_l_ancien_jeu(jeu, ancien):
    cs = jeu.client_score
    assert (cs["date_calcul"] == REF_DATE).all()
    for code, colonne in SCORE_COLONNE.items():
        masque = cs["code_modele"] == code
        assert (cs["id_client"][masque] == np.arange(1, N_CLIENTS + 1)).all()
        assert np.array_equal(cs["valeur"][masque], ancien.clients[colonne]), code
    assert cs["valeur"].min() >= 0 and cs["valeur"].max() <= 1


def test_mouvements_douze_mois_premier_jour_du_mois(jeu, ancien):
    m, f = jeu.mouvement, ancien.flux
    jours = m["mois"].astype("datetime64[D]")
    assert (jours.astype("datetime64[M]").astype("datetime64[D]") == jours).all()
    assert str(jours.min()) == "2025-01-01" and str(jours.max()) == "2025-12-01"
    assert len(np.unique(jours)) == 12
    assert np.array_equal(m["debit_montant"], f["debit"])
    assert np.array_equal(m["credit_freq"], f["freq_credit"])
    assert (m["id_client"] == np.repeat(np.arange(1, N_CLIENTS + 1), N_MOIS)).all()


def test_indicateurs_repris_tels_que_fournis_q5_q4(jeu, ancien):
    c = ancien.clients
    for nom in ("top_client_actif", "top_csm", "top_engagement"):
        assert jeu.client[nom].dtype == bool
        assert np.array_equal(jeu.client[nom], c[nom] == 1), nom


def test_wilaya_du_client_differe_parfois_de_celle_de_l_agence_q3(jeu, ancien):
    index = {nom: i for i, nom in enumerate(WILAYAS, start=1)}
    agence = np.array([index[w] for w in ancien.clients["wilaya"].tolist()])
    code = jeu.client["code_wilaya"]
    part = float((code != agence).mean())
    attendu = PART_WILAYA_DIFFERENTE * (len(WILAYAS) - 1) / len(WILAYAS)
    assert abs(part - attendu) < 0.01  # « majoritairement oui » : environ 90 % identiques
    assert code.min() >= 1 and code.max() <= len(WILAYAS)
    # l'agence reste celle de l'ancien jeu, et sa wilaya propre reste cohérente
    assert (jeu.client["code_agence"] == ancien.clients["code_agence"]).all()
    wilaya_de_l_agence = dict(zip(AGENCE_CODES, AGENCE_WILAYAS, strict=True))
    assert all(
        wilaya_de_l_agence[a] == w
        for a, w in zip(
            jeu.client["code_agence"][:500].tolist(), ancien.clients["wilaya"][:500].tolist(),
            strict=True,
        )
    )  # fmt: skip


def test_references_valides(jeu):
    c = jeu.client
    assert c["id_categorie"].min() >= 1 and c["id_categorie"].max() <= 5
    assert c["id_segment"].min() >= 1 and c["id_segment"].max() <= 5
    assert set(c["code_agence"].tolist()) <= set(AGENCE_CODES)


def test_reproductibilite(ancien):
    assert normalise_hash(normaliser(ancien)) == normalise_hash(normaliser(ancien))
    assert normalise_hash(normaliser(ancien, 7)) != normalise_hash(normaliser(ancien))


def test_tables_dans_l_ordre_des_cles_etrangeres(jeu):
    assert list(jeu.tables()) == [
        "core.client_identite", "core.client", "core.client_produit", "core.client_score",
        "core.mouvement_mensuel",
    ]  # fmt: skip
