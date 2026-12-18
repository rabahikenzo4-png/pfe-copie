"""Cœur pur du détecteur d'attaques par différence (ADR 0010) : 100 % des branches."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from sga.tools.inference import (
    DEFAULT_RETENTION,
    DIFFERENCE,
    OK,
    UNAVAILABLE,
    Group,
    InferenceDetector,
    StoredGroup,
    find_conflict,
    make_group,
    to_bitset,
)

K = 15
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
USER = SimpleNamespace(sub="u-1")
GUARDED = SimpleNamespace(groups_sql="SELECT 1")


def grp(start, n):
    """Groupe de `n` clients de rangs consécutifs à partir de `start`."""
    return make_group(range(start, start + n))


def stored(group, seq=1):
    return StoredGroup(group.bits, group.size, seq)


# --- bitsets -----------------------------------------------------------------------------------
def test_bitset_positions_et_taille():
    assert to_bitset([0, 3, 9]) == 0b1000001001
    assert to_bitset([]) == 0
    group = make_group([5, 5, 7, 100])  # doublons ignorés, rang > 64 géré
    assert group.size == 3 and group.bits == (1 << 5) | (1 << 7) | (1 << 100)


def test_rang_negatif_refuse():
    with pytest.raises(ValueError, match="négatif"):
        to_bitset([1, -1])


# --- règle 0 < |A Δ B| < k -----------------------------------------------------------------------
def test_attaque_premium_puis_premium_avec_carte_bloquee():
    old = grp(0, 20)  # « Premium » : 20 clients
    new = grp(0, 11)  # « Premium avec carte » : 11 clients, sous-ensemble ; la soustraction = 9
    conflict = find_conflict([new], [stored(old, seq=7)], K)
    assert conflict is not None
    assert (conflict.diff, conflict.with_audit_seq) == (9, 7)
    assert (conflict.new_size, conflict.old_size) == (11, 20)


@pytest.mark.parametrize("extra", [1, 14])
def test_difference_de_1_a_14_bloquee(extra):
    assert find_conflict([grp(0, 20 + extra)], [stored(grp(0, 20))], K).diff == extra


def test_difference_de_15_autorisee():
    assert find_conflict([grp(0, 35)], [stored(grp(0, 20))], K) is None


def test_groupes_identiques_ou_disjoints_autorises():
    assert find_conflict([grp(0, 20)], [stored(grp(0, 20))], K) is None  # |Δ| = 0
    assert find_conflict([grp(100, 20)], [stored(grp(0, 20))], K) is None  # |Δ| = 40


def test_chevauchement_partiel_proche_bloque():
    # 20 clients chacun, 5 d'écart de part et d'autre : |Δ| = 10 < 15
    assert find_conflict([grp(5, 20)], [stored(grp(0, 20))], K).diff == 10


def test_ecart_de_tailles_ecarte_sans_calcul_mais_sans_faux_negatif():
    # tailles 20 et 40 : écart >= k, |Δ| >= 20 : jamais de conflit
    assert find_conflict([grp(0, 20)], [stored(grp(0, 40))], K) is None


def test_conflit_trouve_parmi_plusieurs_groupes_et_historique_vide():
    history = [stored(grp(1000, 20), 1), stored(grp(2000, 20), 2), stored(grp(0, 25), 3)]
    new = [grp(5000, 20), grp(0, 20)]  # le 2e groupe diffère de 5 du groupe de la requête 3
    assert find_conflict(new, history, K).with_audit_seq == 3
    assert find_conflict(new, [], K) is None
    assert find_conflict([], history, K) is None


# --- détecteur : fail-closed, libération ------------------------------------------------------
class FakeSource:
    def __init__(self, groups=(), error=None):
        self.groups_, self.error, self.sql = list(groups), error, []

    def groups(self, groups_sql):
        self.sql.append(groups_sql)
        if self.error:
            raise self.error
        return self.groups_


class FakeHistory:
    def __init__(self, past=(), read_error=None, write_error=None):
        self.past, self.read_error, self.write_error = list(past), read_error, write_error
        self.reads, self.writes = [], []

    def released(self, sub, since):
        self.reads.append((sub, since))
        if self.read_error:
            raise self.read_error
        return self.past

    def release(self, sub, audit_seq, at, groups):
        if self.write_error:
            raise self.write_error
        self.writes.append((sub, audit_seq, at, tuple(groups)))


def detector(source, history):
    return InferenceDetector(source, history, k=K)


def test_requete_libre_sans_historique():
    source, history = FakeSource([grp(0, 20)]), FakeHistory()
    verdict = detector(source, history).check(USER, GUARDED, NOW)
    assert (verdict.ok, verdict.reason, verdict.conflict) == (True, OK, None)
    assert verdict.groups == (grp(0, 20),) and source.sql == ["SELECT 1"]
    assert history.reads == [("u-1", NOW - DEFAULT_RETENTION)]  # rétention de 90 jours


def test_requete_bloquee_en_cas_de_difference():
    history = FakeHistory([stored(grp(0, 20), 4)])
    verdict = detector(FakeSource([grp(0, 11)]), history).check(USER, GUARDED, NOW)
    assert (verdict.ok, verdict.reason) == (False, DIFFERENCE)
    assert verdict.conflict.diff == 9 and verdict.groups == (grp(0, 11),)


@pytest.mark.parametrize(
    ("source", "history"),
    [
        (FakeSource(error=RuntimeError("postgres")), FakeHistory()),
        (FakeSource([grp(0, 20)]), FakeHistory(read_error=RuntimeError("neo4j"))),
    ],
    ids=["postgres_indisponible", "neo4j_indisponible"],
)
def test_toute_panne_ferme_l_acces(source, history):
    verdict = detector(source, history).check(USER, GUARDED, NOW)
    assert (verdict.ok, verdict.reason, verdict.groups) == (False, UNAVAILABLE, ())


def test_liberation_enregistre_les_groupes_de_la_requete():
    history = FakeHistory()
    det = detector(FakeSource([grp(0, 20)]), history)
    verdict = det.check(USER, GUARDED, NOW)
    det.release(USER, 12, verdict, NOW)
    assert history.writes == [("u-1", 12, NOW, (grp(0, 20),))]


def test_une_requete_refusee_n_entre_jamais_dans_l_historique():
    history = FakeHistory([stored(grp(0, 20))])
    det = detector(FakeSource([grp(0, 11)]), history)
    verdict = det.check(USER, GUARDED, NOW)
    with pytest.raises(ValueError, match="libérée"):
        det.release(USER, 13, verdict, NOW)
    assert history.writes == []


def test_echec_d_ecriture_se_propage():
    det = detector(FakeSource([grp(0, 20)]), FakeHistory(write_error=RuntimeError("neo4j")))
    verdict = det.check(USER, GUARDED, NOW)
    with pytest.raises(RuntimeError, match="neo4j"):
        det.release(USER, 14, verdict, NOW)


def test_retention_configurable():
    history = FakeHistory()
    InferenceDetector(FakeSource([grp(0, 20)]), history, k=K, retention=timedelta(days=1)).check(
        USER, GUARDED, NOW
    )
    assert history.reads[0][1] == NOW - timedelta(days=1)


def test_groupe_est_un_modele_immuable():
    with pytest.raises(AttributeError):
        Group(1, 1).bits = 2  # type: ignore[misc]
