"""Modèle de l'optimiseur : besoins métier, requête, résultat (ADR 0008)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from sga.iam.models import Identity


@dataclass(frozen=True)
class Need:
    """Un besoin de la question et les colonnes qui peuvent le satisfaire.

    `alternatives` : colonne -> qualité de couverture dans ]0, 1] (1 = couverture complète).
    """

    name: str
    importance: float
    alternatives: Mapping[str, float]


@dataclass(frozen=True)
class OptimizationRequest:
    """`aggregated` et `cohort_size` sont fournis par l'appelant serveur, jamais décidés ici."""

    identity: Identity
    needs: tuple[Need, ...]
    aggregated: bool
    cohort_size: int | None
    now: datetime


@dataclass(frozen=True)
class ParetoPoint:
    columns: tuple[str, ...]
    utility: float
    exposure: float


@dataclass(frozen=True)
class OptimizationResult:
    selected: tuple[str, ...]  # sous-ensemble minimal, dans l'ordre des 39 variables
    utility: float
    exposure: float
    front: tuple[ParetoPoint, ...]  # front de Pareto trouvé, trié par exposition croissante
    denied_candidates: tuple[str, ...]  # candidates refusées par le PDP
    unmet_needs: tuple[str, ...]  # besoins sans aucune colonne autorisée
    violations: tuple[str, ...]  # violations PDP de niveau requête (ucon, k_anonymity)
    elapsed: float  # secondes
