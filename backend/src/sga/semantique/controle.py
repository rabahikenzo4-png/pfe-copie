"""Contrôle du SQL compilé (refonte v2, P6.5) : seconde barrière, indépendante du compilateur.

Le compilateur (`compilateur.py`) écrit le SQL ; ce module le **relit** avec un analyseur SQL
(sqlglot) et refuse tout ce qui n'a pas été déclaré. Si le compilateur avait un défaut (ou si le
modèle était altéré), le SQL fautif n'atteindrait pas la base. Fail-closed : tout ce qui n'est
pas explicitement admis est refusé.

Ce que le contrôle impose, sur chacun des trois textes (`sql`, `groupes_sql`, `masques_sql`) :
- une seule instruction `SELECT`, sans commentaire ;
- une liste blanche de nœuds ; **jamais de MIN ni de MAX** (le SQL compilé n'en contient aucun, donc
  aucune exception pour les colonnes « agrégat seul ») ;
- des relations déclarées dans `semantic/modele.yaml` (+ `securite.client_index` pour les groupes) :
  jamais `core.client_identite` ;
- des jointures déclarées : `LEFT JOIN` sur la clé du modèle, restrictions portant sur les colonnes
  déclarées, `NOT EXISTS` du dernier calcul de la forme exacte du compilateur ;
- des valeurs uniquement par paramètres liés (`%(pN)s` présents dans `params`) ; tout littéral doit
  venir du modèle relu ;
- le k-anonymat : `HAVING COUNT(DISTINCT c.id_client) >= k` avec exactement le k de la politique
  (`< k` pour les groupes écartés), une limite bornée, aucune colonne non agrégée hors du
  `GROUP BY`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlglot import exp

from sga.semantique.compilateur import ALIAS_RACINE, RANGS, Compilation
from sga.semantique.modele import ModeleSemantique

DIALECT = "postgres"
LONGUEUR_MAX = 20_000
LIMITE_MAX = 1000
_GABARIT = re.compile(r"\{(\w+)\}")

_NOEUDS: frozenset[type] = frozenset(
    {
        exp.Select, exp.From, exp.Table, exp.TableAlias, exp.Column, exp.Identifier, exp.Alias,
        exp.Literal, exp.Boolean, exp.Null, exp.Paren, exp.Add, exp.Sub, exp.Mul, exp.Div,
        exp.DPipe, exp.And, exp.Or, exp.Not, exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE,
        exp.In, exp.Is, exp.Case, exp.If, exp.Cast, exp.DataType, exp.Extract, exp.TimeToStr,
        exp.Count, exp.Sum, exp.Avg, exp.ArrayAgg, exp.Where, exp.Group, exp.Having, exp.Order,
        exp.Ordered, exp.Limit, exp.Join, exp.Subquery, exp.Exists, exp.Placeholder,
        # Autorisés seulement dans un contexte précis (voir `_noeuds`) :
        exp.Star, exp.Var, exp.Distinct,
    }
)  # fmt: skip
_TYPES_CAST = {
    exp.DataType.Type.TEXT, exp.DataType.Type.VARCHAR, exp.DataType.Type.INT,
    exp.DataType.Type.BIGINT, exp.DataType.Type.SMALLINT,
}  # fmt: skip
_COMPARAISONS = (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE)
_TYPES_PARAM = (str, int, float, bool)


class ControleRefuse(Exception):  # noqa: N818 - nom métier
    """Le SQL compilé n'est pas libérable. `code` : identifiant stable ; `detail` : sans donnée."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


@dataclass(frozen=True)
class _Declare:
    """Ce que le modèle relu autorise : relations, jointures, restrictions, littéraux."""

    relations: dict[str, str]  # relation -> nom de table
    jointures: frozenset[
        tuple[str, str, str, str]
    ]  # (relation de, relation vers, clé de, clé vers)
    colonnes_restriction: dict[str, frozenset[str]]  # relation -> colonnes de restriction
    colonnes_dernier: dict[str, frozenset[str]]  # relation -> colonnes « dernier calcul »
    litteraux: frozenset[tuple[bool, str]]
    racine: str


