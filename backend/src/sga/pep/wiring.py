"""Assemblage du pipeline depuis l'environnement (utilisé par l'API)."""

from __future__ import annotations

from functools import lru_cache

from neo4j import Driver

from sga.audit.store import PgAuditStore
from sga.graph.client import get_driver
from sga.graph.history import GraphHistory
from sga.graph.inference_store import GraphReleaseHistory
from sga.llm.client import OllamaClient
from sga.llm.embed import OllamaEmbedder
from sga.pdp import DEFAULT_POLICY
from sga.pep.gateway import GovernanceGateway
from sga.pep.pipeline import CopilotPipeline
from sga.settings import get_settings
from sga.tools.executor import SqlExecutor
from sga.tools.inference import InferenceDetector
from sga.tools.inference_pg import PgGroupSource
from sga.tools.rag import RagService
from sga.tools.rag_pg import PgPassageStore


def build_inference_detector(driver: Driver, dsn: str) -> InferenceDetector:
    """Détecteur d'attaques par différence : groupes lus sous `sga_inference`, historique Neo4j."""
    source = PgGroupSource(dsn)
    return InferenceDetector(source, GraphReleaseHistory(driver), k=DEFAULT_POLICY.k)


def build_rag_service(dsn: str) -> RagService:
    """RAG : embeddings Ollama, recherche sous `sga_rag_reader` (row-level security)."""
    return RagService(OllamaEmbedder(), PgPassageStore(dsn))


@lru_cache
def get_pipeline() -> CopilotPipeline:
    settings = get_settings()  # lève SettingsError : pas de pipeline sans secrets valides
    executor = SqlExecutor(settings.app_reader_dsn)
    audit = PgAuditStore(settings.audit_writer_dsn)
    driver = get_driver()
    gateway = GovernanceGateway(audit, GraphHistory(driver))
    return CopilotPipeline(
        OllamaClient(), executor, gateway, build_inference_detector(driver, settings.inference_dsn),
        hmac_key=settings.pseudo_hmac_key, rag=build_rag_service(settings.rag_dsn),
    )  # fmt: skip

