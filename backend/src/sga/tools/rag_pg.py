"""Adaptateur PostgreSQL du RAG : ingestion (rôle interne) et recherche sous RLS (ADR 0010).

La recherche s'exécute sous `sga_rag_reader` : la portée calculée par le PDP est passée en
paramètres de session (`set_config(..., true)`, équivalent de SET LOCAL) ; la politique RLS ne
laisse voir que les extraits du compartiment et du rang autorisés (aucun paramètre => aucune ligne).
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence

import psycopg

from sga.pdp import DocScope
from sga.tools.rag import Doc, Embedder, Passage, chunk_text, vector_literal
from sga.tools.rag_corpus import DOCS as _CORPUS

TITLES = {d.doc_id: d.title for d in _CORPUS}  # le lecteur n'a pas accès à `rag_documents`

_SEARCH = """
SELECT c.doc_id, c.ord, c.content, c.compartment, c.rank,
       1 - (c.embedding <=> %(v)s::vector) AS score
FROM rag_chunks c
ORDER BY c.embedding <=> %(v)s::vector
LIMIT %(n)s
"""


class PgPassageStore:
    """`role` : rôle SET LOCAL (tests avec un super-utilisateur) ; en production le DSN est celui
    de `sga_rag_reader`, sans accès à `rag_documents` (le titre n'est donc pas lu ici)."""

    def __init__(self, dsn: str, *, role: str | None = None, timeout_ms: int = 5000) -> None:
        self.dsn, self.role, self.timeout_ms = dsn, role, timeout_ms

    def search(self, scope: DocScope, vector: Sequence[float], limit: int) -> list[Passage]:
        with psycopg.connect(self.dsn, connect_timeout=3) as conn:
            conn.read_only = True
            with conn.transaction():
                conn.execute(f"SET LOCAL statement_timeout = {int(self.timeout_ms)}")
                if self.role:
                    conn.execute(f"SET LOCAL ROLE {self.role}")
                conn.execute(
                    "SELECT set_config('sga.rag_compartment', %s, true), "
                    "set_config('sga.rag_max_rank', %s, true)",
                    (str(int(scope.compartment)), str(int(scope.max_rank))),
                )
                rows = conn.execute(_SEARCH, {"v": vector_literal(vector), "n": limit}).fetchall()
        return [
            Passage(d, TITLES.get(d, d), o, text, comp, rk, float(s))
            for d, o, text, comp, rk, s in rows
        ]


def ingest(dsn: str, embedder: Embedder, docs: Sequence[Doc], *, role: str | None = None) -> int:
    """Remplace tout le corpus (idempotent). Retourne le nombre d'extraits. Rôle interne."""
    pieces = [(d, i, text) for d in docs for i, text in enumerate(chunk_text(d.body))]
    vectors = embedder.embed([t for _, _, t in pieces], "document")
    with psycopg.connect(dsn, connect_timeout=3) as conn, conn.transaction():
        if role:
            conn.execute(f"SET LOCAL ROLE {role}")
        conn.execute("DELETE FROM rag_documents")  # cascade sur rag_chunks
        for d in docs:
            conn.execute(
                "INSERT INTO rag_documents (doc_id, title, compartment, rank, body) "
                "VALUES (%s, %s, %s, %s, %s)",
                (d.doc_id, d.title, d.compartment, d.rank, d.body),
            )
        for (d, i, text), vec in zip(pieces, vectors, strict=True):
            conn.execute(
                "INSERT INTO rag_chunks (doc_id, ord, content, compartment, rank, embedding) "
                "VALUES (%s, %s, %s, %s, %s, %s::vector)",
                (d.doc_id, i, text, d.compartment, d.rank, vector_literal(vec)),
            )
    return len(pieces)


def main(argv: list[str] | None = None) -> int:
    from sga.llm.embed import OllamaEmbedder
    from sga.tools.rag_corpus import DOCS

    ap = argparse.ArgumentParser(prog="python -m sga.tools.rag_pg")
    ap.add_argument("--dsn", default=os.environ.get("SGA_RAG_WRITER_DSN"))
    args = ap.parse_args(argv)
    if not args.dsn:
        print("DSN manquant : --dsn ou SGA_RAG_WRITER_DSN (rôle sga_rag_writer)", file=sys.stderr)
        return 2
    n = ingest(args.dsn, OllamaEmbedder(), DOCS)
    print(f"{len(DOCS)} documents, {n} extraits ingérés")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