def _declare(modele: ModeleSemantique) -> _Declare:
    relation = {nom: t.relation for nom, t in modele.tables.items()}
    jointures = frozenset(
        (relation[j.de], relation[j.vers], j.cle_de, j.cle_vers) for j in modele.jointures
    )
    restriction: dict[str, set[str]] = {}
    dernier: dict[str, set[str]] = {}
    for champ in modele.champs.values():
        r = champ.restriction
        if r is not None:
            restriction.setdefault(relation[champ.table], set()).add(r.colonne)
            if r.dernier:
                dernier.setdefault(relation[champ.table], set()).add(r.dernier)
    textes = [c.expression for c in modele.champs.values()]
    textes += [i.formule for i in modele.indicateurs.values()]
    litteraux: set[tuple[bool, str]] = {(False, "1")}  # `SELECT 1` des sous-requêtes
    for texte in textes:
        arbre = sqlglot.parse_one(_GABARIT.sub(r"\1", texte), read=DIALECT)
        litteraux |= {(n.is_string, n.this) for n in arbre.find_all(exp.Literal)}
    return _Declare(
        relations={v: k for k, v in relation.items()},
        jointures=jointures,
        colonnes_restriction={k: frozenset(v) for k, v in restriction.items()},
        colonnes_dernier={k: frozenset(v) for k, v in dernier.items()},
        litteraux=frozenset(litteraux),
        racine=relation[modele.racine],
    )


def _analyser(sql: str) -> exp.Select:
    if not sql.strip() or len(sql) > LONGUEUR_MAX:
        raise ControleRefuse("sql_invalide", "vide ou trop long")
    if "--" in sql or "/*" in sql:
        raise ControleRefuse("commentaire")
    try:
        arbres = [a for a in sqlglot.parse(sql, read=DIALECT) if a is not None]
    except sqlglot.errors.SqlglotError as exc:
        raise ControleRefuse("sql_invalide", str(exc).splitlines()[0]) from exc
    if not arbres:
        raise ControleRefuse("sql_invalide", "aucune instruction")
    if len(arbres) > 1:
        raise ControleRefuse("instructions_multiples")
    if not isinstance(arbres[0], exp.Select):
        raise ControleRefuse("sql_invalide", type(arbres[0]).__name__)
    return arbres[0]


def _noeuds(arbre: exp.Select) -> None:
    if any(True for _ in arbre.find_all(exp.Min, exp.Max)):
        raise ControleRefuse("extremum_interdit", "MIN et MAX sont interdits")
    for noeud in arbre.walk():
        genre, parent = type(noeud), noeud.parent
        if genre not in _NOEUDS:
            raise ControleRefuse("noeud_interdit", genre.__name__)
        if genre is exp.Star and not isinstance(parent, exp.Count):
            raise ControleRefuse("noeud_interdit", "Star")
        if genre is exp.Var and not isinstance(parent, exp.Extract):
            raise ControleRefuse("noeud_interdit", "Var")
        if genre is exp.Distinct and not isinstance(parent, exp.Count | exp.ArrayAgg):
            raise ControleRefuse("noeud_interdit", "Distinct")
        if genre is exp.DataType and noeud.this not in _TYPES_CAST:
            raise ControleRefuse("noeud_interdit", f"type {noeud.this}")
        if genre is exp.Placeholder and noeud.this is None:
            raise ControleRefuse("parametre_inconnu", "paramètre positionnel")


def _parametres(arbre: exp.Select, params: Mapping[str, Any]) -> None:
    for nom, valeur in params.items():
        if not isinstance(valeur, _TYPES_PARAM):
            raise ControleRefuse("parametre_invalide", f"{nom} : {type(valeur).__name__}")
    for placeholder in arbre.find_all(exp.Placeholder):
        if placeholder.name not in params:
            raise ControleRefuse("parametre_inconnu", placeholder.name)


def _litteraux(arbre: exp.Select, declare: _Declare) -> None:
    for litteral in arbre.find_all(exp.Literal):
        if (litteral.is_string, litteral.this) not in declare.litteraux:
            raise ControleRefuse("litteral_interdit", "valeur absente du modèle")
        if isinstance(litteral.parent, exp.Group | exp.Ordered):
            raise ControleRefuse("groupement_invalide", "rang positionnel")


