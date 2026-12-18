"""PDP - Policy Decision Point (RBAC/ABAC/MLS/SoD/UCON/k-anonymat, Z3).

Règle non négociable : ce module n'importe JAMAIS de LLM (voir ADR 0002).

- `decide` : décision finale (moteur Z3) pour une requête utilisateur.
- `decide_fast` : même politique en Python pur, pour l'optimiseur (Phase 5).
Les deux moteurs sont prouvés équivalents par un test exhaustif.
"""

from sga.pdp.engine import decide_python as decide_fast
from sga.pdp.model import (
    Access,
    ColumnDecision,
    Compartment,
    Decision,
    DecisionRequest,
    Verdict,
)
from sga.pdp.policy import DEFAULT_CATALOG, DEFAULT_POLICY, Policy
from sga.pdp.visibility import DocScope, document_scope
from sga.pdp.z3_engine import decide_z3 as decide
from sga.pdp.z3_engine import verify_invariants

__all__ = [
    "DEFAULT_CATALOG",
    "DEFAULT_POLICY",
    "Access",
    "ColumnDecision",
    "Compartment",
    "Decision",
    "DecisionRequest",
    "DocScope",
    "Policy",
    "Verdict",
    "decide",
    "decide_fast",
    "document_scope",
    "verify_invariants",
]
