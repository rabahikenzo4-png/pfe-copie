from sga.iam.models import Role
from sga.pdp import DEFAULT_POLICY
from sga.pdp.model import Access
from sga.synthetic.columns import COLUMN_NAMES

AM, DS, PO = Role.ANALYSTE_MARKETING, Role.DATA_SCIENTIST, Role.PRODUCT_OWNER
DE, AI = Role.DATA_ENGINEER, Role.AUDITEUR_INTERNE


def allowed_for(role: Role, columns=None) -> dict[str, Access]:
    """Colonnes accordées au rôle (par défaut toutes celles que la politique permet)."""
    names = columns if columns is not None else COLUMN_NAMES
    modes = {c: DEFAULT_POLICY.mode(role, c) for c in names}
    return {c: m for c, m in modes.items() if m is not Access.DENIED}
