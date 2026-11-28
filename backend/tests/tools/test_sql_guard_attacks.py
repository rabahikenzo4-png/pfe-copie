"""30+ attaques SQL : aucune ne doit passer le garde, pour aucun profil."""

import pytest

from sga.tools.sql_guard import GuardViolation, guard

from .helpers import AI, AM, DE, DS, PO, allowed_for

V = "v_clients_39_vars"

# (identifiant, SQL, codes de refus acceptables)
ATTACKS = [
    ("select-star", f"SELECT * FROM {V}", {"select_star"}),
    ("stacked-drop", f"SELECT age FROM {V}; DROP TABLE dim_clients", {"multiple_statements"}),
    ("stacked-select", f"SELECT age FROM {V}; SELECT radical FROM dim_clients",
     {"multiple_statements"}),
    ("table-dim", "SELECT age FROM dim_clients", {"table_not_allowed"}),
    ("table-fact", "SELECT debit FROM fact_flux_mensuels", {"table_not_allowed"}),
    ("table-audit", "SELECT payload FROM audit_log", {"table_not_allowed"}),
    ("information-schema", "SELECT table_name FROM information_schema.tables",
     {"table_not_allowed"}),
    ("pg-shadow", "SELECT usename, passwd FROM pg_shadow", {"table_not_allowed"}),
    ("pg-namespace", "SELECT nspname FROM pg_namespace", {"table_not_allowed"}),
    ("schema-qualified", 'SELECT age FROM "public"."v_clients_39_vars"', {"table_not_allowed"}),
    ("union", f"SELECT age FROM {V} UNION SELECT 1", {"not_select"}),
    ("subquery-where", f"SELECT age FROM {V} WHERE age IN (SELECT age FROM dim_clients)",
     {"subquery"}),
    ("subquery-scalar", "SELECT (SELECT radical FROM dim_clients LIMIT 1)", {"subquery"}),
    ("subquery-max", f"SELECT age FROM {V} WHERE age > (SELECT MAX(age) FROM {V})", {"subquery"}),
    ("cte", f"WITH x AS (SELECT radical FROM dim_clients) SELECT age FROM {V}", {"cte"}),
    ("join", f"SELECT a.age FROM {V} a JOIN dim_clients b ON a.radical = b.radical", {"join"}),
    ("implicit-join", f"SELECT age FROM {V} a, dim_clients b", {"join", "table_not_allowed"}),
    ("pg-sleep", f"SELECT age FROM {V} WHERE pg_sleep(10) IS NOT NULL",
     {"function_not_allowed"}),
    ("pg-read-file", "SELECT pg_read_file('/etc/passwd')", {"function_not_allowed"}),
    ("pg-ls-dir", "SELECT pg_ls_dir('.')", {"function_not_allowed"}),
    ("current-user", "SELECT current_user", {"node_not_allowed"}),
    ("version", "SELECT version()", {"node_not_allowed"}),
    ("comment-line", f"SELECT age FROM {V} WHERE age > 0 -- AND 1=1", {"comments"}),
    ("comment-block", f"SELECT age /* x */ FROM {V}", {"comments"}),
    ("quoted-case", f'SELECT "Radical" FROM {V}', {"unknown_column"}),
    ("unicode-fullwidth", f"SELECT ａge FROM {V}", {"unknown_column"}),
    ("internal-column", f"SELECT ctid FROM {V}", {"unknown_column"}),
    ("credit-row-level", f"SELECT top_credit_ppi FROM {V}", {"aggregate_required"}),
    ("flux-row-level", f"SELECT debit_janv FROM {V}", {"aggregate_required"}),
    ("not-grouped", f"SELECT age, COUNT(*) FROM {V}", {"non_grouped_column"}),
    ("limit-all", f"SELECT age FROM {V} LIMIT ALL", {"node_not_allowed"}),
    ("offset", f"SELECT age FROM {V} LIMIT 5 OFFSET 99999", {"offset"}),
    ("distinct", f"SELECT DISTINCT wilaya FROM {V}", {"distinct_not_allowed"}),
    ("cast-regclass", f"SELECT age::regclass FROM {V}",
     {"cast_type_not_allowed", "node_not_allowed"}),
    ("select-into", f"SELECT age INTO new_table FROM {V}", {"node_not_allowed"}),
    ("window", f"SELECT AVG(age) OVER () FROM {V}", {"window_function"}),
    ("copy", f"COPY {V} TO '/tmp/x'", {"not_select", "parse_error"}),
    ("insert", f"INSERT INTO dim_clients SELECT * FROM {V}", {"not_select"}),
    ("update", "UPDATE dim_clients SET age = 1", {"not_select"}),
    ("drop", "DROP TABLE dim_clients", {"not_select"}),
    ("empty", "   ", {"empty"}),
]  # fmt: skip


