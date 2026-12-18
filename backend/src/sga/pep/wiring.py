"""Assemblage du pipeline depuis l'environnement (utilisé par l'API)."""

from __future__ import annotations

import os
from functools import lru_cache

from neo4j import Driver

from sga.audit.store import PgAuditStore
from sga.graph.client import get_driver
from sga.graph.history import GraphHistory
from sga.graph.identity_store import GraphIdentityStore
from sga.graph.inference_store import GraphReleaseHistory
from sga.iam.hr_rules import KNOWN_DIRECTIONS
from sga.iam.hr_service import HrService
from sga.iam.keycloak_admin import KeycloakAdmin
from sga.iam.midpoint import MidpointClient
from sga.iam.models import Role
from sga.iam.provisioning import Provisioner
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


HR_ACTOR = ("sga-hr", "HR_Service")  # acteur d'audit des instructions RH (hors des 5 profils)


def build_provisioner(driver: Driver) -> Provisioner:
    midpoint_password, provisioning_secret = get_settings().require_hr()
    midpoint = MidpointClient(
        os.environ.get("SGA_MIDPOINT_URL", "http://localhost:8090/midpoint"),
        os.environ.get("SGA_MIDPOINT_USER", "administrator"),
        midpoint_password,
    )
    midpoint.ensure_catalog([r.value for r in Role], sorted(KNOWN_DIRECTIONS))
    keycloak = KeycloakAdmin(
        os.environ.get("SGA_KEYCLOAK_URL", "http://localhost:8080"),
        provisioning_secret,
    )
    return Provisioner(midpoint, keycloak, GraphIdentityStore(driver))


@lru_cache
def get_hr_service() -> HrService:
    driver = get_driver()
    audit = PgAuditStore(get_settings().audit_writer_dsn)
    gateway = GovernanceGateway(audit)

    def record(kind, payload):
        return gateway.record_actor_event(*HR_ACTOR, kind, payload)

    return HrService(OllamaClient(), build_provisioner(driver), record)
