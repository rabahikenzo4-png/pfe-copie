"""Connexion Neo4j (paramètres par variables d'environnement)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from neo4j import Driver, GraphDatabase

from sga.settings import require_secret


@dataclass(frozen=True)
class GraphSettings:
    uri: str = field(default_factory=lambda: os.environ.get("SGA_NEO4J_URI", "bolt://localhost:7687"))
    user: str = field(default_factory=lambda: os.environ.get("SGA_NEO4J_USER", "neo4j"))
    password: str = field(default_factory=lambda: require_secret("SGA_NEO4J_PASSWORD"))


def get_driver(settings: GraphSettings | None = None) -> Driver:
    s = settings or GraphSettings()
    return GraphDatabase.driver(s.uri, auth=(s.user, s.password))
