"""sql_guard : acceptations, réécritures (masquage, HAVING, LIMIT) et refus un à un."""

import pytest

from sga.pdp.model import Access
from sga.tools.sql_guard import COHORT_ALIAS, MAX_SQL_LENGTH, GuardViolation, guard

from .helpers import AM, DS, PO, allowed_for

V = "v_clients_39_vars"


def code_of(sql, allowed=None, **kw):
    with pytest.raises(GuardViolation) as exc:
        guard(sql, allowed if allowed is not None else allowed_for(DS), **kw)
    return exc.value.code


def test_requete_agregee_having_limit_et_cohorte_injectes():
    g = guard(
        f"SELECT libelle_segment, COUNT(*) AS n FROM {V} GROUP BY libelle_segment ORDER BY n DESC",
        allowed_for(AM),
    )
    assert g.aggregated and g.columns == ("libelle_segment",)
    assert "HAVING COUNT(*) >= 15" in g.sql and g.sql.endswith("LIMIT 1000")
    assert g.sql.count(f"AS {COHORT_ALIAS}") == 1 and COHORT_ALIAS not in g.display_sql
    assert "HAVING COUNT(*) >= 15" in g.display_sql
    assert g.cohort_sql == (
        "SELECT COALESCE(MIN(g.c), 0) FROM (SELECT COUNT(*) AS c FROM v_clients_39_vars "
        "GROUP BY libelle_segment HAVING COUNT(*) >= 15) AS g"
    )


def test_having_de_l_utilisateur_est_parenthese_avec_or():
    g = guard(
        f"SELECT wilaya FROM {V} GROUP BY wilaya HAVING AVG(age) > 30 OR AVG(age) < 5",
        allowed_for(AM),
    )
    assert "HAVING (AVG(age) > 30 OR AVG(age) < 5) AND COUNT(*) >= 15" in g.sql


def test_agregat_sans_group_by_et_k_personnalise():
    g = guard(f"SELECT AVG(age) FROM {V}", allowed_for(AM), k=20)
    assert g.aggregated and "HAVING COUNT(*) >= 20" in g.sql


def test_requete_non_agregee_limit_plafonne_et_cohorte_par_comptage():
    g = guard(f"SELECT age, wilaya FROM {V} WHERE age > 30", allowed_for(DS))
    assert not g.aggregated and g.sql.endswith("LIMIT 1000") and COHORT_ALIAS not in g.sql
    assert g.cohort_sql == (
        "SELECT LEAST(COUNT(*), 1000) FROM v_clients_39_vars WHERE age > 30"
    )
    assert guard(f"SELECT age FROM {V} LIMIT 5", allowed_for(DS)).sql.endswith("LIMIT 5")
    big = guard(f"SELECT age FROM {V} LIMIT 999999", allowed_for(DS), max_rows=200)
    assert big.sql.endswith("LIMIT 200")
    assert "LEAST(COUNT(*), 200)" in big.cohort_sql
    no_where = guard(f"SELECT age FROM {V}", allowed_for(DS))
    assert "WHERE" not in no_where.cohort_sql


def test_masquage_radical_analyste_conserve_le_nom_de_colonne():
    g = guard(f"SELECT radical, age FROM {V}", allowed_for(AM))
    assert g.sql.startswith("SELECT '***' AS radical, age FROM")
    assert g.columns == ("radical", "age")
    assert "'***'" not in g.display_sql  # le SQL montrable n'est pas masqué


def test_masquage_dans_where_et_alias_et_casse():
    g = guard(f"SELECT RADICAL AS r FROM {V} WHERE radical = '12345678'", allowed_for(AM))
    assert "'***' AS r" in g.sql and "WHERE '***' = '12345678'" in g.sql
    assert g.columns == ("radical",)


