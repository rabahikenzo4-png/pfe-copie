"""CLI du journal d'audit : `python -m sga.audit verify|head [--dsn DSN] [--expect-head HASH]`.

Le DSN se lit dans `--dsn` ou `SGA_AUDITOR_DSN` (rôle sga_auditor, lecture seule).
Codes de sortie : 0 intact, 1 altération détectée, 2 erreur de configuration ou de connexion.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Iterable
from typing import TextIO

from sga.audit.chain import Entry, verify_chain


def run(command: str, entries: Iterable[Entry], expect_head: str | None, out: TextIO) -> int:
    result = verify_chain(entries, expect_head if command == "verify" else None)
    if command == "head":
        print(f"{result.entries} {result.head}", file=out)
        return 0 if result.ok else 1
    if result.ok:
        print(f"OK : {result.entries} entrées, tête={result.head}", file=out)
        return 0
    where = f" à seq={result.broken_seq}" if result.broken_seq is not None else ""
    print(f"ALTÉRATION détectée{where} : {result.error}", file=out)
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m sga.audit")
    ap.add_argument("command", choices=["verify", "head"])
    ap.add_argument("--dsn", default=os.environ.get("SGA_AUDITOR_DSN"))
    ap.add_argument("--expect-head", help="hash de tête conservé hors de la base")
    args = ap.parse_args(argv)
    if not args.dsn:
        print("DSN manquant : --dsn ou SGA_AUDITOR_DSN", file=sys.stderr)
        return 2

    import psycopg

    from sga.audit.store import PgAuditStore

    try:
        return run(args.command, PgAuditStore(args.dsn).entries(), args.expect_head, sys.stdout)
    except psycopg.Error as exc:
        print(f"Erreur PostgreSQL : {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
