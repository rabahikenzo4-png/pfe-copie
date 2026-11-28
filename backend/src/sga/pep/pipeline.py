"""PEP Outils : pipeline Text-to-SQL gouverné (ADR 0009).

question -> intention (LLM) -> besoins -> optimiseur (PDP en sonde) -> SQL (LLM) -> sql_guard
-> cohorte (serveur) -> décision PDP Z3 + audit -> exécution -> contrôle de sortie.
Le LLM ne décide jamais d'un droit : tout refus vient du PDP, du garde ou du contrôle de sortie.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sga.iam.models import Identity
from sga.llm.client import LlmClient, LlmError
from sga.llm.glossary import synthesize
from sga.llm.intent import IntentError, extract_intent
from sga.llm.sqlgen import SqlGenError, generate_sql
from sga.optimizer import OptimizationRequest, optimize
from sga.pdp import DEFAULT_CATALOG, DEFAULT_POLICY, DecisionRequest, Verdict, decide_fast
from sga.pep.gateway import GovernanceGateway
from sga.tools.chart import ChartBlocked, build_chart
from sga.tools.executor import ExecutionError, OutputBlocked, SqlExecutor
from sga.tools.inference import UNAVAILABLE, InferenceDetector
from sga.tools.needs import Substitution, build_needs, substitutions
from sga.tools.rag import RagDenied, RagLeak, RagService
from sga.tools.sql_guard import GuardViolation, guard

MAX_QUESTION = 500

# Rejets de forme corrigeables par une relance du LLM (les autres codes ne sont jamais relancés).
RETRYABLE = frozenset(
    {
        "unknown_column", "column_not_allowed", "non_grouped_column", "aggregate_required",
        "alias_not_allowed", "group_by_invalid", "parse_error", "limit_invalid",
        "having_without_aggregation", "aggregate_in_where", "select_star",
    }
)  # fmt: skip

REASONS_FR = {
    "rbac": "colonne non accessible à votre profil",
    "aggregate_required": "accessible uniquement en agrégat (groupes d'au moins 15 clients)",
    "mls": "niveau d'habilitation insuffisant",
    "abac": "direction non autorisée pour ces données",
    "sod": "séparation des tâches : accès interdit à votre profil",
    "ucon": "votre accès a expiré",
    "k_anonymity": "effectif insuffisant : moins de 15 clients",
    "inference": "requête bloquée : elle permettrait de déduire un groupe de moins de 15 clients",
    "unknown_column": "colonne inconnue",
}


@dataclass(frozen=True)
class Source:
    doc_id: str
    title: str


@dataclass(frozen=True)
class UnmetNeed:
    column: str
    reasons: tuple[str, ...]  # codes PDP
    explanation: str


@dataclass(frozen=True)
class Answer:
    status: str  # "answered" | "refused" | "error"
    code: str  # "ok" ou code de refus stable
    message: str
    columns: tuple[str, ...] = ()
    rows: tuple[tuple[Any, ...], ...] = ()
    display_sql: str | None = None
    used_columns: tuple[str, ...] = ()
    substitutions: tuple[Substitution, ...] = ()
    unmet: tuple[UnmetNeed, ...] = ()
    sources: tuple[Source, ...] = ()
    chart: dict[str, Any] | None = None  # options ECharts (rendu navigateur : Phase 9)
    verdict: str | None = None
    audit_seq: int | None = None
    timings: Mapping[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status, "code": self.code, "message": self.message,
            "columns": list(self.columns),
            "rows": [[_jsonable(v) for v in row] for row in self.rows],
            "sql": self.display_sql, "used_columns": list(self.used_columns),
            "substitutions": [
                {"wanted": s.wanted, "used": s.used, "quality": s.quality}
                for s in self.substitutions
            ],
            "unmet": [
                {"column": u.column, "reasons": list(u.reasons), "explanation": u.explanation}
                for u in self.unmet
            ],
            "sources": [{"doc_id": s.doc_id, "title": s.title} for s in self.sources],
            "chart": self.chart,
            "verdict": self.verdict, "audit_seq": self.audit_seq, "timings": dict(self.timings),
        }  # fmt: skip


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date | datetime):
        return value.isoformat()
    return value


def _explain(codes: tuple[str, ...]) -> str:
    return "; ".join(REASONS_FR.get(c, c) for c in codes) or "refusé"


class CopilotPipeline:
    def __init__(
        self,
        llm: LlmClient,
        executor: SqlExecutor,
        gateway: GovernanceGateway,
        inference: InferenceDetector,
        *,
        policy=DEFAULT_POLICY,
        catalog=DEFAULT_CATALOG,
        hash_salt: str = "",
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        rag: RagService | None = None,
    ) -> None:
        self.llm, self.executor, self.gateway = llm, executor, gateway
        self.inference = inference  # obligatoire : pas de pipeline sans anti-inférence (ADR 0010)
        self.policy, self.catalog, self.hash_salt, self.clock = policy, catalog, hash_salt, clock
        self.rag = rag  # absent : les questions de glossaire sont refusées (fail-closed)

    # -- aides -----------------------------------------------------------------------------
    def _event(self, identity: Identity, kind: str, payload: Mapping[str, Any]) -> int:
        return self.gateway.record_event(identity, kind, payload)

    def _refuse(self, identity, question, code, message, timings, start, **extra) -> Answer:
        seq = self._event(
            identity, "copilot_refusal", {"question": question[:MAX_QUESTION], "code": code}
        )
        timings["total"] = time.perf_counter() - start
        return Answer("refused", code, message, audit_seq=seq, timings=timings, **extra)

    # -- pipeline --------------------------------------------------------------------------
    def ask(self, identity: Identity, question: str) -> Answer:
        start = time.perf_counter()
        timings: dict[str, float] = {}
        question = question.strip()
        if not 1 <= len(question) <= MAX_QUESTION:
            return self._refuse(
                identity, question, "question_invalide",
                f"La question doit faire entre 1 et {MAX_QUESTION} caractères.", timings, start,
            )  # fmt: skip

        # 1. Intention (LLM n° 1)
        t = time.perf_counter()
        try:
            intent = extract_intent(self.llm, question)
        except LlmError:
            return self._error(identity, question, "llm_indisponible", timings, start)
        except IntentError:
            return self._refuse(
                identity, question, "intention_invalide",
                "La question n'a pas pu être interprétée.", timings, start,
            )  # fmt: skip
        timings["intent"] = time.perf_counter() - t
        if intent.tool == "glossary":
            return self._ask_glossary(identity, question, timings, start)
        if not intent.columns:
            return self._refuse(
                identity, question, "aucune_colonne",
                "La question ne porte sur aucune des variables disponibles.", timings, start,
            )  # fmt: skip

        # 2. Besoins et sélection minimale (cohorte optimiste : la vraie vient plus loin)
        now = self.clock()
        needs = build_needs(intent.columns)
        t = time.perf_counter()
        opt = optimize(
            OptimizationRequest(identity, needs, intent.aggregated, self.policy.k, now),
            self.policy, self.catalog,
        )  # fmt: skip
        timings["optimizer"] = time.perf_counter() - t
        if opt.violations or opt.unmet_needs or not opt.selected:
            return self._refuse_needs(identity, question, intent, opt, now, timings, start)
        subs = tuple(substitutions(needs, opt.selected))

        # 3-4. SQL (LLM n° 2) limité aux colonnes sélectionnées, puis validation (sql_guard).
        # Une relance au plus, avec le motif du rejet, pour les erreurs de forme (jamais pour les
        # tentatives suspectes : sous-requête, autre table, fonction...). Chaque rejet est
        # journalisé.
        modes = {c: self.policy.mode(identity.role, c) for c in opt.selected}
        feedback = None
        t = time.perf_counter()
        for attempt in (1, 2):
            try:
                raw_sql = generate_sql(self.llm, question, modes, intent.aggregated, feedback)
            except LlmError:
                return self._error(identity, question, "llm_indisponible", timings, start)
            except SqlGenError:
                return self._refuse(
                    identity, question, "sql_invalide",
                    "Aucune requête exploitable n'a pu être produite.", timings, start,
                )  # fmt: skip
            try:
                guarded = guard(
                    raw_sql, modes, view_columns=list(self.catalog), k=self.policy.k,
                    salt=self.hash_salt,
                )  # fmt: skip
                break
            except GuardViolation as exc:
                self._event(
                    identity, "sql_guard_block",
                    {"question": question, "sql": raw_sql[:1000], "code": exc.code,
                     "attempt": attempt},
                )  # fmt: skip
                if attempt == 1 and exc.code in RETRYABLE:
                    feedback = f"{exc.code} {exc.detail}".strip()
                    continue
                timings["sql"] = time.perf_counter() - t
                return self._refuse(
                    identity, question, f"sql_guard:{exc.code}",
                    "La requête générée a été bloquée par le contrôle de sécurité.", timings,
                    start,
                )  # fmt: skip
        timings["sql"] = time.perf_counter() - t

        # 5. Cohorte réelle (serveur) puis décision PDP (Z3) et audit chaîné
        try:
            cohort = self.executor.cohort(guarded)
        except ExecutionError:
            return self._refuse(
                identity, question, "execution_error",
                "La requête n'a pas pu être exécutée.", timings, start,
            )  # fmt: skip
        # Anti-inférence : le détecteur (hors PDP) ne lève jamais ; `ok` est toujours un booléen
        # explicite transmis au PDP, qui décide (ADR 0010).
        inference = self.inference.check(identity, guarded, now)
        governed = self.gateway.evaluate(
            DecisionRequest(
                identity, guarded.columns, guarded.aggregated, cohort, now,
                inference_ok=inference.ok,
            )  # fmt: skip
        )
        decision = governed.decision
        if decision.verdict is Verdict.DENIED:
            codes = tuple(dict.fromkeys(decision.violations + tuple(
                v for c in decision.columns for v in c.violations)))  # fmt: skip
            timings["total"] = time.perf_counter() - start
            code, message = "pdp_denied", f"Accès refusé par la politique : {_explain(codes)}."
            if "inference" in decision.violations:
                conflict = inference.conflict
                self._event(
                    identity, "inference_block",
                    {"question": question[:MAX_QUESTION], "reason": inference.reason,
                     "pdp_audit_seq": governed.audit_seq,
                     "diff": conflict.diff if conflict else None,
                     "with_audit_seq": conflict.with_audit_seq if conflict else None},
                )  # fmt: skip
                if inference.reason == UNAVAILABLE:
                    code = "inference_indisponible"
                    message += " Le contrôle anti-inférence est indisponible : réessayez plus tard."
                else:
                    code = "inference_bloquee"
            return Answer(
                "refused", code, message,
                verdict=decision.verdict.name, audit_seq=governed.audit_seq, timings=timings,
                used_columns=guarded.columns,
            )

        # 6. Exécution et contrôle de sortie
        t = time.perf_counter()
        try:
            result = self.executor.run(guarded)
        except OutputBlocked:
            return self._refuse(
                identity, question, "k_anonymity_sortie",
                "Résultat bloqué : moins de 15 clients dans un groupe.", timings, start,
            )  # fmt: skip
        except ExecutionError:
            return self._refuse(
                identity, question, "execution_error",
                "La requête n'a pas pu être exécutée.", timings, start,
            )  # fmt: skip
        timings["execution"] = time.perf_counter() - t
        # Les groupes libérés alimentent l'historique AVANT de rendre les données : si l'écriture
        # échoue, rien n'est retourné (fail-closed). Une requête refusée n'y entre jamais.
        try:
            self.inference.release(identity, governed.audit_seq, inference, now)
        except Exception:
            return self._refuse(
                identity, question, "inference_indisponible",
                "Le contrôle anti-inférence est indisponible : réessayez plus tard.",
                timings, start,
            )  # fmt: skip
        self._event(
            identity, "sql_executed",
            {"sql": guarded.display_sql, "rows": len(result.rows), "cohort": result.cohort,
             "pdp_audit_seq": governed.audit_seq},
        )  # fmt: skip
        message = self._message(len(result.rows), subs)
        chart = None
        if intent.chart != "none":
            try:
                chart = build_chart(
                    intent.chart, result.columns, result.rows, result.cohorts,
                    k=self.policy.k, aggregated=guarded.aggregated,
                )  # fmt: skip
            except ChartBlocked as exc:  # le tableau reste libérable, pas le graphique
                self._event(
                    identity, "chart_block",
                    {"question": question[:MAX_QUESTION], "code": exc.code},
                )  # fmt: skip
                message += f" Graphique non généré ({exc.code})."
        timings["total"] = time.perf_counter() - start
        return Answer(
            "answered", "ok", message,
            columns=result.columns, rows=tuple(result.rows), display_sql=guarded.display_sql,
            used_columns=guarded.columns, substitutions=subs, chart=chart,
            verdict=decision.verdict.name, audit_seq=governed.audit_seq, timings=timings,
        )  # fmt: skip

    # -- glossaire (RAG sécurisé) ----------------------------------------------------------------
    def _ask_glossary(self, identity, question, timings, start) -> Answer:
        """RAG : portée MLS du PDP -> recherche sous RLS -> contrôle final -> synthèse (LLM)."""
        unavailable = "La recherche documentaire n'est pas disponible."
        if self.rag is None:
            return self._refuse(
                identity, question, "glossaire_indisponible", unavailable, timings, start
            )
        t = time.perf_counter()
        try:
            passages = self.rag.search(identity, question, self.clock())
        except RagDenied:
            return self._refuse(
                identity, question, "documents_non_autorises",
                "Aucun document n'est accessible à votre profil.", timings, start,
            )  # fmt: skip
        except RagLeak as exc:  # alerte : le stockage a rendu un extrait hors portée
            self._event(
                identity, "rag_leak_blocked",
                {"question": question[:MAX_QUESTION], "detail": str(exc)},
            )  # fmt: skip
            return self._refuse(
                identity, question, "rag_fuite_bloquee",
                "La recherche documentaire a été bloquée par le contrôle de sécurité.", timings,
                start,
            )  # fmt: skip
        except LlmError:
            return self._error(identity, question, "llm_indisponible", timings, start)
        except Exception:  # base documentaire indisponible : fail-closed
            return self._refuse(
                identity, question, "glossaire_indisponible", unavailable, timings, start
            )
        timings["rag"] = time.perf_counter() - t
        seq = self._event(
            identity, "rag_search",
            {"question": question[:MAX_QUESTION], "doc_ids": [p.doc_id for p in passages]},
        )  # fmt: skip
        if not passages:
            timings["total"] = time.perf_counter() - start
            return Answer(
                "answered", "aucun_document",
                "Aucun document de votre périmètre ne répond à cette question.",
                audit_seq=seq, timings=timings,
            )  # fmt: skip
        try:
            text = synthesize(self.llm, question, passages)
        except LlmError:
            return self._error(identity, question, "llm_indisponible", timings, start)
        sources = tuple(dict.fromkeys(Source(p.doc_id, p.title) for p in passages))
        timings["total"] = time.perf_counter() - start
        return Answer("answered", "ok", text, sources=sources, audit_seq=seq, timings=timings)

    # -- cas particuliers ---------------------------------------------------------------------
    def _error(self, identity, question, code, timings, start) -> Answer:
        seq = self._event(identity, "copilot_refusal", {"question": question, "code": code})
        timings["total"] = time.perf_counter() - start
        return Answer(
            "error", code, "Le moteur de langage est indisponible : réessayez plus tard.",
            audit_seq=seq, timings=timings,
        )

    def _refuse_needs(self, identity, question, intent, opt, now, timings, start) -> Answer:
        probe = decide_fast(
            DecisionRequest(
                identity, intent.columns, intent.aggregated, self.policy.k, now,
                inference_ok=True,  # sonde provisoire, comme la cohorte (refus pour besoins)
            ),
            self.policy, self.catalog,
        )  # décision PDP sur les colonnes demandées (cohorte provisoire = k)
        unmet = []
        if opt.violations:
            codes = opt.violations
            unmet = [UnmetNeed(c, codes, _explain(codes)) for c in intent.columns]
        else:
            by_column = {c.column: c.violations for c in probe.columns}
            names = opt.unmet_needs or intent.columns  # sélection vide sans besoin explicite
            unmet = [UnmetNeed(c, by_column[c], _explain(by_column[c])) for c in names]
        detail = " ; ".join(f"{u.column} : {u.explanation}" for u in unmet)
        seq = self._event(
            identity, "copilot_refusal",
            {"question": question, "code": "besoin_non_satisfait",
             "provisional_cohort": True, "probe": probe.to_dict()},
        )  # fmt: skip
        timings["total"] = time.perf_counter() - start
        return Answer(
            "refused", "besoin_non_satisfait",
            "Question refusée : certaines colonnes nécessaires ne vous sont pas accessibles "
            f"({detail}).",
            unmet=tuple(unmet), verdict=Verdict.DENIED.name, audit_seq=seq, timings=timings,
        )  # fmt: skip

    @staticmethod
    def _message(n_rows: int, subs: tuple[Substitution, ...]) -> str:
        text = f"Réponse calculée ({n_rows} ligne(s))."
        for s in subs:
            text += (
                f" Attention : la colonne « {s.wanted} » ne vous est pas accessible ; elle a été "
                f"remplacée par « {s.used} » (couverture {s.quality:.0%})."
            )
        return text