def test_pseudonyme_radical_hmac_avec_cle_absente_du_sql_montrable():
    g = guard(f"SELECT radical, age FROM {V}", allowed_for(DS), hmac_key="s3l-1")
    assert "HMAC" in g.sql and "sha256" in g.sql and "s3l-1" in g.sql and "AS radical" in g.sql
    assert "SHA256(" not in g.sql  # plus de hachage simple (D4)
    assert "HMAC" not in g.display_sql and "s3l-1" not in g.display_sql
    assert "s3l-1" not in g.cohort_sql and "s3l-1" not in g.groups_sql


def test_cle_hmac_invalide_rejetee():
    with pytest.raises(ValueError, match="clé HMAC invalide"):
        guard(f"SELECT age FROM {V}", allowed_for(DS), hmac_key="x'; DROP TABLE y; --")


def test_group_by_rang_et_alias_resolus():
    g = guard(f"SELECT wilaya, COUNT(*) FROM {V} GROUP BY 1", allowed_for(AM))
    assert "GROUP BY wilaya" in g.sql
    g = guard(
        f"SELECT EXTRACT(YEAR FROM date_entree_relation) AS y, COUNT(*) FROM {V} GROUP BY y",
        allowed_for(AM),
    )
    assert "GROUP BY EXTRACT(YEAR FROM date_entree_relation)" in g.sql
    assert g.columns == ("date_entree_relation",)
    # Alias en seconde projection, colonne qualifiée et expression directe dans GROUP BY
    g = guard(f"SELECT COUNT(*), wilaya AS w FROM {V} GROUP BY w", allowed_for(AM))
    assert "GROUP BY wilaya" in g.sql
    g = guard(f"SELECT a.wilaya, COUNT(*) FROM {V} AS a GROUP BY a.wilaya", allowed_for(AM))
    assert "GROUP BY a.wilaya" in g.sql
    g = guard(
        f"SELECT age + 1, COUNT(*) FROM {V} GROUP BY age + 1", allowed_for(AM)
    )
    assert "GROUP BY age + 1" in g.sql


def test_group_by_invalide():
    assert code_of(f"SELECT wilaya FROM {V} GROUP BY 9") == "group_by_invalid"
    assert code_of(f"SELECT wilaya FROM {V} GROUP BY 0") == "group_by_invalid"
    assert code_of(f"SELECT wilaya FROM {V} GROUP BY 'x'") == "group_by_invalid"


def test_constructions_autorisees():
    sql = (
        f"SELECT CASE WHEN age < 30 THEN 'jeune' ELSE 'autre' END AS t, COUNT(*) AS n, "
        f"ROUND(AVG(CAST(top_carte AS DECIMAL(10, 2))), 2) AS taux, COUNT(DISTINCT wilaya) AS w, "
        f"MIN(age), MAX(age), SUM(pack), ABS(AVG(age) - 40) FROM {V} "
        f"WHERE age BETWEEN 18 AND 80 AND wilaya LIKE 'A%' AND libelle_segment ILIKE 'p%' "
        f"AND pack IS NOT NULL AND NOT (top_carte = 1 AND age <> 50) AND age >= -1 "
        f"AND wilaya IN ('Alger', 'Oran') AND age * 2 - 1 + 4 / 2 > 0 AND appli = TRUE "
        f"GROUP BY 1 ORDER BY n DESC, t"
    )
    g = guard(sql, allowed_for(DS))
    assert g.aggregated and set(g.columns) >= {"age", "wilaya", "pack", "top_carte"}


def test_qualifieurs_de_table():
    assert guard(f"SELECT a.age FROM {V} AS a WHERE a.age > 3", allowed_for(AM)).columns == ("age",)
    assert guard(f"SELECT {V}.age FROM {V}", allowed_for(AM)).columns == ("age",)
    assert code_of(f"SELECT b.age FROM {V} AS a", allowed_for(AM)) == "column_qualifier_not_allowed"
    assert code_of(f"SELECT x.y.age FROM {V}", allowed_for(AM)) == "column_qualifier_not_allowed"
    assert code_of(f"SELECT a.n FROM {V} AS a", allowed_for(AM)) == "unknown_column"


