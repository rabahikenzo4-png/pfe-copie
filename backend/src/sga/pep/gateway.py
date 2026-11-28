"""Passerelle de gouvernance : 1 décision PDP = 1 entrée d'audit chaînée (ADR 0007).

Ordre imposé : décision -> écriture d'audit (obligatoire, fail-closed) -> historique Neo4j
(au mieux, reconstructible depuis le journal). Si l'audit échoue, l'exception se propage et
aucune décision n'est retournée : aucune donnée ne peut être libérée sans trace.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from sga.audit.chain import EVENT_PDP_DECISION
from sga.audit.store import AuditStore
from sga.pdp import DEFAULT_CATALOG, DEFAULT_POLICY, Decision, DecisionRequest, decide

logger = logging.getLogger(__name__)


class HistorySink(Protocol):
    def record(self, seq: int, payload: Mapping[str, Any]) -> None: ...


@dataclass(frozen=True)
class GovernedDecision:
    decision: Decision
    audit_seq: int
    audit_hash: str


def build_payload(request: DecisionRequest, decision: Decision) -> dict[str, Any]:
    ident = request.identity
    return {
        "request": {
            "identity": {
                "sub": ident.sub,
                "username": ident.username,
                "role": ident.role.value,
                "direction": ident.direction,
                "mls": ident.mls.value,
                "valid_until": ident.valid_until.isoformat() if ident.valid_until else None,
            },
            "columns": list(request.columns),
            "aggregated": request.aggregated,
            "cohort_size": request.cohort_size,
            "inference_ok": request.inference_ok,
            "at": request.now.isoformat(),
        },
        "decision": decision.to_dict(),
    }


class GovernanceGateway:
    def __init__(
        self,
        audit: AuditStore,
        history: HistorySink | None = None,
        policy=DEFAULT_POLICY,
        catalog=DEFAULT_CATALOG,
        decider: Callable[..., Decision] = decide,
    ) -> None:
        self._audit, self._history = audit, history
        self._policy, self._catalog, self._decider = policy, catalog, decider

    def evaluate(self, request: DecisionRequest) -> GovernedDecision:
        decision = self._decider(request, self._policy, self._catalog)
        payload = build_payload(request, decision)
        ident = request.identity
        appended = self._audit.append(ident.sub, ident.role.value, EVENT_PDP_DECISION, payload)
        if self._history is not None:
            try:
                self._history.record(appended.seq, payload)
            except Exception:  # best-effort : l'historique se reconstruit depuis l'audit
                logger.exception("historique Neo4j non enregistré (seq=%s)", appended.seq)
        return GovernedDecision(decision, appended.seq, appended.hash)

    def record_actor_event(
        self, sub: str, role_label: str, event_type: str, payload: Mapping[str, Any]
    ) -> int:
        """Entrée d'audit d'un acteur hors des 5 profils (ex. compte de service RH)."""
        return self._audit.append(sub, role_label, event_type, payload).seq

    def record_event(self, identity, event_type: str, payload: Mapping[str, Any]) -> int:
        """Entrée d'audit hors décision PDP (refus avant décision, blocage sql_guard, exécution).

        L'écriture est obligatoire : en cas d'échec l'exception se propage (fail-closed).
        """
        return self._audit.append(identity.sub, identity.role.value, event_type, payload).seq