def _relation(table: exp.Table) -> str:
    return f"{table.db}.{table.name}" if table.db else table.name


def _from(select: exp.Select) -> exp.Expression | None:
    return select.args.get("from_") or select.args.get("from")


def _alias_relations(arbre: exp.Select, declare: _Declare, autorisees: Iterable[str]) -> dict:
    """alias -> relation, pour toute table du texte. Alias uniques ; relations toutes déclarées."""
    admises = set(autorisees)
    alias: dict[str, str] = {}
    for table in arbre.find_all(exp.Table):
        relation = _relation(table)
        if relation not in declare.relations and relation != RANGS:
            raise ControleRefuse("relation_non_declaree", relation)
        if relation not in admises:
            raise ControleRefuse("relation_non_declaree", f"{relation} (hors de la compilation)")
        nom = table.alias
        if not nom or nom in alias:
            raise ControleRefuse("alias_invalide", nom or relation)
        alias[nom] = relation
    return alias


def _colonnes(arbre: exp.Select, alias: Mapping[str, str], sorties: set[str]) -> None:
    for colonne in arbre.find_all(exp.Column):
        if colonne.name == "radical":
            raise ControleRefuse("radical_interdit")
        qualifie = colonne.table
        if qualifie:
            if qualifie not in alias:
                raise ControleRefuse("alias_inconnu", qualifie)
        elif not (colonne.find_ancestor(exp.Order) and colonne.name in sorties):
            raise ControleRefuse("colonne_non_qualifiee", colonne.name)


def _conjonctions(condition: exp.Expression | None) -> list[exp.Expression]:
    if condition is None:
        return []
    if isinstance(condition, exp.And):
        return _conjonctions(condition.left) + _conjonctions(condition.right)
    return [condition]


def _colonne_de(noeud: exp.Expression | None, alias: Mapping[str, str]) -> tuple[str, str] | None:
    if isinstance(noeud, exp.Column) and noeud.table in alias:
        return alias[noeud.table], noeud.name
    return None


def _egalite(c: exp.Expression, alias: Mapping[str, str], propre: str) -> tuple:
    """Décompose `propre.col = autre` : (col propre, (relation, col) de l'autre côté ou None)."""
    if not isinstance(c, exp.EQ):
        raise ControleRefuse("jointure_non_declaree", "condition autre qu'une égalité")
    gauche, droite = c.left, c.right
    if not (isinstance(gauche, exp.Column) and gauche.table == propre):
        raise ControleRefuse("jointure_non_declaree", "condition mal orientée")
    if isinstance(droite, exp.Placeholder):
        return gauche.name, None
    autre = _colonne_de(droite, alias)
    if autre is None:
        raise ControleRefuse("jointure_non_declaree", "condition sur un alias inconnu")
    return gauche.name, autre


def _dernier_calcul(
    condition: exp.Expression, alias: Mapping[str, str], propre: str, declare: _Declare
) -> None:
    """`NOT EXISTS (SELECT 1 FROM <même table> r WHERE r.cle = j.cle AND ... r.date > j.date)`"""

    def refus(detail: str) -> ControleRefuse:
        return ControleRefuse("jointure_non_declaree", f"dernier calcul : {detail}")

    relation = alias[propre]
    interieur = condition.this.this if isinstance(condition.this, exp.Exists) else None
    if not isinstance(interieur, exp.Select) or interieur.args.get("joins"):
        raise refus("sous-requête invalide")
    tables = list(interieur.find_all(exp.Table))
    if len(tables) != 1 or _relation(tables[0]) != relation or not tables[0].alias:
        raise refus("sous-requête sur une autre relation")
    dernier = declare.colonnes_dernier.get(relation, frozenset())
    permises = _cles_de(declare, relation) | declare.colonnes_restriction.get(relation, frozenset())
    where = interieur.args.get("where")
    date_comparee = False
    for c in _conjonctions(where.this if where is not None else None):
        if not isinstance(c, exp.EQ | exp.GT):
            raise refus("comparaison inattendue")
        g, d = c.left, c.right
        if not (
            isinstance(g, exp.Column) and isinstance(d, exp.Column)
            and g.table == tables[0].alias and d.table == propre and g.name == d.name
        ):  # fmt: skip
            raise refus("condition invalide")
        if isinstance(c, exp.GT):
            if g.name not in dernier:
                raise refus("date non déclarée")
            date_comparee = True
        elif g.name not in permises | dernier:
            raise refus("colonne non déclarée")
    if not date_comparee:
        raise refus("aucune comparaison de date")


