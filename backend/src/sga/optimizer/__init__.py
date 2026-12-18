"""Optimiseur NSGA-II (pymoo) : sous-ensemble minimal des 39 variables.

Règle non négociable : ce module n'importe JAMAIS de LLM (voir ADR 0002 et 0008).
"""

from sga.optimizer.model import (
    Need,
    OptimizationRequest,
    OptimizationResult,
    ParetoPoint,
)
from sga.optimizer.nsga import optimize

__all__ = ["Need", "OptimizationRequest", "OptimizationResult", "ParetoPoint", "optimize"]
