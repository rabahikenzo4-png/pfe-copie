"""sql_guard : valide et réécrit le SQL généré par le LLM (sqlglot, déterministe, sans LLM).

Fail-closed : tout ce qui n'est pas explicitement autorisé est refusé (liste blanche de nœuds
de l'AST).
Le SQL exécuté est regénéré depuis l'AST validé : les valeurs littérales sont donc ré-échappées et
aucun fragment du texte du LLM n'atteint la base tel quel. Voir ADR 0009.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from sga.pdp.model import Access
from sga.pdp.policy import K_ANONYMITY
from sga.synthetic.columns import COLUMN_NAMES

VIEW = "v_clients_39_vars"
COHORT_ALIAS = "__cohort"
IDX_ALIAS = "__idx"  # rang dense du client (table client_index), voir `groups_sql`
MAX_SQL_LENGTH = 4000
DIALECT = "postgres"

_ALLOWED_NODES: frozenset[type] = frozenset(
    {
        exp.Select, exp.From, exp.Table, exp.TableAlias, exp.Column, exp.Identifier, exp.Alias,
        exp.Literal, exp.Boolean, exp.Null, exp.Paren, exp.Neg, exp.Add, exp.Sub, exp.Mul, exp.Div,
        exp.And, exp.Or, exp.Not, exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Between,
        exp.In, exp.Like, exp.ILike, exp.Is, exp.Case, exp.If, exp.Cast, exp.DataType,
        exp.DataTypeParam, exp.Extract, exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max, exp.Round,
        exp.Abs, exp.Where, exp.Group, exp.Having, exp.Order, exp.Ordered, exp.Limit,
        # Autorisés seulement dans un contexte précis (voir _check_nodes) :
        exp.Star, exp.Var, exp.Distinct,
    }
)  # fmt: skip

# Violations dont la cause mérite un code précis (sinon `node_not_allowed`).
_NODE_CODES: dict[type, str] = {
    exp.Subquery: "subquery", exp.Join: "join", exp.Union: "set_operation",
    exp.Intersect: "set_operation", exp.Except: "set_operation", exp.With: "cte",
    exp.CTE: "cte", exp.Window: "window_function", exp.Anonymous: "function_not_allowed",
    exp.Offset: "offset",
}  # fmt: skip

_NUMERIC_TYPES = {
    getattr(exp.DataType.Type, n)
    for n in ("SMALLINT", "INT", "BIGINT", "FLOAT", "DOUBLE", "DECIMAL", "REAL", "NUMERIC")
    if hasattr(exp.DataType.Type, n)
}
_KEY = re.compile(r"^[A-Za-z0-9_-]*$")  # base64 URL-safe : aucun guillemet possible


class GuardViolation(Exception):  # noqa: N818 - nom métier
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


@dataclass(frozen=True)
class GuardedSql:
    sql: str  # à exécuter : masquage, HAVING, LIMIT et colonne de cohorte injectés
    display_sql: str  # SQL validé, sans masquage ni sel : montrable à l'utilisateur
    cohort_sql: str  # taille de la plus petite cohorte du résultat (une seule valeur)
    groups_sql: str  # une ligne par groupe libéré : rangs `client_index` (anti-inférence)
    columns: tuple[str, ...]  # colonnes de la vue référencées, dans l'ordre des 39 variables
    aggregated: bool  # la dernière colonne de `sql` est alors COHORT_ALIAS (à retirer)


def _name(identifier: exp.Identifier) -> str:
    return identifier.name if identifier.args.get("quoted") else identifier.name.lower()


def _parse(sql: str) -> exp.Select:
    if not sql.strip():
        raise GuardViolation("empty")
    if len(sql) > MAX_SQL_LENGTH:
        raise GuardViolation("too_long")
    if "--" in sql or "/*" in sql:
        raise GuardViolation("comments")
    try:
        trees = [t for t in sqlglot.parse(sql, read=DIALECT) if t is not None]
    except sqlglot.errors.SqlglotError as exc:
        raise GuardViolation("parse_error", str(exc).splitlines()[0]) from exc
    if len(trees) != 1:
        raise GuardViolation("multiple_statements" if trees else "empty")
    tree = trees[0]
    if not isinstance(tree, exp.Select):
        raise GuardViolation("not_select", type(tree).__name__)
    return tree


def _check_nodes(tree: exp.Select) -> None:
    for node in tree.walk():
        kind = type(node)
        if kind not in _ALLOWED_NODES:
            raise GuardViolation(_NODE_CODES.get(kind, "node_not_allowed"), kind.__name__)
        parent = node.parent
        if kind is exp.Star and not isinstance(parent, exp.Count):
            raise GuardViolation("select_star")
        if kind is exp.Var and not isinstance(parent, exp.Extract):
            raise GuardViolation("node_not_allowed", "Var")
        if kind is exp.Distinct and not isinstance(parent, exp.Count):
            raise GuardViolation("distinct_not_allowed")
        if kind is exp.DataType and node.this not in _NUMERIC_TYPES:
            raise GuardViolation("cast_type_not_allowed", str(node.this))


def _check_table(tree: exp.Select) -> set[str]:
    tables = list(tree.find_all(exp.Table))
    if len(tables) != 1:
        raise GuardViolation("table_not_allowed", f"{len(tables)} tables")
    table = tables[0]
    name = _name(table.this)
    if table.args.get("db") or table.args.get("catalog") or name != VIEW:
        raise GuardViolation("table_not_allowed", name)
    qualifiers = {VIEW}
    if table.alias:
        qualifiers.add(table.alias.lower())
    return qualifiers


def _select_aliases(tree: exp.Select, view_columns: Collection[str]) -> set[str]:
    aliases: set[str] = set()
    for projection in tree.expressions:
        if isinstance(projection, exp.Alias):
            alias = _name(projection.args["alias"])
            if alias.startswith("__") or alias in view_columns:
                raise GuardViolation("alias_not_allowed", alias)
            aliases.add(alias)
    return aliases


def _check_columns(
    tree: exp.Select,
    allowed: Mapping[str, Access],
    view_columns: Collection[str],
    aliases: set[str],
    qualifiers: set[str],
) -> set[str]:
    referenced: set[str] = set()
    for column in tree.find_all(exp.Column):
        qualifier = column.args.get("table")
        if column.args.get("db") or column.args.get("catalog"):
            raise GuardViolation("column_qualifier_not_allowed")
        if qualifier is not None and _name(qualifier) not in qualifiers:
            raise GuardViolation("column_qualifier_not_allowed", _name(qualifier))
        name = _name(column.this)
        if name in view_columns:
            if name not in allowed:
                raise GuardViolation("column_not_allowed", name)
            referenced.add(name)
        elif qualifier is not None or name not in aliases:
            raise GuardViolation("unknown_column", name)
    return referenced


def _check_extrema(
    tree: exp.Select, allowed: Mapping[str, Access], view_columns: Collection[str]
) -> None:
    """MIN / MAX d'une colonne « agrégat seul » : refusés (ils renvoient la valeur d'un client).

    Sur un groupe de k clients, MIN(x) est la valeur exacte de l'un d'eux : le k-anonymat ne protège
    pas contre cela. SUM, AVG et COUNT restent admis (ADR 0013, défaut D1 du rapport d'expertise).
    """
    for extremum in (*tree.find_all(exp.Min), *tree.find_all(exp.Max)):
        for column in extremum.find_all(exp.Column):
            name = _name(column.this)
            if name in view_columns and allowed.get(name) is Access.AGGREGATE_ONLY:
                raise GuardViolation("extremum_not_allowed", name)


def _resolve_group_item(
    item: exp.Expression, projections: list[exp.Expression]
) -> exp.Expression:
    """Remplace un rang (GROUP BY 1) ou un alias (GROUP BY t) par l'expression correspondante."""
    if isinstance(item, exp.Literal):
        number = not item.is_string and item.this.isdigit()
        if not (number and 1 <= int(item.this) <= len(projections)):
            raise GuardViolation("group_by_invalid")
        target = projections[int(item.this) - 1]
        return (target.this if isinstance(target, exp.Alias) else target).copy()
    if isinstance(item, exp.Column) and item.args.get("table") is None:
        by_alias = {
            _name(p.args["alias"]): p.this for p in projections if isinstance(p, exp.Alias)
        }
        # Une colonne de la vue n'est jamais un alias (collision refusée en amont).
        return by_alias.get(_name(item.this), item).copy()
    return item


def _check_structure(tree: exp.Select) -> bool:
    """Retourne `aggregated` ; vérifie que chaque expression non agrégée est groupée."""
    projections = list(tree.expressions)
    group = tree.args.get("group")
    aggregated = bool(group) or any(isinstance(n, exp.AggFunc) for n in tree.walk())
    where = tree.args.get("where")
    if where is not None and where.find(exp.AggFunc):
        raise GuardViolation("aggregate_in_where")
    if not aggregated:
        if tree.args.get("having") is not None:
            raise GuardViolation("having_without_aggregation")
        return False
    group_items = []
    if group:
        group_items = [_resolve_group_item(g, projections) for g in group.expressions]
        group.set("expressions", group_items)
    group_sql = {g.sql(DIALECT) for g in group_items}
    group_cols = {_name(g.this) for g in group_items if isinstance(g, exp.Column)}
    for projection in projections:
        inner = projection.this if isinstance(projection, exp.Alias) else projection
        if inner.sql(DIALECT) in group_sql:
            continue
        for column in inner.find_all(exp.Column):
            if column.find_ancestor(exp.AggFunc) is None and _name(column.this) not in group_cols:
                raise GuardViolation("non_grouped_column", _name(column.this))
    return True


def _apply_limit(tree: exp.Select, max_rows: int) -> int:
    limit = tree.args.get("limit")
    if limit is None:
        cap = max_rows
    else:
        value = limit.expression
        if not isinstance(value, exp.Literal) or value.is_string or not value.this.isdigit():
            raise GuardViolation("limit_invalid")
        cap = min(int(value.this), max_rows)
    tree.set("limit", exp.Limit(expression=exp.Literal.number(cap)))
    return cap


def _hash_expression(key: str) -> exp.Expression:
    """Pseudonyme du radical : HMAC-SHA256 (clé secrète) tronqué à 16 caractères hexadécimaux.

    Un simple SHA256(radical || sel) se casse par dictionnaire dès que le sel est connu (10^8
    radicaux) ; avec HMAC la clé reste nécessaire. Exige l'extension `pgcrypto` (01_schema.sql).
    """
    return sqlglot.parse_one(
        f"SUBSTRING(ENCODE(HMAC(CONVERT_TO(radical, 'UTF8'), CONVERT_TO('{key}', 'UTF8'), "
        "'sha256'), 'hex'), 1, 16)",
        read=DIALECT,
    )


def _mask(tree: exp.Select, allowed: Mapping[str, Access], key: str) -> exp.Select:
    for column in list(tree.find_all(exp.Column)):
        mode = allowed.get(_name(column.this))
        if mode is Access.MASKED:
            replacement: exp.Expression = exp.Literal.string("***")
        elif mode is Access.HASHED:
            replacement = _hash_expression(key)
        else:
            continue
        if isinstance(column.parent, exp.Select):  # garde le nom de colonne en sortie
            replacement = exp.alias_(replacement, column.name)
        column.replace(replacement)
    return tree


def _cohort_sql(masked: exp.Select, aggregated: bool, cap: int) -> str:
    if aggregated:
        inner = exp.select("COUNT(*) AS c").from_(VIEW)
        for key in ("where", "group", "having"):
            if masked.args.get(key) is not None:
                inner.set(key, masked.args[key].copy())
        outer = exp.select("COALESCE(MIN(g.c), 0)").from_(inner.subquery("g"))
        return outer.sql(DIALECT)
    inner = exp.select(f"LEAST(COUNT(*), {cap})").from_(VIEW)
    if masked.args.get("where") is not None:
        inner.set("where", masked.args["where"].copy())
    return inner.sql(DIALECT)


def _groups_sql(masked: exp.Select, aggregated: bool) -> str:
    """Ensembles exacts de clients du résultat, pour la détection d'attaques par différence.

    Même WHERE / GROUP BY / HAVING que la requête validée, sur la vue enrichie du rang `__idx`
    (jointure 1-1 avec `client_index`, sous-requête nommée comme la vue pour que les références
    qualifiées restent valides). Agrégé : un tableau par groupe ; sinon un seul tableau (tous les
    clients filtrés). ORDER BY et LIMIT sont ignorés : l'ensemble est un sur-ensemble prudent.
    """
    indexed = sqlglot.parse_one(
        f"SELECT v.*, ci.idx AS {IDX_ALIAS} FROM {VIEW} AS v "
        "JOIN client_index AS ci ON ci.radical = v.radical",
        read=DIALECT,
    )
    query = exp.select(f"ARRAY_AGG({IDX_ALIAS})").from_(indexed.subquery(VIEW))
    for key in ("where", "group", "having") if aggregated else ("where",):
        if masked.args.get(key) is not None:
            query.set(key, masked.args[key].copy())
    return query.sql(DIALECT)


def guard(
    sql: str,
    allowed: Mapping[str, Access],
    *,
    view_columns: Collection[str] = COLUMN_NAMES,
    k: int = K_ANONYMITY,
    max_rows: int = 1000,
    hmac_key: str = "",
) -> GuardedSql:
    """Valide `sql` contre les colonnes accordées (`allowed` : colonne -> traitement) et le réécrit.

    Lève `GuardViolation` (avec un code stable) au moindre doute.
    """
    if not _KEY.match(hmac_key):
        raise ValueError("clé HMAC invalide (caractères autorisés : lettres, chiffres, _ et -)")
    tree = _parse(sql)
    _check_nodes(tree)
    qualifiers = _check_table(tree)
    aliases = _select_aliases(tree, view_columns)
    referenced = _check_columns(tree, allowed, view_columns, aliases, qualifiers)
    _check_extrema(tree, allowed, view_columns)
    aggregated = _check_structure(tree)
    if not aggregated and any(allowed[c] is Access.AGGREGATE_ONLY for c in referenced):
        raise GuardViolation("aggregate_required")
    cap = _apply_limit(tree, max_rows)
    if aggregated:
        tree = tree.having(f"COUNT(*) >= {k}", append=True, dialect=DIALECT)
    display_sql = tree.sql(DIALECT)
    masked = _mask(tree.copy(), allowed, hmac_key)
    cohort_sql = _cohort_sql(masked, aggregated, cap)
    final = masked.select(f"COUNT(*) AS {COHORT_ALIAS}", append=True) if aggregated else masked
    return GuardedSql(
        sql=final.sql(DIALECT),
        display_sql=display_sql,
        cohort_sql=cohort_sql,
        groups_sql=_groups_sql(masked, aggregated),
        columns=tuple(c for c in view_columns if c in referenced),
        aggregated=aggregated,
    )
