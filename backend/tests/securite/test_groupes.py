"""Code pur de l'anti-inférence (bitsets, règle de différence) : 100 % des branches."""

import dataclasses

import pytest

from sga.securite.groupes import (
    StoredGroup,
    find_conflict,
    make_group,
    to_bitset,
)

K = 15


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


def test_groupe_est_un_modele_immuable():
    with pytest.raises(dataclasses.FrozenInstanceError):
        grp(0, 3).size = 99  # type: ignore[misc]
