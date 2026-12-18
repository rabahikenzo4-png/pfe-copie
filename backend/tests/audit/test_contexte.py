"""Le mode du LLM est inscrit dans chaque entrée du journal d'audit (P5)."""

import json

import pytest

from sga.audit.chain import verify_chain
from sga.audit.contexte import AuditAvecContexte
from sga.audit.store import InMemoryAuditStore


def test_chaque_entree_porte_le_mode_et_la_chaine_reste_valide():
    magasin = InMemoryAuditStore()
    audit = AuditAvecContexte(magasin, llm_mode="remote")
    audit.append("u1", "DIR", "evenement_a", {"x": 1})
    audit.append("u2", "AUD", "evenement_b", {})
    charges = [json.loads(e.payload) for e in audit.entries()]
    assert charges == [{"x": 1, "llm_mode": "remote"}, {"llm_mode": "remote"}]
    assert verify_chain(audit.entries()).ok


def test_un_champ_reserve_n_est_jamais_ecrase_en_silence():
    audit = AuditAvecContexte(InMemoryAuditStore(), llm_mode="mock")
    with pytest.raises(ValueError, match="llm_mode"):
        audit.append("u1", "DIR", "e", {"llm_mode": "autre"})
    assert list(audit.entries()) == []
