"""Compilateur SQL (P6.4) exécuté sur PostgreSQL : résultats contre un oracle indépendant (la vue
`copilot.client_360`), droits des deux rôles, k-anonymat, dernier calcul, anti-inférence."""

from datetime import UTC, datetime

import pytest

from sga.pdp.acces import Moteur, Principal, charger_matrice
from sga.policy.catalogue import charger_catalogue
from sga.semantique.compilateur import compiler
from sga.semantique.contexte import calculer_contexte
from sga.semantique.controle import controler
from sga.semantique.modele import charger_modele
from sga.semantique.validation import valider

from .conftest import N

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def modele():
    return charger_modele()


@pytest.fixture(scope="module")
def contexte_dir(modele):
    cat = charger_catalogue()
    moteur = Moteur(charger_matrice(catalogue=cat), cat)
    return calculer_contexte(modele, moteur, Principal("u-dir-01", "DIR", "DIR_RETAIL"), NOW)


def compiler_dir(contexte_dir, modele, k=5, **req):
    c = compiler(valider({"outil": "donnees", **req}, contexte_dir, modele), modele, k)
    controler(c, modele, k)  # tout SQL exécuté dans ces tests a passé la seconde barrière
    return c


def executer(pg, role, sql, params):
    pg.rollback()
    try:
        pg.execute(f"SET ROLE {role}")
        return pg.execute(sql, params).fetchall()
    finally:
        pg.rollback()


def oracle(pg, sql, params=None):
    pg.rollback()
    return pg.execute(sql, params).fetchall()


def proches(a, b):
    return all(
        (x == y) or (x is not None and y is not None and abs(float(x) - float(y)) < 1e-9)
        for x, y in zip(a, b, strict=True)
    )


def comparer(obtenu, attendu):
    assert len(obtenu) == len(attendu) > 0
    for ligne, ref in zip(sorted(obtenu, key=str), sorted(attendu, key=str), strict=True):
        assert proches(ligne, ref), (ligne, ref)


# --- résultats : le compilateur et la vue donnent les mêmes chiffres ------------------------
def test_effectifs_par_segment_et_wilaya(pg, modele, contexte_dir):
    c = compiler_dir(
        contexte_dir, modele,
        indicateurs=[{"nom": "nb_clients"}], dimensions=["segment", "wilaya"],
    )  # fmt: skip
    obtenu = executer(pg, "sga_app_reader", c.sql, c.params)
    attendu = oracle(
        pg,
        "SELECT segment, wilaya, count(*), count(*), count(*) FROM copilot.client_360 "
        "GROUP BY segment, wilaya HAVING count(*) >= 5",
    )
    comparer([(s, w, nb, n) for s, w, nb, n in obtenu], [(s, w, a, a) for s, w, a, _, _ in attendu])


def test_taux_de_detention_avec_filtre_sur_le_score(pg, modele, contexte_dir):
    c = compiler_dir(
        contexte_dir, modele,
        indicateurs=[{"nom": "taux_detention", "produit": "epargne"}], dimensions=["segment"],
        filtres=[{"champ": "score_attrition", "op": ">", "valeur": 0.3}],
    )  # fmt: skip
    obtenu = executer(pg, "sga_app_reader", c.sql, c.params)
    attendu = oracle(
        pg,
        "SELECT segment, avg(CASE WHEN top_epargne THEN 1.0 ELSE 0.0 END), count(*) "
        "FROM copilot.client_360 WHERE score_attrition > 0.3 GROUP BY segment HAVING count(*) >= 5",
    )
    comparer(obtenu, attendu)


def test_moyennes_de_scores_et_de_flux(pg, modele, contexte_dir):
    c = compiler_dir(
        contexte_dir, modele,
        indicateurs=[{"nom": "score_appetence_moyen", "produit": "ppi"}, {"nom": "nb_clients"}],
        dimensions=["categorie_client"],
        filtres=[{"champ": "detient_carte", "op": "=", "valeur": True}],
    )  # fmt: skip
    obtenu = executer(pg, "sga_app_reader", c.sql, c.params)
    attendu = oracle(
        pg,
        "SELECT categorie_client, avg(score_appetence_ppi), count(*), count(*) "
        "FROM copilot.client_360 WHERE top_carte GROUP BY categorie_client HAVING count(*) >= 5",
    )
    comparer(obtenu, attendu)


def test_mouvements_par_mois_sur_les_douze_mois(pg, modele, contexte_dir):
    c = compiler_dir(
        contexte_dir, modele,
        indicateurs=[{"nom": "debit_moyen"}, {"nom": "nb_clients"}], dimensions=["mois"], k=5,
    )  # fmt: skip
    obtenu = executer(pg, "sga_app_reader", c.sql, c.params)
    assert len(obtenu) == 12 and all(ligne[2] == N for ligne in obtenu)
    attendu = oracle(
        pg,
        "SELECT to_char(mois, 'YYYY-MM'), avg(debit_montant), count(DISTINCT id_client), "
        "count(DISTINCT id_client) FROM core.mouvement_mensuel GROUP BY mois",
    )
    comparer(obtenu, attendu)


