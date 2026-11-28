"""Modèles d'identité issus du jeton Keycloak (cahier des charges, section 6)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Role(StrEnum):
    ANALYSTE_MARKETING = "Analyste_Marketing"
    DATA_SCIENTIST = "Data_Scientist"
    PRODUCT_OWNER = "Product_Owner"
    DATA_ENGINEER = "Data_Engineer"
    AUDITEUR_INTERNE = "Auditeur_Interne"


class Mls(StrEnum):
    CONFIDENTIEL_METIER = "Confidentiel-Métier"
    RESTREINT_ANALYTIQUE = "Restreint-Analytique"
    CONFIDENTIEL_METIER_AGREGE = "Confidentiel-Métier (Agrégé)"
    TECHNIQUE_ADMIN = "Technique-Admin"
    AUDIT_GLOBAL = "Audit-Global"


@dataclass(frozen=True)
class Identity:
    """Identité vérifiée. `valid_until` None = sans expiration (le blocage UCON est dans le PDP)."""

    sub: str
    username: str
    role: Role
    direction: str
    mls: Mls
    valid_until: datetime | None = None
