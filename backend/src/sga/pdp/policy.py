"""Politique de gouvernance déclarative (ADR 0006) : matrice RBAC, MLS, ABAC, SoD, k."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from sga.iam.models import Role
from sga.pdp.model import Access, ColumnMeta, Compartment
from sga.synthetic.columns import COLUMNS, FLUX_T1_COLUMNS

K_ANONYMITY = 15
RETAIL_DIRECTION = "Pôle Commercial Retail & Marketing"

# Groupes de colonnes (partition des 39 variables).
ID = ("radical",)
PROFIL = (
    "date_entree_relation", "libelle_profil_sga", "libelle_segment", "top_client_actif", "top_csm",
)  # fmt: skip
QUASI = ("age", "wilaya", "code_agence")
SCORES = (
    "score_attrition", "score_appetence_epargne", "score_appetence_carte",
    "score_appetence_appli", "score_appetence_ppi", "score_appetence_ppo",
)  # fmt: skip
EQUIP = (
    "cpt_cheque_dinars_115", "cpt_devise_122", "cpt_ccp_128", "top_epargne", "top_carte",
    "pack", "appli", "top_engagement",
)  # fmt: skip
CREDITS = ("top_credit_ppi", "top_credit_ppo", "credit_moto", "credit_location")
FLUX = tuple(c.name for c in FLUX_T1_COLUMNS)

_RANK = {"Faible": 1, "Moyenne": 2, "Haute": 3}


@dataclass(frozen=True)
class Policy:
    modes: Mapping[Role, Mapping[str, Access]]  # absent = DENIED
    clearance: Mapping[Role, tuple[Compartment, int]]  # (compartiment, rang MLS 1..3)
    required_direction: Mapping[Compartment, str]  # ABAC : direction exigée par compartiment
    sod_forbidden: frozenset[tuple[Role, Compartment]]  # SoD : accès interdits
    k: int = K_ANONYMITY
    version: str = "1.0"

    def __post_init__(self) -> None:
        missing = [r.name for r in Role if r not in self.clearance]
        if missing:
            raise ValueError(f"habilitation MLS manquante pour : {missing}")

    def mode(self, role: Role, column: str) -> Access:
        return self.modes.get(role, {}).get(column, Access.DENIED)


def _grant(modes: dict[str, Access], columns: tuple[str, ...], access: Access) -> None:
    modes.update(dict.fromkeys(columns, access))


def _analyste() -> dict[str, Access]:
    m: dict[str, Access] = {}
    _grant(m, ID, Access.MASKED)
    _grant(m, PROFIL + QUASI + SCORES + EQUIP, Access.CLEAR)
    _grant(m, CREDITS + FLUX, Access.AGGREGATE_ONLY)
    return m


def _data_scientist() -> dict[str, Access]:
    m: dict[str, Access] = {}
    _grant(m, ID, Access.HASHED)
    _grant(m, PROFIL + QUASI + SCORES + EQUIP + CREDITS + FLUX, Access.CLEAR)
    return m


def _product_owner() -> dict[str, Access]:
    m: dict[str, Access] = {}
    produit = (
        "score_appetence_epargne", "score_appetence_carte", "score_appetence_ppi",
        "score_appetence_ppo", "top_epargne", "top_carte", "pack",
    )  # fmt: skip
    _grant(m, PROFIL + produit + CREDITS, Access.AGGREGATE_ONLY)
    return m


def default_policy() -> Policy:
    return Policy(
        modes={
            Role.ANALYSTE_MARKETING: _analyste(),
            Role.DATA_SCIENTIST: _data_scientist(),
            Role.PRODUCT_OWNER: _product_owner(),
            # Data_Engineer et Auditeur_Interne : aucune donnée client (SoD stricte).
        },
        clearance={
            Role.ANALYSTE_MARKETING: (Compartment.METIER, 2),
            Role.DATA_SCIENTIST: (Compartment.METIER, 3),
            Role.PRODUCT_OWNER: (Compartment.METIER, 2),
            Role.DATA_ENGINEER: (Compartment.TECHNIQUE, 3),
            Role.AUDITEUR_INTERNE: (Compartment.AUDIT, 3),
        },
        required_direction={Compartment.METIER: RETAIL_DIRECTION},
        sod_forbidden=frozenset(
            {
                (Role.DATA_ENGINEER, Compartment.METIER),
                (Role.AUDITEUR_INTERNE, Compartment.METIER),
            }
        ),
    )


def default_catalog() -> dict[str, ColumnMeta]:
    """Sensibilité des 39 colonnes (en Phase 4, ce catalogue viendra de Neo4j)."""
    return {c.name: ColumnMeta(_RANK[c.sensitivity], Compartment.METIER) for c in COLUMNS}


DEFAULT_POLICY = default_policy()
DEFAULT_CATALOG = default_catalog()
