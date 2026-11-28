import hashlib
from dataclasses import replace

import pytest

from sga.audit.chain import (
    GENESIS,
    Entry,
    canonical_json,
    compute_hash,
    entry_hash,
    verify_chain,
)
from sga.audit.store import InMemoryAuditStore

FIELDS = ("prev_hash", "seq", "ts", "actor_sub", "actor_role", "event_type", "payload")
BASE = (GENESIS, 1, "2026-11-28T12:00:00.000000Z", "u-1", "Data_Scientist", "pdp_decision", "{}")


def make_store(n: int) -> InMemoryAuditStore:
    ticks = iter(range(1, 10_000))
    store = InMemoryAuditStore(clock=lambda: f"2026-11-28T12:00:{next(ticks) % 60:02d}.000000Z")
    for i in range(n):
        store.append(f"u-{i}", "Analyste_Marketing", "pdp_decision", {"i": i, "é": "—"})
    return store


def rehash(entry: Entry) -> Entry:
    return replace(entry, hash=entry_hash(entry))


def test_canonical_json_deterministe():
    a = canonical_json({"b": 1, "a": {"y": 2, "x": [1, 2]}, "é": "—"})
    assert a == '{"a":{"x":[1,2],"y":2},"b":1,"é":"—"}'
    assert canonical_json({"é": 1, "a": 2}) == canonical_json({"a": 2, "é": 1})


def test_formule_de_hash_documentee():
    # Champs préfixés par leur longueur en octets UTF-8, puis sha256.
    manual = "".join(f"{len(str(v).encode())}:{v}" for v in BASE)
    assert compute_hash(*BASE) == hashlib.sha256(manual.encode()).hexdigest()
    accents = (*BASE[:6], "é—")  # 'é—' = 2 caractères mais 5 octets
    assert compute_hash(*accents) == hashlib.sha256(
        ("".join(f"{len(str(v).encode())}:{v}" for v in accents)).encode()
    ).hexdigest()


@pytest.mark.parametrize("index", range(7))
def test_chaque_champ_est_couvert_par_le_hash(index):
    changed = list(BASE)
    changed[index] = "x" if isinstance(BASE[index], str) else 99
    assert compute_hash(*changed) != compute_hash(*BASE), FIELDS[index]


def test_prefixe_de_longueur_evite_les_ambiguites():
    a = compute_hash(GENESIS, 1, "t", "ab", "c", "e", "p")
    b = compute_hash(GENESIS, 1, "t", "a", "bc", "e", "p")
    assert a != b


def test_chaine_vide_valide():
    r = verify_chain([])
    assert r.ok and r.entries == 0 and r.head == GENESIS
    assert verify_chain([], expect_head=GENESIS).ok


def test_chaine_intacte():
    entries = list(make_store(5).entries())
    r = verify_chain(entries)
    assert r.ok and r.entries == 5 and r.head == entries[-1].hash
    assert [e.seq for e in entries] == [1, 2, 3, 4, 5]
    assert entries[0].prev_hash == GENESIS
    assert all(entries[i].prev_hash == entries[i - 1].hash for i in range(1, 5))
    assert verify_chain(entries, expect_head=r.head).ok


def test_payload_modifie():
    entries = list(make_store(5).entries())
    entries[2] = replace(entries[2], payload='{"i":99}')
    r = verify_chain(entries)
    assert (r.ok, r.error, r.broken_seq) == (False, "hash_mismatch", 3)


def test_hash_modifie():
    entries = list(make_store(5).entries())
    entries[1] = replace(entries[1], hash="f" * 64)
    r = verify_chain(entries)
    assert (r.ok, r.error, r.broken_seq) == (False, "hash_mismatch", 2)


def test_entree_supprimee_au_milieu():
    entries = list(make_store(5).entries())
    del entries[2]
    r = verify_chain(entries)
    assert not r.ok and r.error.startswith("seq_gap") and r.broken_seq == 4


def test_entrees_reordonnees():
    entries = list(make_store(5).entries())
    entries[1], entries[2] = entries[2], entries[1]
    r = verify_chain(entries)
    assert not r.ok and r.error.startswith("seq_gap") and r.broken_seq == 3


def test_premiere_entree_non_rattachee_au_genesis():
    entries = list(make_store(3).entries())
    entries[0] = rehash(replace(entries[0], prev_hash="a" * 64))
    r = verify_chain(entries)
    assert (r.ok, r.error, r.broken_seq) == (False, "prev_hash_mismatch", 1)


def test_entree_modifiee_et_rehashee_casse_la_suivante():
    entries = list(make_store(5).entries())
    entries[2] = rehash(replace(entries[2], payload='{"i":99}'))
    r = verify_chain(entries)
    assert (r.ok, r.error, r.broken_seq) == (False, "prev_hash_mismatch", 4)


def test_derniere_entree_modifiee_et_rehashee_detectee_par_la_tete():
    store = make_store(5)
    head = verify_chain(store.entries()).head
    entries = list(store.entries())
    entries[-1] = rehash(replace(entries[-1], payload='{"i":99}'))
    assert verify_chain(entries).ok  # cohérente en interne...
    r = verify_chain(entries, expect_head=head)
    assert (r.ok, r.error) == (False, "head_mismatch")  # ...mais plus la tête connue


def test_troncature_de_la_queue_detectee_par_la_tete():
    store = make_store(5)
    head = verify_chain(store.entries()).head
    truncated = list(store.entries())[:3]
    assert verify_chain(truncated).ok
    assert verify_chain(truncated, expect_head=head).error == "head_mismatch"


def test_reecriture_complete_detectee_par_la_tete():
    head = verify_chain(make_store(4).entries()).head
    other = InMemoryAuditStore(clock=lambda: "2026-01-01T00:00:00.000000Z")
    for i in range(4):
        other.append("pirate", "Data_Engineer", "pdp_decision", {"i": i})
    assert verify_chain(other.entries()).ok
    assert verify_chain(other.entries(), expect_head=head).error == "head_mismatch"