def test_alias_reserves_ou_en_collision():
    assert code_of(f"SELECT AVG(age) AS age FROM {V}", allowed_for(AM)) == "alias_not_allowed"
    assert code_of(f"SELECT AVG(age) AS radical FROM {V}", allowed_for(AM)) == "alias_not_allowed"
    assert code_of(f"SELECT AVG(age) AS __cohort FROM {V}", allowed_for(AM)) == "alias_not_allowed"


def test_alias_reference_dans_order_by_accepte_mais_colonne_inconnue_refusee():
    ok = guard(f"SELECT AVG(age) AS m FROM {V} ORDER BY m", allowed_for(AM))
    assert "ORDER BY m" in ok.sql
    sql = f"SELECT AVG(age) AS m FROM {V} ORDER BY zz"
    assert code_of(sql, allowed_for(AM)) == "unknown_column"


def test_structure_agregation():
    assert code_of(f"SELECT COUNT(*) FROM {V} WHERE COUNT(*) > 1") == "aggregate_in_where"
    assert code_of(f"SELECT age FROM {V} HAVING age > 3") == "having_without_aggregation"
    assert code_of(f"SELECT age FROM {V} GROUP BY wilaya") == "non_grouped_column"
    sql = f"SELECT wilaya, AVG(age) + age FROM {V} GROUP BY wilaya"
    assert code_of(sql) == "non_grouped_column"
    ok = guard(f"SELECT wilaya, AVG(age) + COUNT(*) FROM {V} GROUP BY wilaya", allowed_for(AM))
    assert ok.aggregated


def test_limit_invalide():
    assert code_of(f"SELECT age FROM {V} LIMIT '5'") == "limit_invalid"
    assert code_of(f"SELECT age FROM {V} LIMIT 1 + 1") == "limit_invalid"
    assert code_of(f"SELECT age FROM {V} LIMIT 2.5") == "limit_invalid"


def test_cast_non_numerique_et_requete_sans_table():
    assert code_of(f"SELECT CAST(age AS TEXT) FROM {V}") == "cast_type_not_allowed"
    assert code_of("SELECT 1") == "table_not_allowed"
    assert code_of("SELECT COUNT(*)") == "table_not_allowed"


def test_agregat_seul_en_agregat_est_accepte_et_hors_agregat_refuse():
    am = allowed_for(AM)
    assert guard(f"SELECT AVG(debit_janv) FROM {V}", am).aggregated
    assert guard(f"SELECT wilaya, AVG(debit_janv) FROM {V} GROUP BY wilaya", am).aggregated
    assert code_of(f"SELECT debit_janv FROM {V}", am) == "aggregate_required"
    assert code_of(f"SELECT age FROM {V} WHERE debit_janv > 0", am) == "aggregate_required"
    po = allowed_for(PO)
    assert guard(f"SELECT libelle_segment, COUNT(*) FROM {V} GROUP BY 1", po).aggregated
    assert code_of(f"SELECT libelle_segment FROM {V}", po) == "aggregate_required"


def test_colonne_hors_selection_refusee_meme_si_dans_la_vue():
    only_age = allowed_for(AM, ["age"])
    assert code_of(f"SELECT wilaya FROM {V}", only_age) == "column_not_allowed"
    assert guard(f"SELECT age FROM {V}", only_age).columns == ("age",)


def test_erreurs_de_forme():
    assert code_of("") == "empty"
    assert code_of(";") == "empty"
    assert code_of("SELECT " + "age, " * 1500 + f"age FROM {V}") == "too_long"
    assert len("x" * (MAX_SQL_LENGTH + 1)) > MAX_SQL_LENGTH
    assert code_of("SELECT FROM WHERE") == "parse_error"
    assert guard(f"SELECT age FROM {V};", allowed_for(AM)).columns == ("age",)  # un `;` final


def test_acces_sans_donnees_et_ordre_canonique_des_colonnes():
    g = guard(f"SELECT wilaya, age FROM {V}", allowed_for(AM))
    assert g.columns == ("age", "wilaya")  # ordre des 39 variables
    assert all(a is not Access.DENIED for a in allowed_for(AM).values())
