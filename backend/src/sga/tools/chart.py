"""Générateur déterministe de graphiques ECharts (ADR 0010). Aucun LLM, aucune entrée-sortie.

Produit un objet d'options ECharts (JSON) pour barres / courbes / secteurs, **uniquement** pour un
résultat agrégé dont chaque ligne (point tracé) représente au moins `k` clients, la cohorte de
chaque ligne étant fournie par le serveur (colonne `__cohort`). Jamais de nuage de points
individuels. Toute anomalie (cohorte manquante ou < k, résultat non agrégé, trop de points, aucune
série numérique) bloque le graphique : fail-closed.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any

KINDS = ("bar", "line", "pie")
MAX_POINTS = 100


class ChartBlocked(Exception):  # noqa: N818 - nom métier
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float | Decimal) and not isinstance(value, bool)


def _number(value: Any) -> int | float:
    return float(value) if isinstance(value, Decimal) else value


def build_chart(
    kind: str,
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]],
    cohorts: Sequence[int | None],
    *,
    k: int,
    aggregated: bool,
) -> dict[str, Any]:
    """Options ECharts pour `rows` (1re colonne = libellé, autres colonnes numériques = séries)."""
    if kind not in KINDS:
        raise ChartBlocked("chart_type_inconnu")
    if not aggregated:
        raise ChartBlocked("chart_non_agrege")
    if not rows:
        raise ChartBlocked("chart_vide")
    if len(cohorts) != len(rows) or any(c is None or c < k for c in cohorts):
        raise ChartBlocked("chart_cohorte_insuffisante")
    if len(rows) > MAX_POINTS:
        raise ChartBlocked("chart_trop_de_points")
    series_columns = [
        j for j in range(1, len(columns)) if all(_is_number(row[j]) for row in rows)
    ]
    if not series_columns:
        raise ChartBlocked("chart_sans_serie")

    labels = [str(row[0]) for row in rows]
    if kind == "pie":
        j = series_columns[0]
        data = [
            {"name": label, "value": _number(row[j])}
            for label, row in zip(labels, rows, strict=True)
        ]
        return {
            "tooltip": {"trigger": "item"},
            "series": [{"name": columns[j], "type": "pie", "data": data}],
        }
    return {
        "tooltip": {"trigger": "axis"},
        "legend": {"data": [columns[j] for j in series_columns]},
        "xAxis": {"type": "category", "name": columns[0], "data": labels},
        "yAxis": {"type": "value"},
        "series": [
            {"name": columns[j], "type": kind, "data": [_number(row[j]) for row in rows]}
            for j in series_columns
        ],
    }
