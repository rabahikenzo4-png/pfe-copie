"""Générateur de graphiques : déterminisme, blocage sous k = 15, 100 % des branches."""

import json
from datetime import date
from decimal import Decimal

import pytest

from sga.tools.chart import KINDS, MAX_POINTS, ChartBlocked, build_chart

K = 15
COLS = ("libelle_segment", "n", "taux")
ROWS = [("Premium", 20, Decimal("0.5")), ("Jeunes", 39, Decimal("0.25"))]


def chart(kind="bar", columns=COLS, rows=ROWS, cohorts=(20, 39), aggregated=True):
    return build_chart(kind, columns, rows, cohorts, k=K, aggregated=aggregated)


def blocked(**kw):
    with pytest.raises(ChartBlocked) as exc:
        chart(**kw)
    return exc.value.code


def test_barres_et_courbes_une_serie_par_colonne_numerique():
    for kind in ("bar", "line"):
        option = chart(kind)
        assert option["xAxis"] == {"type": "category", "name": "libelle_segment",
                                   "data": ["Premium", "Jeunes"]}  # fmt: skip
        assert [(s["name"], s["type"], s["data"]) for s in option["series"]] == [
            ("n", kind, [20, 39]), ("taux", kind, [0.5, 0.25]),
        ]  # fmt: skip
        assert option["legend"]["data"] == ["n", "taux"]
        json.dumps(option)  # sérialisable (Decimal converti)


def test_secteurs_premiere_serie_numerique_seulement():
    option = chart("pie")
    assert option["series"] == [
        {"name": "n", "type": "pie", "data": [{"name": "Premium", "value": 20},
                                              {"name": "Jeunes", "value": 39}]},
    ]  # fmt: skip
    assert "xAxis" not in option
    json.dumps(option)


def test_deterministe():
    assert chart() == chart() and json.dumps(chart("pie")) == json.dumps(chart("pie"))


def test_libelles_non_textuels_et_colonnes_non_numeriques_ignorees():
    rows = [(date(2026, 1, 1), 20, "a", True), (date(2026, 2, 1), 30, "b", False)]
    option = chart("bar", ("mois", "n", "txt", "flag"), rows, (20, 30))
    assert option["xAxis"]["data"] == ["2026-01-01", "2026-02-01"]
    assert [s["name"] for s in option["series"]] == ["n"]  # texte et booléens exclus


def test_bloque_si_un_groupe_compte_moins_de_15_clients():
    assert blocked(cohorts=(14, 39)) == "chart_cohorte_insuffisante"
    assert blocked(cohorts=(20, 0)) == "chart_cohorte_insuffisante"
    assert chart(cohorts=(15, 15))  # 15 : accepté (borne incluse)


def test_bloque_si_cohortes_absentes_ou_incompletes():
    assert blocked(cohorts=()) == "chart_cohorte_insuffisante"
    assert blocked(cohorts=(20, None)) == "chart_cohorte_insuffisante"
    assert blocked(cohorts=(20,)) == "chart_cohorte_insuffisante"
    assert blocked(cohorts=(20, 39, 50)) == "chart_cohorte_insuffisante"


def test_bloque_resultat_non_agrege_jamais_de_points_individuels():
    assert blocked(aggregated=False) == "chart_non_agrege"


def test_bloque_autres_anomalies():
    assert blocked(kind="scatter") == "chart_type_inconnu"
    assert blocked(rows=[], cohorts=()) == "chart_vide"
    assert blocked(columns=("libelle_segment",), rows=[("a",), ("b",)]) == "chart_sans_serie"
    many = [(f"g{i}", 20) for i in range(MAX_POINTS + 1)]
    code = blocked(columns=("g", "n"), rows=many, cohorts=[20] * len(many))
    assert code == "chart_trop_de_points"


def test_types_pris_en_charge():
    assert KINDS == ("bar", "line", "pie")


def test_serie_avec_valeur_manquante_ecartee_les_autres_conservees():
    option = chart("bar", ("a", "x", "y"), [("p", None, 1), ("q", 2, 3)], (20, 20))
    assert [s["name"] for s in option["series"]] == ["y"]
