"""Catalogue des colonnes (sensibilité, compartiment) lu depuis Neo4j pour le PDP."""

from __future__ import annotations

from neo4j import Driver

from sga.pdp.model import ColumnMeta, Compartment


def load_catalog(driver: Driver) -> dict[str, ColumnMeta]:
    with driver.session() as session:
        rows = session.run(
            "MATCH (c:Column) RETURN c.name AS name, c.rank AS rank, c.compartment AS comp"
        )
        catalog = {
            row["name"]: ColumnMeta(int(row["rank"]), Compartment[row["comp"]]) for row in rows
        }
    if not catalog:
        raise RuntimeError("catalogue vide : le graphe n'est pas amorcé (python -m sga.graph seed)")
    return catalog
