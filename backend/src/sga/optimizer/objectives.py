"""Objectifs de l'optimiseur : utilité métier et risque d'exposition (vectorisés)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from sga.iam.models import Identity
from sga.optimizer.model import Need
from sga.pdp.engine import effective_rank
from sga.pdp.model import ColumnMeta
from sga.pdp.policy import Policy

# Poids d'exposition selon le rang de sensibilité effectif (1 Faible, 2 Moyenne, 3 Haute).
EXPOSURE_WEIGHT = {1: 1.0, 2: 2.0, 3: 4.0}


@dataclass(frozen=True)
class ObjectiveModel:
    names: tuple[str, ...]  # les variables, dans l'ordre du catalogue
    quality: np.ndarray  # (besoins, variables) : qualité de couverture
    importance: np.ndarray  # (besoins,)
    exposure_weight: np.ndarray  # (variables,)
    allowed: np.ndarray  # (variables,) bool : candidate et autorisée par le PDP
    denied: np.ndarray  # (variables,) bool : candidate mais refusée par le PDP

    def utility(self, x: np.ndarray) -> np.ndarray:
        """Utilité : pour chaque besoin, meilleure qualité parmi les colonnes choisies, pondérée.

        `x` : (population, variables) en 0/1.
        """
        best = np.max(self.quality[None, :, :] * x[:, None, :], axis=2)  # (population, besoins)
        return best @ self.importance

    def exposure(self, x: np.ndarray) -> np.ndarray:
        return x @ self.exposure_weight


def build_model(
    needs: tuple[Need, ...],
    identity: Identity,
    policy: Policy,
    catalog: Mapping[str, ColumnMeta],
    denied: frozenset[str],
) -> ObjectiveModel:
    names = tuple(catalog)
    index = {n: i for i, n in enumerate(names)}
    quality = np.zeros((len(needs), len(names)))
    candidate = np.zeros(len(names), dtype=bool)
    for i, need in enumerate(needs):
        for column, q in need.alternatives.items():
            quality[i, index[column]] = q
            candidate[index[column]] = True
    weight = np.array(
        [
            EXPOSURE_WEIGHT[effective_rank(catalog[n].rank, policy.mode(identity.role, n))]
            for n in names
        ]
    )
    refused = np.array([n in denied for n in names])
    return ObjectiveModel(
        names=names,
        quality=quality,
        importance=np.array([n.importance for n in needs]),
        exposure_weight=weight,
        allowed=candidate & ~refused,
        denied=candidate & refused,
    )
