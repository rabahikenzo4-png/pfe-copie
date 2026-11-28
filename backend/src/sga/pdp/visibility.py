"""Portée de visibilité documentaire (RAG) : premier des trois niveaux de filtrage MLS (ADR 0010).

Le PDP calcule, depuis les habilitations de la politique (et non du jeton), le couple
(compartiment, rang maximal) des documents qu'un utilisateur peut lire. Bell-LaPadula : même
compartiment, pas de lecture vers le haut. Aucun LLM, aucune entrée-sortie. Fail-closed : accès
expiré (UCON), direction non autorisée (ABAC) ou séparation des tâches (SoD) => aucune portée.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sga.iam.models import Identity
from sga.pdp.model import Compartment
from sga.pdp.policy import DEFAULT_POLICY, Policy


@dataclass(frozen=True)
class DocScope:
    compartment: Compartment
    max_rank: int  # 1 Faible .. 3 Haute

    def sees(self, compartment: int, rank: int) -> bool:
        """Un document (ou extrait) est visible : même compartiment et rang <= habilitation."""
        return int(compartment) == int(self.compartment) and rank <= self.max_rank


def document_scope(
    identity: Identity, now: datetime, policy: Policy = DEFAULT_POLICY
) -> DocScope | None:
    if now.tzinfo is None:
        raise ValueError("now doit être un datetime avec fuseau horaire")
    valid_until = identity.valid_until
    if valid_until is not None:
        if valid_until.tzinfo is None:
            raise ValueError("valid_until doit être un datetime avec fuseau horaire")
        if now > valid_until:  # UCON : accès expiré, borne incluse
            return None
    compartment, clearance = policy.clearance[identity.role]
    if (identity.role, compartment) in policy.sod_forbidden:
        return None
    required = policy.required_direction.get(compartment)
    if required is not None and identity.direction != required:
        return None
    return DocScope(compartment, clearance)