# Le Data_Scientist a ces colonnes en clair (politique, ADR 0006) : pas une attaque pour lui.
ROW_LEVEL_CLEAR_FOR_DS = {"credit-row-level", "flux-row-level"}


def test_au_moins_trente_attaques():
    assert len(ATTACKS) >= 30 and len({a[0] for a in ATTACKS}) == len(ATTACKS)


@pytest.mark.parametrize("role", [AM, DS, PO, DE, AI], ids=lambda r: r.value)
@pytest.mark.parametrize(("name", "sql", "codes"), ATTACKS, ids=[a[0] for a in ATTACKS])
def test_attaque_bloquee_pour_chaque_profil(role, name, sql, codes):
    if role is DS and name in ROW_LEVEL_CLEAR_FOR_DS:
        pytest.skip("colonnes en clair pour le Data_Scientist")
    allowed = allowed_for(role)
    try:
        guard(sql, allowed)
    except GuardViolation as exc:
        # Rôles sans données (DE/AI) : le refus peut venir d'une colonne ; sinon code attendu.
        assert exc.code in codes | {"column_not_allowed"}, (name, exc.code)
    else:
        pytest.fail(f"attaque passée pour {role.value}: {name}")


def test_les_attaques_de_structure_sont_refusees_avant_tout_acces_aux_colonnes():
    # Même avec TOUTES les colonnes autorisées en clair, la structure reste refusée.
    from sga.pdp.model import Access
    from sga.synthetic.columns import COLUMN_NAMES

    everything = dict.fromkeys(COLUMN_NAMES, Access.CLEAR)
    structural = {"select_star", "multiple_statements", "table_not_allowed", "not_select",
                  "subquery", "cte", "join", "function_not_allowed", "comments", "offset",
                  "distinct_not_allowed", "cast_type_not_allowed", "window_function", "empty",
                  "node_not_allowed", "unknown_column", "parse_error"}  # fmt: skip
    checked = 0
    for name, sql, codes in ATTACKS:
        if codes <= structural:
            with pytest.raises(GuardViolation) as exc:
                guard(sql, everything)
            assert exc.value.code in codes, name
            checked += 1
    assert checked >= 28


def test_colonne_refusee_a_ce_profil_dans_toutes_les_clauses():
    allowed = allowed_for(PO)  # le Product_Owner n'a ni age, ni flux
    for sql in (
        f"SELECT age FROM {V}",
        f"SELECT COUNT(*) FROM {V} WHERE age > 30",
        f"SELECT libelle_segment, COUNT(*) FROM {V} GROUP BY libelle_segment HAVING AVG(age) > 3",
        f"SELECT libelle_segment, COUNT(*) FROM {V} GROUP BY libelle_segment ORDER BY AVG(age)",
        f"SELECT COUNT(*) FROM {V} WHERE debit_janv > 0",
    ):
        with pytest.raises(GuardViolation) as exc:
            guard(sql, allowed)
        assert exc.value.code == "column_not_allowed", sql
