"""Admission anti-inférence : vérification et enregistrement atomiques (D5)."""

import threading
from datetime import UTC, datetime, timedelta

import pytest

from sga.securite.admission import GardeInference, HistoriqueMemoire
from sga.securite.groupes import DIFFERENCE, OK, UNAVAILABLE, make_group

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
K = 15


class Source:
    """Source de groupes scriptée : `groups_sql` est la clé du scénario."""

    def __init__(self, scenarios, barriere=None):
        self.scenarios, self.barriere = scenarios, barriere

    def groups(self, groups_sql):
        if self.barriere is not None:
            self.barriere.wait(5)  # les deux requêtes ont leurs groupes avant l'admission
        valeur = self.scenarios[groups_sql]
        if isinstance(valeur, Exception):
            raise valeur
        return [make_group(r) for r in valeur]


def garde(scenarios, historique=None, **kw):
    h = historique or HistoriqueMemoire()
    return GardeInference(Source(scenarios), h, k=K, **kw), h


GROUPE = list(range(20))
VOISIN = [*range(20), 20]  # 1 client de plus : |A Δ B| = 1 < 15
DISJOINT = list(range(100, 140))


def test_premiere_requete_admise_et_enregistree():
    g, h = garde({"a": [GROUPE]})
    v = g.admettre("u1", "a", 1, T0)
    assert (v.ok, v.reason, len(v.groups)) == (True, OK, 1)
    with h.transaction("u1") as tx:
        assert [(s.size, s.audit_seq) for s in tx.lus(T0 - timedelta(days=1))] == [(20, 1)]


def test_attaque_par_difference_refusee_et_non_enregistree():
    g, h = garde({"a": [GROUPE], "b": [VOISIN]})
    assert g.admettre("u1", "a", 1, T0).ok
    v = g.admettre("u1", "b", 2, T0)
    assert (v.ok, v.reason) == (False, DIFFERENCE)
    assert (v.conflict.diff, v.conflict.with_audit_seq) == (1, 1)
    with h.transaction("u1") as tx:
        assert len(tx.lus(T0 - timedelta(days=1))) == 1  # la requête refusée n'a rien écrit


@pytest.mark.parametrize(
    "autre, attendu",
    [
        (GROUPE, True),  # identique : écart nul
        (DISJOINT, True),  # disjoint et très différent
        ([*range(20), *range(20, 34)], False),  # écart 14 < 15
        ([*range(20), *range(20, 35)], True),  # écart 15 : exactement k, autorisé
    ],
)
def test_frontiere_de_k(autre, attendu):
    g, _ = garde({"a": [GROUPE], "b": [autre]})
    g.admettre("u1", "a", 1, T0)
    assert g.admettre("u1", "b", 2, T0).ok is attendu


def test_les_utilisateurs_sont_independants():
    g, _ = garde({"a": [GROUPE], "b": [VOISIN]})
    assert g.admettre("u1", "a", 1, T0).ok
    assert g.admettre("u2", "b", 2, T0).ok


def test_un_groupe_hors_retention_n_est_plus_compare():
    g, _ = garde({"a": [GROUPE], "b": [VOISIN]}, retention=timedelta(days=90))
    g.admettre("u1", "a", 1, T0)
    assert g.admettre("u1", "b", 2, T0 + timedelta(days=91)).ok


def test_requete_sans_groupe_admise_sans_ecriture():
    g, h = garde({"a": []})
    assert g.admettre("u1", "a", 1, T0).ok
    with h.transaction("u1") as tx:
        assert tx.lus(T0 - timedelta(days=1)) == []


def test_panne_de_la_source_refuse_sans_rien_ecrire():
    g, h = garde({"a": RuntimeError("base arrêtée")})
    v = g.admettre("u1", "a", 1, T0)
    assert (v.ok, v.reason) == (False, UNAVAILABLE)


def test_panne_pendant_l_ecriture_n_enregistre_rien():
    class Casse(HistoriqueMemoire):
        def transaction(self, sub):
            ctx = super().transaction(sub)

            class Tx:
                def __enter__(self_):
                    tx = ctx.__enter__()
                    self_.tx = tx
                    return self_

                def __exit__(self_, *exc):
                    return ctx.__exit__(*exc)

                def lus(self_, depuis):
                    return self_.tx.lus(depuis)

                def enregistrer(self_, audit_seq, at, groups):
                    self_.tx.enregistrer(audit_seq, at, groups)
                    raise OSError("disque plein")

            return Tx()

    g, h = garde({"a": [GROUPE]}, historique=Casse())
    v = g.admettre("u1", "a", 1, T0)
    assert (v.ok, v.reason) == (False, UNAVAILABLE)
    with HistoriqueMemoire.transaction(h, "u1") as tx:
        assert tx.lus(T0 - timedelta(days=1)) == []  # rien d'enregistré : transaction annulée


def test_purge_supprime_les_anciens_groupes():
    g, h = garde({"a": [GROUPE], "b": [DISJOINT]})
    g.admettre("u1", "a", 1, T0)
    g.admettre("u1", "b", 2, T0 + timedelta(days=60))
    assert g.purger(T0 + timedelta(days=100)) == 1  # le premier a 100 jours, le second 40
    assert g.purger(T0 + timedelta(days=100)) == 0


def test_deux_requetes_simultanees_formant_une_attaque_une_seule_passe():
    """Le défaut D5 : sans verrou, chacune passait avant que l'autre ne soit enregistrée."""
    barriere = threading.Barrier(2)
    h = HistoriqueMemoire()
    g = GardeInference(Source({"a": [GROUPE], "b": [VOISIN]}, barriere), h, k=K)
    verdicts: dict[str, object] = {}

    def lancer(nom, seq):
        verdicts[nom] = g.admettre("u1", nom, seq, T0)

    fils = [threading.Thread(target=lancer, args=(n, i)) for i, n in enumerate("ab", 1)]
    for f in fils:
        f.start()
    for f in fils:
        f.join(10)
    assert sorted(v.ok for v in verdicts.values()) == [False, True]
    assert {v.reason for v in verdicts.values()} == {OK, DIFFERENCE}


def test_les_parametres_lies_sont_transmis_a_la_source_sans_toucher_au_texte():
    recus = []

    class SourceAvecParametres:
        def groups(self, groups_sql, params=None):
            recus.append((groups_sql, params))
            return [make_group(GROUPE)]

    g = GardeInference(SourceAvecParametres(), HistoriqueMemoire(), k=K)
    assert g.admettre("u1", "SELECT ... %(p0)s", 1, T0, {"p0": 15}).ok
    assert g.admettre("u2", "SELECT 1", 2, T0).ok  # sans paramètres : appel à un seul argument
    assert recus == [("SELECT ... %(p0)s", {"p0": 15}), ("SELECT 1", None)]