def _cles_de(declare: _Declare, relation: str) -> set[str]:
    return {cle for (_, vers, _, cle) in declare.jointures if vers == relation}


def _jointure(join: exp.Join, alias: Mapping[str, str], declare: _Declare, *, rangs: bool) -> None:
    table = join.this
    if not isinstance(table, exp.Table) or join.args.get("on") is None:
        raise ControleRefuse("jointure_non_declaree", "jointure sans table ou sans condition")
    propre = table.alias
    relation = alias[propre]
    conditions = _conjonctions(join.args["on"])
    if relation == RANGS:
        if not rangs or join.args.get("side") or len(conditions) != 1:
            raise ControleRefuse("jointure_non_declaree", "jointure des rangs invalide")
        cle, autre = _egalite(conditions[0], alias, propre)
        if cle != "id_client" or autre != (declare.racine, "id_client"):
            raise ControleRefuse("jointure_non_declaree", "rangs non joints sur id_client")
        return
    if str(join.args.get("side")).upper() != "LEFT" or join.args.get("kind"):
        raise ControleRefuse("jointure_non_declaree", "seule la jointure LEFT est admise")
    cle_vers, parent = _egalite(conditions[0], alias, propre)
    if parent is None or (parent[0], relation, parent[1], cle_vers) not in declare.jointures:
        raise ControleRefuse("jointure_non_declaree", f"{relation} via la clé {cle_vers}")
    for supplement in conditions[1:]:
        if isinstance(supplement, exp.Not):
            _dernier_calcul(supplement, alias, propre, declare)
            continue
        colonne, autre = _egalite(supplement, alias, propre)
        if autre is not None or colonne not in declare.colonnes_restriction.get(relation, ()):
            raise ControleRefuse("jointure_non_declaree", f"restriction {colonne} non déclarée")


def _jointures(
    arbre: exp.Select, alias: Mapping[str, str], declare: _Declare, *, rangs: bool
) -> None:
    source = _from(arbre)
    if source is None or not isinstance(source.this, exp.Table):
        raise ControleRefuse("structure_invalide", "FROM absent")
    racine = source.this
    if alias[racine.alias] != declare.racine or racine.alias != ALIAS_RACINE:
        raise ControleRefuse("relation_non_declaree", "la racine n'est pas core.client")
    for join in arbre.args.get("joins") or []:
        _jointure(join, alias, declare, rangs=rangs)


def _groupes_et_seuil(
    coeur: exp.Select, params: Mapping[str, Any], k: int, operateur: type[exp.Expression]
) -> None:
    having = coeur.args.get("having")
    if having is None or not isinstance(having.this, operateur):
        raise ControleRefuse("seuil_absent", "HAVING absent ou d'une autre forme")
    effectif, seuil = having.this.left, having.this.right
    attendu = isinstance(effectif, exp.Count) and isinstance(effectif.this, exp.Distinct)
    if attendu:
        colonnes = effectif.this.expressions
        attendu = len(colonnes) == 1 and _qualifie(colonnes[0], ALIAS_RACINE, "id_client")
    if not attendu:
        raise ControleRefuse("seuil_absent", "le seuil ne porte pas sur COUNT(DISTINCT id_client)")
    valeur = params.get(seuil.name) if isinstance(seuil, exp.Placeholder) else None
    if isinstance(valeur, bool) or valeur != k:
        raise ControleRefuse("seuil_invalide", f"le seuil doit être exactement {k}")


def _qualifie(noeud: exp.Expression, table: str, nom: str) -> bool:
    return isinstance(noeud, exp.Column) and noeud.table == table and noeud.name == nom


