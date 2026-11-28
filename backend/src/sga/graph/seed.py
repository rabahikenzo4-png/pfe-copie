"""Amorçage idempotent du graphe depuis la politique du PDP et le dictionnaire des 39 variables.

Le graphe est une *projection* en lecture seule de la politique (ADR 0007) : les relations
`CAN_ACCESS` sont entièrement regénérées à chaque amorçage. Le script `seed.cypher` est produit
par le même code (`python -m sga.graph seed --write-cypher`).
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from neo4j import Driver

from sga.iam.models import ROLE_DIRECTION, ROLE_MLS, Role
from sga.pdp.model import Access
from sga.pdp.policy import DEFAULT_CATALOG, DEFAULT_POLICY, Policy
from sga.synthetic.columns import COLUMNS

TARGET = Path(__file__).resolve().parents[4] / "infra" / "neo4j" / "seed" / "seed.cypher"

CONSTRAINTS = [
    "CREATE CONSTRAINT role_name IF NOT EXISTS FOR (r:Role) REQUIRE r.name IS UNIQUE",
    "CREATE CONSTRAINT direction_name IF NOT EXISTS FOR (d:Direction) REQUIRE d.name IS UNIQUE",
    "CREATE CONSTRAINT column_name IF NOT EXISTS FOR (c:Column) REQUIRE c.name IS UNIQUE",
    "CREATE CONSTRAINT user_sub IF NOT EXISTS FOR (u:User) REQUIRE u.sub IS UNIQUE",
    "CREATE CONSTRAINT query_seq IF NOT EXISTS FOR (q:Query) REQUIRE q.audit_seq IS UNIQUE",
]


def lit(value: Any) -> str:
    """Littéral Cypher (chaînes, entiers, listes, maps)."""
    if isinstance(value, str):
        return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"
    if isinstance(value, list):
        return "[" + ", ".join(lit(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {lit(v)}" for k, v in value.items()) + "}"
    return str(value)


def column_rows() -> list[dict[str, Any]]:
    return [
        {
            "name": c.name, "num": c.num, "label": c.label, "kind": c.kind, "table": c.table,
            "sensitivity": c.sensitivity, "rank": DEFAULT_CATALOG[c.name].rank,
            "compartment": DEFAULT_CATALOG[c.name].compartment.name,
        }
        for c in COLUMNS
    ]  # fmt: skip


def role_rows(policy: Policy = DEFAULT_POLICY) -> list[dict[str, Any]]:
    return [
        {
            "name": r.value, "mls": ROLE_MLS[r].value, "direction": ROLE_DIRECTION[r],
            "compartment": policy.clearance[r][0].name, "clearance_rank": policy.clearance[r][1],
        }
        for r in Role
    ]  # fmt: skip


def access_edges(policy: Policy = DEFAULT_POLICY) -> list[dict[str, str]]:
    """Projection de la matrice RBAC : une relation par couple (rôle, colonne) non refusé."""
    return [
        {"role": r.value, "column": c.name, "mode": policy.mode(r, c.name).name}
        for r in Role
        for c in COLUMNS
        if policy.mode(r, c.name) is not Access.DENIED
    ]


def build_statements(policy: Policy = DEFAULT_POLICY) -> list[str]:
    directions = sorted(set(ROLE_DIRECTION.values()))
    return [
        *CONSTRAINTS,
        f"UNWIND {lit(directions)} AS name MERGE (:Direction {{name: name}})",
        f"UNWIND {lit(column_rows())} AS c MERGE (col:Column {{name: c.name}}) "
        "SET col.num = c.num, col.label = c.label, col.kind = c.kind, col.table = c.table, "
        "col.sensitivity = c.sensitivity, col.rank = c.rank, col.compartment = c.compartment",
        f"UNWIND {lit(role_rows(policy))} AS r MERGE (role:Role {{name: r.name}}) "
        "SET role.mls = r.mls, role.compartment = r.compartment, "
        "role.clearance_rank = r.clearance_rank "
        "WITH role, r MATCH (d:Direction {name: r.direction}) MERGE (role)-[:BELONGS_TO]->(d)",
        "MATCH (:Role)-[a:CAN_ACCESS]->(:Column) DELETE a",
        f"UNWIND {lit(access_edges(policy))} AS a "
        "MATCH (r:Role {name: a.role}) MATCH (c:Column {name: a.column}) "
        "MERGE (r)-[x:CAN_ACCESS]->(c) SET x.mode = a.mode",
    ]


def render_cypher(policy: Policy = DEFAULT_POLICY) -> str:
    header = "// GÉNÉRÉ par `python -m sga.graph seed --write-cypher` : ne pas éditer.\n"
    return header + ";\n".join(build_statements(policy)) + ";\n"


def seed(driver: Driver, policy: Policy = DEFAULT_POLICY) -> int:
    statements = build_statements(policy)
    with driver.session() as session:
        for statement in statements:
            session.run(statement).consume()
    return len(statements)


def access_projection(driver: Driver) -> Mapping[tuple[str, str], str]:
    """Relations CAN_ACCESS lues depuis le graphe : {(rôle, colonne): mode}."""
    with driver.session() as session:
        rows = session.run(
            "MATCH (r:Role)-[a:CAN_ACCESS]->(c:Column) RETURN r.name AS r, c.name AS c, a.mode AS m"
        )
        return {(row["r"], row["c"]): row["m"] for row in rows}
