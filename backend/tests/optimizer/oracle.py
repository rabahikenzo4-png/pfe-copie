"""Oracle d'énumération exhaustive : optimum exact, recalculé sans réutiliser l'optimiseur.

Utilité et exposition sont recalculées en Python simple depuis les définitions de l'ADR 0008 ;
la politique est consultée via `decide_fast` (colonne par colonne).
"""

from itertools import combinations

from sga.pdp import DEFAULT_CATALOG, DEFAULT_POLICY, Access, DecisionRequest, decide_fast
from sga.pdp.model import Access as A

from ..pdp.helpers import NOW, ident

WEIGHT = {1: 1.0, 2: 2.0, 3: 4.0}
ORDER = {name: i for i, name in enumerate(DEFAULT_CATALOG)}


def exposure_weight(role, column):
    rank = DEFAULT_CATALOG[column].rank
    mode = DEFAULT_POLICY.mode(role, column)
    if mode in (A.MASKED, A.HASHED, A.AGGREGATE_ONLY):
        rank = max(1, rank - 1)
    return WEIGHT[rank]


def permitted(question):
    candidates = sorted({c for n in question.needs for c in n.alternatives}, key=ORDER.get)
    decision = decide_fast(
        DecisionRequest(
            ident(question.role), tuple(candidates), question.aggregated, question.cohort, NOW,
            inference_ok=True,
        )
    )
    return [c.column for c in decision.columns if c.access is not Access.DENIED]


def utility(question, chosen):
    total = 0.0
    for need in question.needs:
        total += need.importance * max(
            (q for c, q in need.alternatives.items() if c in chosen), default=0.0
        )
    return total


def optimum(question):
    """Retourne (colonnes, utilité, exposition) de l'optimum lexicographique exact."""
    allowed = permitted(question)
    best_key, best = None, None
    for size in range(len(allowed) + 1):
        for subset in combinations(allowed, size):
            chosen = set(subset)
            u = round(utility(question, chosen), 9)
            e = round(sum(exposure_weight(question.role, c) for c in subset), 9)
            key = (-u, e, len(subset), tuple(ORDER[c] for c in subset))
            if best_key is None or key < best_key:
                best_key, best = key, (frozenset(subset), u, e)
    return best