def _agregation(coeur: exp.Select) -> None:
    """Aucune colonne non agrégée hors du GROUP BY : pas de ligne individuelle dans le résultat."""
    groupe = coeur.args.get("group")
    groupes = {g.sql(DIALECT) for g in groupe.expressions} if groupe else set()
    for projection in coeur.expressions:
        interne = projection.this if isinstance(projection, exp.Alias) else projection
        if interne.find(exp.AggFunc) is None and interne.sql(DIALECT) not in groupes:
            raise ControleRefuse("groupement_invalide", "colonne non agrégée hors du GROUP BY")


def _limite(arbre: exp.Select, params: Mapping[str, Any], max_lignes: int) -> None:
    limite = arbre.args.get("limit")
    if limite is None or not isinstance(limite.expression, exp.Placeholder):
        raise ControleRefuse("limite_invalide", "limite absente ou non liée")
    valeur = params.get(limite.expression.name)
    if isinstance(valeur, bool) or not isinstance(valeur, int) or not 1 <= valeur <= max_lignes:
        raise ControleRefuse("limite_invalide", f"limite hors de 1..{max_lignes}")


def controler(
    c: Compilation, modele: ModeleSemantique, k: int, *, max_lignes: int = LIMITE_MAX
) -> None:
    """Lève `ControleRefuse` au moindre doute ; ne renvoie rien si le SQL est libérable.

    `k` : le seuil de la politique (jamais déduit du SQL). `max_lignes` : plafond de `LIMIT`.
    """
    declare = _declare(modele)
    relations = set(c.relations)
    _controler_resultat(c, declare, relations, k, max_lignes)
    _controler_groupes(c, declare, relations, k)
    _controler_masques(c, declare, relations, k)


def _preparer(texte: str, c: Compilation, declare: _Declare, relations: set[str]) -> tuple:
    arbre = _analyser(texte)
    _noeuds(arbre)
    _parametres(arbre, c.params)
    _litteraux(arbre, declare)
    alias = _alias_relations(arbre, declare, relations)
    return arbre, alias


def _controler_resultat(
    c: Compilation, declare: _Declare, relations: set[str], k: int, max_lignes: int
) -> None:
    arbre, alias = _preparer(c.sql, c, declare, relations)
    sorties = [p.alias for p in arbre.expressions if isinstance(p, exp.Alias)]
    if tuple(sorties) != c.colonnes or len(sorties) != len(arbre.expressions):
        raise ControleRefuse(
            "structure_invalide", "colonnes du résultat différentes de la compilation"
        )
    if RANGS in alias.values():
        raise ControleRefuse("relation_non_declaree", "les rangs ne se lisent pas dans le résultat")
    _jointures(arbre, alias, declare, rangs=False)
    _colonnes(arbre, alias, set(sorties))
    _groupes_et_seuil(arbre, c.params, k, exp.GTE)
    _agregation(arbre)
    _limite(arbre, c.params, max_lignes)


def _controler_groupes(c: Compilation, declare: _Declare, relations: set[str], k: int) -> None:
    arbre, alias = _preparer(c.groupes_sql, c, declare, relations)
    if len(arbre.expressions) != 1 or not isinstance(arbre.expressions[0], exp.ArrayAgg):
        raise ControleRefuse("structure_invalide", "les groupes doivent être un tableau de rangs")
    _jointures(arbre, alias, declare, rangs=True)
    _colonnes(arbre, alias, set())
    if RANGS not in alias.values():
        raise ControleRefuse("structure_invalide", "rangs absents des groupes")
    _groupes_et_seuil(arbre, c.params, k, exp.GTE)


def _controler_masques(c: Compilation, declare: _Declare, relations: set[str], k: int) -> None:
    arbre, alias = _preparer(c.masques_sql, c, declare, relations)
    source = _from(arbre)
    interieur = (
        source.this.this if source is not None and isinstance(source.this, exp.Subquery) else None
    )
    if (
        len(arbre.expressions) != 1
        or not isinstance(arbre.expressions[0], exp.Count)
        or not isinstance(interieur, exp.Select)
    ):
        raise ControleRefuse("structure_invalide", "les groupes écartés doivent être comptés")
    _jointures(interieur, alias, declare, rangs=False)
    _colonnes(arbre, alias, set())
    _groupes_et_seuil(interieur, c.params, k, exp.LT)
