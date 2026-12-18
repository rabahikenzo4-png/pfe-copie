"""CLI du graphe : `python -m sga.graph seed [--write-cypher] | rebuild-history [--dsn DSN]`."""

from __future__ import annotations

import argparse
import os
import sys

from sga.graph import seed as seed_mod
from sga.graph.client import get_driver


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m sga.graph")
    sub = ap.add_subparsers(dest="command", required=True)
    p_seed = sub.add_parser("seed", help="amorce le graphe (idempotent)")
    p_seed.add_argument("--write-cypher", action="store_true", help="écrit seed.cypher et quitte")
    p_rebuild = sub.add_parser("rebuild-history", help="reconstruit l'historique depuis l'audit")
    p_rebuild.add_argument("--dsn", default=os.environ.get("SGA_AUDITOR_DSN"))
    args = ap.parse_args(argv)

    if args.command == "seed" and args.write_cypher:
        seed_mod.TARGET.write_text(seed_mod.render_cypher(), encoding="utf-8", newline="\n")
        print(f"écrit : {seed_mod.TARGET}")
        return 0

    driver = get_driver()
    try:
        if args.command == "seed":
            from sga.graph.semantique import amorcer
            from sga.pdp.acces.matrice import charger_matrice
            from sga.semantique.modele import charger_modele

            n = seed_mod.seed(driver)  # ancien graphe (Column, Role) : supprimé en P6.8
            marque = amorcer(driver, charger_modele(), charger_matrice())
            print(f"graphe amorcé ({n} instructions ; graphe sémantique {marque})")
            return 0
        if not args.dsn:
            print("DSN manquant : --dsn ou SGA_AUDITOR_DSN", file=sys.stderr)
            return 2
        from sga.audit.store import PgAuditStore
        from sga.graph.history import GraphHistory

        n = GraphHistory(driver).rebuild(PgAuditStore(args.dsn).entries())
        print(f"historique reconstruit : {n} décisions")
        return 0
    finally:
        driver.close()


if __name__ == "__main__":
    raise SystemExit(main())
