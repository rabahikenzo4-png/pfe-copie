"""Service RH : instruction (texte) -> extraction LLM -> validation déterministe -> provisionnement.

Chaque étape est journalisée dans le journal d'audit chaîné (écriture obligatoire : si elle échoue,
l'instruction n'est pas appliquée). Le LLM ne décide d'aucun droit : `hr_rules.validate` seul.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sga.iam.hr_rules import HrRejected, validate
from sga.iam.midpoint import MidpointError
from sga.iam.provisioning import Provisioner, ProvisioningError
from sga.llm.client import LlmClient, LlmError
from sga.llm.hr_extract import HrExtractError, extract_instruction

MAX_TEXT = 500


@dataclass(frozen=True)
class HrOutcome:
    status: str  # "applied" | "rejected" | "error"
    code: str  # "ok" ou code stable
    message: str
    username: str | None = None
    role: str | None = None
    direction: str | None = None
    valid_until: str | None = None
    revoked: bool = False
    audit_seq: int | None = None
    timings: Mapping[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status, "code": self.code, "message": self.message,
            "username": self.username, "role": self.role, "direction": self.direction,
            "valid_until": self.valid_until, "revoked": self.revoked,
            "audit_seq": self.audit_seq, "timings": dict(self.timings),
        }  # fmt: skip


class HrService:
    def __init__(
        self,
        llm: LlmClient,
        provisioner: Provisioner,
        record_event: Callable[[str, Mapping[str, Any]], int],
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.llm, self.provisioner, self.record_event, self.clock = (
            llm, provisioner, record_event, clock,
        )  # fmt: skip

    def _reject(self, code: str, message: str, text: str, start: float) -> HrOutcome:
        seq = self.record_event("hr_rejected", {"code": code, "instruction": text[:MAX_TEXT]})
        return HrOutcome("rejected", code, message, audit_seq=seq,
                         timings={"total": time.perf_counter() - start})  # fmt: skip

    def handle(self, text: str) -> HrOutcome:
        start = time.perf_counter()
        text = text.strip()
        if not 1 <= len(text) <= MAX_TEXT:
            message = "Instruction vide ou trop longue."
            return self._reject("instruction_invalide", message, text, start)
        self.record_event("hr_instruction", {"instruction": text})

        t = time.perf_counter()
        try:
            raw = extract_instruction(self.llm, text)
        except LlmError:
            seq = self.record_event("hr_rejected", {"code": "llm_indisponible"})
            return HrOutcome("error", "llm_indisponible", "Le moteur de langage est indisponible.",
                             audit_seq=seq)  # fmt: skip
        except HrExtractError:
            message = "Instruction non interprétable."
            return self._reject("extraction_invalide", message, text, start)
        extraction = time.perf_counter() - t
        try:
            plan = validate(raw, self.clock(), text)
        except HrRejected as exc:
            return self._reject(exc.code, f"Instruction refusée : {exc}.", text, start)

        try:
            result = self.provisioner.apply(plan)
        except ProvisioningError as exc:
            return self._reject(exc.code, f"Instruction refusée : {exc}.", text, start)
        except Exception as exc:  # midPoint, Keycloak ou Neo4j indisponible : rien n'est confirmé
            code = "midpoint_indisponible" if isinstance(exc, MidpointError) else "provisionnement"
            seq = self.record_event("hr_failed", {"code": code, "username": plan.username})
            return HrOutcome("error", code, "Le provisionnement a échoué : réessayez plus tard.",
                             username=plan.username, audit_seq=seq)  # fmt: skip

        timings = {"extraction": extraction, **result.timings,
                   "total": time.perf_counter() - start}  # fmt: skip
        valid_until = result.valid_until.isoformat() if result.valid_until else None
        seq = self.record_event(
            "hr_applied",
            {"action": plan.action, "username": plan.username, "role": result.role,
             "direction": result.direction, "valid_until": valid_until, "enabled": result.enabled,
             "revoked": result.revoked, "sub": result.sub,
             "timings": {k: round(v, 4) for k, v in timings.items()}},
        )  # fmt: skip
        if result.revoked:
            self.record_event("hr_revoked", {"username": plan.username, "sub": result.sub})
        return HrOutcome(
            "applied", "ok", f"Instruction appliquée ({plan.action}) pour {plan.username}.",
            plan.username, result.role, result.direction, valid_until, result.revoked, seq, timings,
        )  # fmt: skip
