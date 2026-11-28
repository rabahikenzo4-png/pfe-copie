"""Modèle du PDP : requête, décision, énumérations. Aucune dépendance LLM (ADR 0002)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum, IntEnum

from sga.iam.models import Identity


class Verdict(Enum):
    GRANTED = "Accordé"
    GRANTED_WITH_MASKING = "Accordé avec Masquage"
    DENIED = "Refusé"


class Access(IntEnum):
    """Traitement d'une colonne (valeurs entières : utilisées telles quelles par Z3)."""

    CLEAR = 0
    MASKED = 1  # `***`
    HASHED = 2  # pseudonymisation
    AGGREGATE_ONLY = 3
    DENIED = 4


class Compartment(IntEnum):
    METIER = 0
    TECHNIQUE = 1
    AUDIT = 2


# Règles évaluées par colonne, dans l'ordre d'affichage des violations.
COLUMN_RULES = ("rbac", "aggregate_required", "mls", "abac", "sod")


@dataclass(frozen=True)
class ColumnMeta:
    rank: int  # sensibilité : 1 Faible, 2 Moyenne, 3 Haute
    compartment: Compartment


@dataclass(frozen=True)
class DecisionRequest:
    """`cohort_size` : taille de la plus petite cohorte/groupe de clients du résultat.

    `inference_ok` : verdict du détecteur d'attaques par différence (calculé hors PDP, ADR 0010).
    Paramètre **obligatoire, sans valeur par défaut** : l'oublier doit casser l'appel, jamais
    ouvrir silencieusement l'accès (fail-closed). `False` = inférence détectée ou détecteur
    indisponible.
    """

    identity: Identity
    columns: tuple[str, ...]
    aggregated: bool
    cohort_size: int | None
    now: datetime
    inference_ok: bool

    def __post_init__(self) -> None:
        if not isinstance(self.inference_ok, bool):
            raise TypeError("inference_ok doit être un booléen explicite (True ou False)")
        if self.now.tzinfo is None:
            raise ValueError("now doit être un datetime avec fuseau horaire")
        valid_until = self.identity.valid_until
        if valid_until is not None and valid_until.tzinfo is None:
            raise ValueError("valid_until doit être un datetime avec fuseau horaire")


@dataclass(frozen=True)
class ColumnFacts:
    """Résultat brut des règles pour une colonne (produit par le moteur Python ou Z3)."""

    mode: Access
    rbac: bool
    aggregate_required: bool
    mls: bool
    abac: bool
    sod: bool

    def checks(self) -> tuple[tuple[str, bool], ...]:
        return tuple((rule, getattr(self, rule)) for rule in COLUMN_RULES)


@dataclass(frozen=True)
class ColumnDecision:
    column: str
    access: Access  # DENIED si la colonne n'est pas accordée
    violations: tuple[str, ...] = ()


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    columns: tuple[ColumnDecision, ...]
    violations: tuple[str, ...]  # violations de niveau requête (ucon, k_anonymity, ...)
    policy_version: str

    @property
    def denied_columns(self) -> tuple[str, ...]:
        return tuple(c.column for c in self.columns if c.access is Access.DENIED)

    def to_dict(self) -> dict:
        """Forme sérialisable, destinée à la preuve du journal d'audit (Phase 4)."""
        return {
            "verdict": self.verdict.name,
            "policy_version": self.policy_version,
            "violations": list(self.violations),
            "columns": [
                {"column": c.column, "access": c.access.name, "violations": list(c.violations)}
                for c in self.columns
            ],
        }
