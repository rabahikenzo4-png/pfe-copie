"""Assemblage du pipeline depuis l'environnement (utilisé par l'API)."""

from __future__ import annotations

import os
from functools import lru_cache

from sga.audit.store import PgAuditStore
from sga.graph.client import get_driver
from sga.graph.history import GraphHistory
from sga.llm.client import OllamaClient
from sga.pep.gateway import GovernanceGateway
from sga.pep.pipeline import CopilotPipeline
from sga.tools.executor import SqlExecutor

DEFAULT_APP_READER_DSN = "postgresql://sga_app_reader:change-me@localhost:5432/sga"
DEFAULT_AUDIT_WRITER_DSN = "postgresql://sga_audit_writer:change-me@localhost:5432/sga"


@lru_cache
def get_pipeline() -> CopilotPipeline:
    executor = SqlExecutor(os.environ.get("SGA_APP_READER_DSN", DEFAULT_APP_READER_DSN))
    audit = PgAuditStore(os.environ.get("SGA_AUDIT_WRITER_DSN", DEFAULT_AUDIT_WRITER_DSN))
    gateway = GovernanceGateway(audit, GraphHistory(get_driver()))
    return CopilotPipeline(
        OllamaClient(), executor, gateway, hash_salt=os.environ.get("SGA_HASH_SALT", "dev-salt")
    )
