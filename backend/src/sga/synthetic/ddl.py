"""Génère `infra/postgres/init/04_ref_colonnes.sql` depuis le dictionnaire des 39 variables.

Usage : python -m sga.synthetic.ddl
"""

from __future__ import annotations

from pathlib import Path

from sga.synthetic.columns import COLUMNS

TARGET = Path(__file__).resolve().parents[4] / "infra" / "postgres" / "init" / "04_ref_colonnes.sql"


def _q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def ref_colonnes_sql() -> str:
    lines = [
        "-- GÉNÉRÉ par `python -m sga.synthetic.ddl` depuis columns.py : ne pas éditer.",
        "INSERT INTO ref_colonnes",
        "  (num, colonne, libelle_metier, type_metier, sensibilite, description, table_source)",
        "VALUES",
    ]
    rows = [
        f"  ({c.num}, {_q(c.name)}, {_q(c.label)}, {_q(c.kind)}, {_q(c.sensitivity)}, "
        f"{_q(c.description)}, {_q(c.table)})"
        for c in COLUMNS
    ]
    return "\n".join(lines) + "\n" + ",\n".join(rows) + ";\n"


if __name__ == "__main__":
    TARGET.write_text(ref_colonnes_sql(), encoding="utf-8", newline="\n")
    print(f"écrit : {TARGET}")
