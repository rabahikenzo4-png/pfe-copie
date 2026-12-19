"""Anti-inférence transactionnelle sur PostgreSQL (P4, ADR 0016) : même contrat que la mémoire,
concurrence réelle entre deux connexions, rangs stables, droits minimaux, pool."""

import threading
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from sga.connexions import connexion, pool
from sga.securite.admission import GardeInference, HistoriqueMemoire
from sga.securite.groupes import DIFFERENCE, OK, UNAVAILABLE, make_group
from sga.securite.historique_pg import (
    HistoriquePg,
    SourceGroupesPg,
    bits_vers_octets,
    octets_vers_bits,
)

pytestmark = pytest.mark.integration

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
K = 15
GROUPE = list(range(20))
VOISIN = [*range(20), 20]


class Source:
    def __init__(self, scenarios, barriere=None):
        self.scenarios, self.barriere = scenarios, barriere

    def groups(self, groups_sql):
        if self.barriere is not None:
            self.barriere.wait(10)
        return [make_group(r) for r in self.scenarios[groups_sql]]


@pytest.fixture(params=["memoire", "pg"])
def historique(request, make_db):
    if request.param == "memoire":
        return HistoriqueMemoire()
    return HistoriquePg(make_db(False), role="sga_inference")


def test_contrat_admission_refus_et_isolation(historique):
    g = GardeInference(Source({"a": [GROUPE], "b": [VOISIN]}), historique, k=K)
    assert g.admettre("u1", "a", 1, T0).reason == OK
    v = g.admettre("u1", "b", 2, T0)
    assert (v.reason, v.conflict.diff, v.conflict.with_audit_seq) == (DIFFERENCE, 1, 1)
    assert g.admettre("u2", "b", 3, T0).ok  # un autre utilisateur
    with historique.transaction("u1") as tx:
        assert [s.audit_seq for s in tx.lus(T0 - timedelta(days=1))] == [1]


def test_contrat_purge(historique):
    g = GardeInference(Source({"a": [GROUPE]}), historique, k=K)
    g.admettre("u1", "a", 1, T0)
    assert g.purger(T0 + timedelta(days=89)) == 0
    assert g.purger(T0 + timedelta(days=91)) == 1


def test_bitset_aller_retour():
    for bits in (1, 255, 256, (1 << 300) - 1, 1 << 5000):
        assert octets_vers_bits(bits_vers_octets(bits)) == bits


def test_deux_requetes_simultanees_une_seule_passe_sur_pg(make_db):
    dsn = make_db(False)
    for essai in range(5):  # même scénario plusieurs fois : une course est rarement reproductible
        sub = f"u-course-{essai}"
        g = GardeInference(
            Source({"a": [GROUPE], "b": [VOISIN]}, threading.Barrier(2)),
            HistoriquePg(dsn, role="sga_inference"),
            k=K,
        )
        verdicts = {}

        def lancer(nom, seq, g=g, sub=sub, verdicts=verdicts):
            verdicts[nom] = g.admettre(sub, nom, seq, T0)

        fils = [threading.Thread(target=lancer, args=(n, i)) for i, n in enumerate("ab", 1)]
        for f in fils:
            f.start()
        for f in fils:
            f.join(20)
        assert sorted(v.reason for v in verdicts.values()) == sorted([OK, DIFFERENCE]), verdicts


def test_verrou_tenu_par_une_autre_transaction_refuse_sans_ecrire(make_db):
    dsn = make_db(False)
    h = HistoriquePg(dsn, delai_verrou_ms=200, role="sga_inference")
    g = GardeInference(Source({"a": [GROUPE]}), h, k=K)
    with psycopg.connect(dsn) as autre:  # transaction concurrente du même utilisateur
        autre.execute("SELECT pg_advisory_xact_lock(hashtext('u1'))")
        v = g.admettre("u1", "a", 1, T0)
        assert (v.ok, v.reason) == (False, UNAVAILABLE)
    assert g.admettre("u1", "a", 2, T0).ok  # verrou relâché
    with h.transaction("u1") as tx:
        assert [s.audit_seq for s in tx.lus(T0 - timedelta(days=1))] == [2]  # rien du premier


def test_base_injoignable_refuse(make_db):
    dsn = make_db(False)
    g = GardeInference(Source({"a": [GROUPE]}), HistoriquePg(dsn + " port=1"), k=K)
    assert g.admettre("u1", "a", 1, T0).reason == UNAVAILABLE


def test_droits_minimaux_de_sga_inference(make_db):
    dsn = make_db(False)
    with connexion(dsn) as c, c.transaction():
        c.execute("SET LOCAL ROLE sga_inference")
        c.execute("SELECT count(*) FROM securite.groupe_publie")
        for interdit in (
            "UPDATE securite.groupe_publie SET taille = 1",
            "INSERT INTO securite.client_index VALUES (1, 1)",
            "SELECT securite.rafraichir_client_index()",
            "SELECT * FROM iam.utilisateurs",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute(interdit)


def test_rangs_denses_stables_et_idempotents(pg_data_dsn):
    with connexion(pg_data_dsn) as c:
        n_clients = c.execute("SELECT count(*) FROM core.client").fetchone()[0]
        n, haut, distincts = c.execute(
            "SELECT count(*), max(idx), count(DISTINCT idx) FROM securite.client_index"
        ).fetchone()
        assert (n, haut, distincts) == (n_clients, n_clients - 1, n_clients)
        assert c.execute("SELECT securite.rafraichir_client_index()").fetchone()[0] == 0


def test_source_de_groupes_lit_les_rangs_sous_le_role(pg_data_dsn):
    sql = (
        "SELECT array_agg(i.idx ORDER BY i.idx) FROM securite.client_index i "
        "JOIN copilot.client_360 c USING (id_client) GROUP BY i.idx / 100"
    )
    groupes = SourceGroupesPg(pg_data_dsn, role="sga_inference").groups(sql)
    assert sorted(g.size for g in groupes) == [100, 100, 100]  # 300 clients synthétiques
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        SourceGroupesPg(pg_data_dsn).groups("INSERT INTO securite.client_index VALUES (-1, -1)")


def test_le_pool_est_partage_par_dsn_et_borne(pg_data_dsn):
    assert pool(pg_data_dsn) is pool(pg_data_dsn)
    assert pool(pg_data_dsn).max_size == 5
