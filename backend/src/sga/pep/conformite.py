"""Routes de lecture de la famille AUD (P9.3) : journal, refus, alertes, front de l'optimiseur.

Chaque route est autorisée par le PDP puis inscrite dans le journal **avant** la lecture : pas de
consultation sans trace (503 si le journal est indisponible). Aucune n'écrit autre chose.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from sga.audit.chain import Entry, verify_chain
from sga.audit.consultation import alertes, journal, refus_par_motif
from sga.audit.store import PgAuditStore
from sga.auth.erreurs import ErreurApi
from sga.auth.routes import current_principal
from sga.auth.wiring import get_audit
from sga.pdp.acces import Principal, decider_action
from sga.policy.catalogue import RACINE
from sga.settings import require_dsn

EVENEMENT = "audit_consultation"
FRONT_PATH = RACINE / "reports" / "phase7_front.json"

Lecteur = Callable[[], list[Entry]]
Audit = Callable[[str, str, str, Mapping[str, Any]], Any]

conformite = APIRouter(prefix="/aud", tags=["audit : journal"])


def lecteur_journal() -> Lecteur:
    """Rôle `sga_auditor` : lecture seule."""

    def lire() -> list[Entry]:
        try:
            return list(PgAuditStore(require_dsn("SGA_AUDITOR_DSN")).entries())
        except Exception as exc:  # base arrêtée ou DSN absent
            raise ErreurApi(503, "journal_indisponible", "Le journal est illisible.") from exc

    return lire


def chemin_front() -> Path:
    return FRONT_PATH


def _consulter(
    principal: Principal, audit: Audit, action: str, vue: str, filtres: Mapping[str, Any]
) -> None:
    decision = decider_action(principal, action, datetime.now(UTC))
    if not decision.autorisee:
        raise ErreurApi(
            403, "acces_refuse", "Action non autorisée.",
            extra={"motif": list(decision.violations)},
        )  # fmt: skip
    try:
        audit(principal.sub, principal.famille, EVENEMENT, {"vue": vue, **filtres})
    except Exception as exc:
        raise ErreurApi(503, "audit_indisponible", "Journal d'audit indisponible.") from exc


Moi = Annotated[Principal, Depends(current_principal)]
Ecrire = Annotated[Audit, Depends(get_audit)]
Lire = Annotated[Lecteur, Depends(lecteur_journal)]


@conformite.get("/journal")
def voir_journal(
    principal: Moi,
    audit: Ecrire,
    lire: Lire,
    sub: Annotated[str | None, Query(max_length=64)] = None,
    type: Annotated[str | None, Query(max_length=64)] = None,
    verdict: Annotated[str | None, Query(pattern="^(ok|refus|erreur|echec|alerte)$")] = None,
    du: date | None = None,
    au: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
) -> dict[str, Any]:
    filtres = {
        "sub": sub, "type": type, "verdict": verdict,
        "du": du.isoformat() if du else None, "au": au.isoformat() if au else None,
    }  # fmt: skip
    _consulter(principal, audit, "journal.consulter", "journal", {**filtres, "page": page})
    return journal(
        lire(), sub=sub, type_=type, verdict_=verdict,
        du=filtres["du"], au=filtres["au"], page=page,
    )  # fmt: skip


@conformite.get("/journal/verification")
def verifier(principal: Moi, audit: Ecrire, lire: Lire) -> dict[str, Any]:
    _consulter(principal, audit, "journal.consulter", "verification", {})
    r = verify_chain(lire())
    return {
        "ok": r.ok, "entrees": r.entries, "tete": r.head,
        "erreur": r.error, "seq_rompue": r.broken_seq,
    }  # fmt: skip


@conformite.get("/refus")
def voir_refus(principal: Moi, audit: Ecrire, lire: Lire) -> dict[str, Any]:
    _consulter(principal, audit, "journal.consulter", "refus", {})
    return {"motifs": refus_par_motif(lire())}


@conformite.get("/alertes-inference")
def voir_alertes(principal: Moi, audit: Ecrire, lire: Lire) -> dict[str, Any]:
    _consulter(principal, audit, "journal.consulter", "alertes", {})
    return {"alertes": alertes(lire())}


@conformite.get("/optimiseur/front")
def voir_front(
    principal: Moi, audit: Ecrire, chemin: Annotated[Path, Depends(chemin_front)]
) -> dict[str, Any]:
    _consulter(principal, audit, "optimiseur.consulter", "front", {})
    try:
        return json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ErreurApi(
            404, "front_absent", "Front non calculé : lancer `python -m sga.optimiseur front`."
        ) from exc
