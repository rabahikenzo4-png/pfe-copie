"""Validation déterministe des instructions RH (Phase 8, ADR 0011). Aucun LLM, aucune entrée-sortie.

Le LLM (`sga.llm.hr_extract`) ne produit qu'un dictionnaire JSON non fiable. Seule cette fonction
décide si l'instruction est applicable : action connue, identité bien formée, rôle autorisé,
direction connue et cohérente avec le rôle, contrat CDD de 1 à 24 mois. Toute anomalie lève
`HrRejected` avec un code stable : rien n'est appliqué (fail-closed).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sga.iam.models import (
    DIRECTION_AUDIT,
    DIRECTION_DSI,
    DIRECTION_RETAIL,
    ROLE_DIRECTION,
    ROLE_MLS,
    Role,
)

ACTIONS = ("hire", "mutate", "terminate")
CONTRACTS = ("CDD", "CDI")
MIN_MONTHS, MAX_MONTHS = 1, 24
KNOWN_DIRECTIONS = frozenset(ROLE_DIRECTION.values())
_NAME = re.compile(r"^[^\W\d_](?:[^\W\d_]|[ '-])*$", re.UNICODE)
MAX_NAME = 60

# Le LLM peut se tromper (ex. « Data Analyst » -> Data_Scientist, plus privilégié) ou être
# manipulé : un rôle ou une direction extrait doit être CONFIRMÉ par le texte (mots-clés).
ROLE_ALIASES = {
    Role.ANALYSTE_MARKETING: ("analyste", "data analyst", "marketing"),
    Role.DATA_SCIENTIST: ("data scientist", "data miner"),
    Role.PRODUCT_OWNER: ("product owner", "chef de produit"),
    Role.DATA_ENGINEER: ("data engineer", "ai engineer", "ingenieur data"),
    Role.AUDITEUR_INTERNE: ("auditeur",),
}
DIRECTION_ALIASES = {
    DIRECTION_RETAIL: ("retail", "marketing", "commercial"),
    DIRECTION_DSI: ("dsi", "data office", "support", "operations"),
    DIRECTION_AUDIT: ("audit", "conformite"),
}


class HrRejected(Exception):  # noqa: N818 - nom métier
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


@dataclass(frozen=True)
class HrPlan:
    """Instruction validée, prête à être appliquée (midPoint puis propagation)."""

    action: str  # hire | mutate | terminate
    username: str
    first_name: str
    last_name: str
    role: Role | None = None  # None pour terminate
    direction: str | None = None
    mls: str | None = None
    contract: str | None = None  # CDD | CDI (hire seulement)
    valid_until: datetime | None = None  # None = sans expiration ; terminate : date d'effet


def slug(text: str) -> str:
    """Minuscules ASCII sans accents (nom d'utilisateur)."""
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")


def confirmed(aliases: tuple[str, ...], text: str) -> bool:
    """Un des mots-clés figure dans le texte (sans accents ni casse)."""
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return any(alias in folded for alias in aliases)


def username_of(first_name: str, last_name: str) -> str:
    return f"{slug(first_name)}.{slug(last_name)}"


def add_months(moment: datetime, months: int) -> datetime:
    """Ajout de mois calendaires ; le jour est ramené à la fin du mois cible si nécessaire."""
    index = moment.month - 1 + months
    year, month = moment.year + index // 12, index % 12 + 1
    for day in (moment.day, 30, 29, 28):
        try:
            return moment.replace(year=year, month=month, day=day)
        except ValueError:
            continue
    raise AssertionError("inatteignable : février a au moins 28 jours")  # pragma: no cover


def _name(raw: Mapping[str, Any], key: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise HrRejected("nom_invalide", key)
    value = " ".join(value.split())
    if len(value) > MAX_NAME or not _NAME.match(value) or not slug(value):
        raise HrRejected("nom_invalide", key)
    return value


def _role(raw: Mapping[str, Any]) -> Role | None:
    value = raw.get("role")
    if value is None:
        return None
    try:
        return Role(value)
    except ValueError as exc:
        raise HrRejected("role_inconnu", str(value)[:40]) from exc


def _direction(raw: Mapping[str, Any]) -> str | None:
    value = raw.get("direction")
    if value is None:
        return None
    if value not in KNOWN_DIRECTIONS:
        raise HrRejected("direction_inconnue", str(value)[:60])
    return value


def _months(raw: Mapping[str, Any]) -> int | None:
    value = raw.get("duration_months")
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise HrRejected("duree_invalide", "entier attendu")
    if not MIN_MONTHS <= value <= MAX_MONTHS:
        raise HrRejected("duree_hors_bornes", f"{MIN_MONTHS} à {MAX_MONTHS} mois")
    return value


def _role_confirmed(role: Role, direction: str | None, text: str) -> bool:
    """Rôle cité dans le texte, ou impliqué par une direction confirmée qui n'a qu'un seul rôle."""
    if confirmed(ROLE_ALIASES[role], text):
        return True
    sole = [r for r, d in ROLE_DIRECTION.items() if d == direction]
    return sole == [role]


def _target(role: Role | None, direction: str | None) -> tuple[Role, str]:
    """Rôle et direction cibles, cohérents entre eux (déduits l'un de l'autre si possible)."""
    if role is None:
        candidates = [r for r, d in ROLE_DIRECTION.items() if d == direction]
        if direction is None:
            raise HrRejected("role_requis")
        if len(candidates) != 1:
            raise HrRejected("role_requis", "plusieurs rôles possibles dans cette direction")
        role = candidates[0]
    if direction is not None and ROLE_DIRECTION[role] != direction:
        raise HrRejected("role_direction_incoherents", role.value)
    return role, ROLE_DIRECTION[role]


def validate(raw: Mapping[str, Any], now: datetime, text: str | None = None) -> HrPlan:
    """`text` : instruction d'origine ; fournie, elle doit confirmer le rôle et la direction."""
    if now.tzinfo is None:
        raise ValueError("now doit être un datetime avec fuseau horaire")
    action = raw.get("action")
    if action not in ACTIONS:
        raise HrRejected("action_inconnue", str(action)[:40])
    first, last = _name(raw, "first_name"), _name(raw, "last_name")
    username = username_of(first, last)
    if action == "terminate":  # seul le nom compte : effet immédiat, tout autre champ est ignoré
        return HrPlan("terminate", username, first, last, valid_until=now)
    role, direction = _role(raw), _direction(raw)
    months = _months(raw) if action == "hire" else None
    if text is not None:
        direction_ok = direction is None or confirmed(DIRECTION_ALIASES[direction], text)
        if not direction_ok:
            raise HrRejected("direction_non_confirmee", str(direction))
        if role is not None and not _role_confirmed(role, direction, text):
            raise HrRejected("role_non_confirme", role.value)
    contract = raw.get("contract")

    target_role, target_direction = _target(role, direction)
    mls = ROLE_MLS[target_role].value
    if action == "mutate":  # le contrat n'est pas modifié : contrat et durée éventuels sont ignorés
        return HrPlan("mutate", username, first, last, target_role, target_direction, mls)

    if contract not in CONTRACTS:
        raise HrRejected("contrat_invalide", str(contract)[:20])
    if contract == "CDD":
        if months is None:
            raise HrRejected("duree_requise", "un CDD exige une durée")
        valid_until = add_months(now, months)
    else:
        if months is not None:
            raise HrRejected("duree_inattendue", "un CDI n'a pas de durée")
        valid_until = None
    return HrPlan(
        "hire", username, first, last, target_role, target_direction, mls, contract, valid_until
    )
