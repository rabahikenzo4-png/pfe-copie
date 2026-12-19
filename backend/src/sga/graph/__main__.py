"""CLI du graphe : `python -m sga.graph seed` amorce le graphe sémantique (idempotent)."""

from __future__ import annotations

import argparse

from sga.graph.client import get_driver


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m sga.graph")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("seed", help="amorce le graphe sémantique (idempotent)")
    ap.parse_args(argv)

    from sga.graph.semantique import amorcer
    from sga.pdp.acces.matrice import charger_matrice
    from sga.semantique.modele import charger_modele

    driver = get_driver()
    try:
        marque = amorcer(driver, charger_modele(), charger_matrice())
        print(f"graphe sémantique amorcé ({marque})")
        return 0
    finally:
        driver.close()


if __name__ == "__main__":
    raise SystemExit(main())
