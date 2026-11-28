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
from sga.tools.executor import SqlExecutor
from sga.tools.inference import InferenceDetector
from sga.tools.inference_pg import PgGroupSource
from sga.tools.rag import RagService
from sga.tools.rag_pg import PgPassageStore

DEFAULT_APP_READER_DSN = "postgresql://sga_app_reader:change-me@localhost:5432/sga"
DEFAULT_AUDIT_WRITER_DSN = "postgresql://sga_audit_writer:change-me@localhost:5432/sga"
DEFAULT_INFERENCE_DSN = "postgresql://sga_inference:change-me@localhost:5432/sga"
DEFAULT_RAG_DSN = "postgresql://sga_rag_reader:change-me@localhost:5432/sga"


def build_inference_detector(driver: Driver) -> InferenceDetector:
    """Détecteur d'attaques par différence : groupes lus sous `sga_inference`, historique Neo4j."""
    source = PgGroupSource(os.environ.get("SGA_INFERENCE_DSN", DEFAULT_INFERENCE_DSN))
    return InferenceDetector(source, GraphReleaseHistory(driver), k=DEFAULT_POLICY.k)


def build_rag_service() -> RagService:
    """RAG : embeddings Ollama, recherche sous `sga_rag_reader` (row-level security)."""
    store = PgPassageStore(os.environ.get("SGA_RAG_DSN", DEFAULT_RAG_DSN))
    return RagService(OllamaEmbedder(), store)


@lru_cache
def get_pipeline() -> CopilotPipeline:
    executor = SqlExecutor(os.environ.get("SGA_APP_READER_DSN", DEFAULT_APP_READER_DSN))
    audit = PgAuditStore(os.environ.get("SGA_AUDIT_WRITER_DSN", DEFAULT_AUDIT_WRITER_DSN))
    driver = get_driver()
    gateway = GovernanceGateway(audit, GraphHistory(driver))
    return CopilotPipeline(
        OllamaClient(), executor, gateway, build_inference_detector(driver),
        hash_salt=os.environ.get("SGA_HASH_SALT", "dev-salt"), rag=build_rag_service(),
    )  # fmt: skip


HR_ACTOR = ("sga-hr", "HR_Service")  # acteur d'audit des instructions RH (hors des 5 profils)


def build_provisioner(driver: Driver) -> Provisioner:
    midpoint = MidpointClient(
        os.environ.get("SGA_MIDPOINT_URL", "http://localhost:8090/midpoint"),
        os.environ.get("SGA_MIDPOINT_USER", "administrator"),
        os.environ.get("SGA_MIDPOINT_PASSWORD", "Change-me-1"),
    )
    midpoint.ensure_catalog([r.value for r in Role], sorted(KNOWN_DIRECTIONS))
    keycloak = KeycloakAdmin(
        os.environ.get("SGA_KEYCLOAK_URL", "http://localhost:8080"),
        os.environ.get("SGA_PROVISIONING_SECRET", "change-me-prov"),
    )
    return Provisioner(midpoint, keycloak, GraphIdentityStore(driver))


@lru_cache
def get_hr_service() -> HrService:
    driver = get_driver()
    audit = PgAuditStore(os.environ.get("SGA_AUDIT_WRITER_DSN", DEFAULT_AUDIT_WRITER_DSN))
    gateway = GovernanceGateway(audit)

    def record(kind, payload):
        return gateway.record_actor_event(*HR_ACTOR, kind, payload)

    return HrService(OllamaClient(), build_provisioner(driver), record)
