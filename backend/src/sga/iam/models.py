"""Modèles d'identité issus du jeton (5 profils du cahier, section 6).

Transitoire : la phase P3 remplace les rôles par famille, poste et produit (ADR 0012 et 0019).
"""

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


DIRECTION_RETAIL = "Pôle Commercial Retail & Marketing"
DIRECTION_DSI = "Pôle Support & Opérations — DSI / Data Office"
DIRECTION_AUDIT = "Direction de l'Audit / Direction Conformité"

# Profils du cahier (section 6) : niveau MLS et direction de rattachement de chaque rôle.
ROLE_MLS = {
    Role.ANALYSTE_MARKETING: Mls.CONFIDENTIEL_METIER,
    Role.DATA_SCIENTIST: Mls.RESTREINT_ANALYTIQUE,
    Role.PRODUCT_OWNER: Mls.CONFIDENTIEL_METIER_AGREGE,
    Role.DATA_ENGINEER: Mls.TECHNIQUE_ADMIN,
    Role.AUDITEUR_INTERNE: Mls.AUDIT_GLOBAL,
}
ROLE_DIRECTION = {
    Role.ANALYSTE_MARKETING: DIRECTION_RETAIL,
    Role.DATA_SCIENTIST: DIRECTION_RETAIL,
    Role.PRODUCT_OWNER: DIRECTION_RETAIL,
    Role.DATA_ENGINEER: DIRECTION_DSI,
    Role.AUDITEUR_INTERNE: DIRECTION_AUDIT,
}


@dataclass(frozen=True)
class Identity:
    """Identité vérifiée. `valid_until` None = sans expiration (le blocage UCON est dans le PDP)."""

    sub: str
    username: str
    role: Role
    direction: str
    mls: Mls
    valid_until: datetime | None = None
    issued_at: datetime | None = None  # claim `iat` : sert à la révocation immédiate (Phase 8)