def test_tranche_d_age_et_filtre_dans_une_liste(pg, modele, contexte_dir):
    segments = [
        s for (s,) in oracle(pg, "SELECT DISTINCT segment FROM copilot.client_360 ORDER BY 1")
    ]
    choisis = segments[:2]
    assert len(choisis) == 2
    c = compiler_dir(
        contexte_dir, modele,
        indicateurs=[{"nom": "nb_clients"}], dimensions=["tranche_age"],
        filtres=[{"champ": "segment", "op": "dans", "valeur": choisis}],
    )  # fmt: skip
    obtenu = executer(pg, "sga_app_reader", c.sql, c.params)
    attendu = oracle(
        pg,
        "SELECT tranche_age, count(*), count(*) FROM copilot.client_360 "
        "WHERE segment = ANY(%s) GROUP BY tranche_age HAVING count(*) >= 5",
        (choisis,),
    )
    comparer(obtenu, attendu)


# --- k-anonymat, masques, anti-inférence ------------------------------------------------------
def test_having_masque_les_petits_groupes_et_masques_les_compte(pg, modele, contexte_dir):
    req = {"indicateurs": [{"nom": "nb_clients"}], "dimensions": ["wilaya"], "limite": 100}
    c = compiler_dir(contexte_dir, modele, k=15, **req)
    obtenu = executer(pg, "sga_app_reader", c.sql, c.params)
    (masques,) = executer(pg, "sga_app_reader", c.masques_sql, c.params)[0]
    total = oracle(pg, "SELECT count(DISTINCT wilaya) FROM copilot.client_360")[0][0]
    assert all(ligne[-1] >= 15 for ligne in obtenu)
    assert masques > 0 and len(obtenu) + masques == total
    # avec k = 1 plus rien n'est masqué
    c1 = compiler_dir(contexte_dir, modele, k=1, **req)
    assert len(executer(pg, "sga_app_reader", c1.sql, c1.params)) == total
    assert executer(pg, "sga_app_reader", c1.masques_sql, c1.params)[0][0] == 0


def test_groupes_sql_donne_les_rangs_des_clients_de_chaque_groupe(pg, modele, contexte_dir):
    c = compiler_dir(
        contexte_dir, modele, indicateurs=[{"nom": "nb_clients"}], dimensions=["segment"]
    )  # fmt: skip
    resultat = executer(pg, "sga_app_reader", c.sql, c.params)
    groupes = executer(pg, "sga_inference", c.groupes_sql, c.params)
    assert sorted(len(g[0]) for g in groupes) == sorted(ligne[-1] for ligne in resultat)
    tous = [i for g in groupes for i in g[0]]
    assert len(tous) == len(set(tous))  # un client appartient à un seul groupe d'un axe unique


def test_le_role_d_inference_n_a_pas_acces_au_radical(pg):
    from .test_normalise_pg import refuse

    refuse(pg, "sga_inference", "SELECT * FROM core.client_identite")


# --- dernier calcul de score ------------------------------------------------------------------
def test_seul_le_dernier_calcul_de_score_compte(pg, modele, contexte_dir):
    c = compiler_dir(
        contexte_dir, modele,
        indicateurs=[{"nom": "score_attrition_moyen"}, {"nom": "nb_clients"}],
        dimensions=["segment"], k=1,
    )  # fmt: skip
    avant = executer(pg, "sga_app_reader", c.sql, c.params)
    pg.rollback()
    try:
        # un calcul plus récent à 0,9 pour tous les clients : la moyenne doit devenir 0,9
        pg.execute(
            "INSERT INTO core.client_score (id_client, code_modele, date_calcul, valeur) "
            "SELECT id_client, 'attrition', date '2999-01-01', 0.9 FROM core.client"
        )
        apres = pg.execute(c.sql, c.params).fetchall()
        # un calcul ANCIEN ne doit rien changer
        pg.execute("DELETE FROM core.client_score WHERE date_calcul = date '2999-01-01'")
        pg.execute(
            "INSERT INTO core.client_score (id_client, code_modele, date_calcul, valeur) "
            "SELECT id_client, 'attrition', date '1999-01-01', 0.9 FROM core.client"
        )
        ancien = pg.execute(c.sql, c.params).fetchall()
    finally:
        pg.rollback()
    assert all(abs(float(ligne[1]) - 0.9) < 1e-9 for ligne in apres)
    comparer(ancien, avant)
