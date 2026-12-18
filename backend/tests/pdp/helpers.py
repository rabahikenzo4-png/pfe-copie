from datetime import UTC, datetime

from sga.iam.models import Identity, Mls, Role
from sga.pdp import DecisionRequest
from sga.synthetic.columns import COLUMN_NAMES

from ..conftest import PROFILS

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
ALL_COLUMNS = tuple(COLUMN_NAMES)
ROLES = list(Role)


def ident(role: Role, valid_until=None, direction=None) -> Identity:
    default_direction, mls = PROFILS[role.value]
    return Identity(
        sub="u-1",
        username="alice",
        role=role,
        direction=direction if direction is not None else default_direction,
        mls=Mls(mls),
        valid_until=valid_until,
    )


def req(
    role, columns, aggregated=True, cohort=100, valid_until=None, direction=None, now=NOW,
    inference_ok=True,
):  # fmt: skip
    # `inference_ok` n'a de défaut que dans ce helper de test : le modèle l'exige (ADR 0010).
    return DecisionRequest(
        identity=ident(role, valid_until, direction),
        columns=tuple(columns),
        aggregated=aggregated,
        cohort_size=cohort,
        now=now,
        inference_ok=inference_ok,
    )
