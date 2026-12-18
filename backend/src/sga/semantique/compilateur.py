"""Compilateur SQL de la requête sémantique validée (refonte v2, P6.4 ; rapport v2, partie 7).

Le LLM ne produit aucun SQL : tout le texte SQL vient d'ici, du modèle relu (`semantic/modele.yaml`)
et de valeurs **liées** (`%(pN)s`, jamais concaténées). Une requête validée donne trois textes qui
partagent les mêmes jointures, filtres et groupes :

- `sql` : les groupes avec leurs indicateurs, `HAVING COUNT(DISTINCT id_client) >= k` ;
- `groupes_sql` : pour l'anti-inférence, une ligne par groupe libéré = tableau des rangs
  `securite.client_index` de ses clients (même découpage que `sql`) ;
- `masques_sql` : le nombre de groupes écartés parce qu'ils ont moins de k clients.

Choix de conception :
- racine `core.client` ; chaque table 1-N restreinte (produit, modèle de score, dernier calcul) a un
  alias par restriction, avec la restriction dans le `ON` (jamais dans le `WHERE`) : une ligne
  au plus par client, donc aucune multiplication ;
- « dernier calcul » s'écrit `NOT EXISTS (... date_calcul > ...)`, pas `MAX` : aucun `MIN` ni
  `MAX` n'apparaît dans le SQL compilé (règle non négociable n° 7) :
  le contrôle P6.5 peut donc les refuser tous ;
- `LEFT JOIN` partout : aucun client n'est perdu par une jointure ;
- `GROUP BY` sur les expressions, pas sur les alias (un alias peut masquer une colonne d'entrée).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from sga.pdp.acces import Mode
from sga.semantique.modele import Champ, Jointure, ModeleSemantique
from sga.semantique.validation import Filtre, RequeteValidee

COLONNE_EFFECTIF = "n"
ALIAS_RACINE = "c"
RANGS = "securite.client_index"
_GABARIT = re.compile(r"\{(\w+)\}")
_OPERATEURS = {"=": "=", "!=": "<>", ">": ">", ">=": ">=", "<": "<", "<=": "<="}


class ErreurCompilation(Exception):  # noqa: N818 - nom métier
    """Compilation impossible (le pipeline refuse, fail-closed). `motif` : code stable."""

    def __init__(self, motif: str, detail: str) -> None:
        super().__init__(f"{motif} : {detail}")
        self.motif, self.detail = motif, detail


@dataclass(frozen=True)
class Compilation:
    sql: str
    params: Mapping[str, Any]  # partagés par les trois textes (psycopg ignore les clés inutilisées)
    colonnes: tuple[str, ...]  # colonnes du résultat : axes, indicateurs, puis `n`
    groupes_sql: str
    masques_sql: str
    relations: tuple[str, ...]  # tables lues (contrôle P6.5 : seules les relations déclarées)


Chemins = Callable[[str], tuple[Jointure, ...]]


class _Plan:
    """Assemble jointures, alias et paramètres d'une requête."""

    def __init__(self, modele: ModeleSemantique, chemin: Chemins) -> None:
        self.modele, self.chemin = modele, chemin
        self.params: dict[str, Any] = {}
        self.alias: dict[tuple[str, tuple | None], str] = {(modele.racine, None): ALIAS_RACINE}
        self.jointures: list[str] = []
        self.relations: dict[str, None] = {modele.tables[modele.racine].relation: None}
        self._sous_requetes = 0

    def lier(self, valeur: Any) -> str:
        nom = f"p{len(self.params)}"
        self.params[nom] = valeur
        return f"%({nom})s"

    # --- alias et jointures --------------------------------------------------------------------
    @staticmethod
    def _cle(champ: Champ | None, produit: str | None) -> tuple | None:
        r = champ.restriction if champ is not None else None
        return None if r is None else (r.colonne, r.rendre(produit), r.dernier)

    def alias_de(self, champ: Champ, produit: str | None) -> str:
        existant = self.alias.get((champ.table, self._cle(champ, produit)))
        if existant is not None:
            return existant
        parent = ALIAS_RACINE
        try:
            etapes = self.chemin(champ.table)
        except ValueError as exc:
            raise ErreurCompilation("chemin_introuvable", str(exc)) from exc
        for i, etape in enumerate(etapes):
            derniere = i == len(etapes) - 1
            parent = self._joindre(etape, parent, champ if derniere else None, produit)
        return parent

    def _joindre(
        self, etape: Jointure, parent: str, champ: Champ | None, produit: str | None
    ) -> str:
        restriction = champ.restriction if champ is not None else None
        cle = self._cle(champ, produit)
        if (etape.vers, cle) in self.alias:
            return self.alias[(etape.vers, cle)]
        table = self.modele.tables[etape.vers]
        alias = f"j{len(self.alias)}"
        self.alias[(etape.vers, cle)] = alias
        self.relations.setdefault(table.relation, None)
        condition = [f"{alias}.{etape.cle_vers} = {parent}.{etape.cle_de}"]
        if restriction is not None:
            condition.append(
                f"{alias}.{restriction.colonne} = {self.lier(restriction.rendre(produit))}"
            )
            if restriction.dernier:
                self._sous_requetes += 1
                recent = f"r{self._sous_requetes}"
                condition.append(
                    f"NOT EXISTS (SELECT 1 FROM {table.relation} AS {recent} "
                    f"WHERE {recent}.{etape.cle_vers} = {alias}.{etape.cle_vers} "
                    f"AND {recent}.{restriction.colonne} = {alias}.{restriction.colonne} "
                    f"AND {recent}.{restriction.dernier} > {alias}.{restriction.dernier})"
                )
        self.jointures.append(
            f"LEFT JOIN {table.relation} AS {alias} ON " + " AND ".join(condition)
        )
        return alias

    # --- expressions ---------------------------------------------------------------------------
    def expression(self, champ: str, produit: str | None) -> str:
        c = self.modele.champs[champ]
        alias = self.alias_de(c, produit if c.par else None)
        return c.expression.replace("{t}", alias)

    def formule(self, indicateur: str, produit: str | None) -> str:
        ind = self.modele.indicateurs[indicateur]

        def remplacer(m: re.Match[str]) -> str:
            nom = m.group(1)
            if nom == "id_client":
                return f"{ALIAS_RACINE}.id_client"
            if nom not in ind.champs:
                raise ErreurCompilation("formule_invalide", f"{indicateur} : {{{nom}}} non déclaré")
            return self.expression(nom, produit)

        return _GABARIT.sub(remplacer, ind.formule)

    def filtre(self, f: Filtre) -> str:
        modele_f = self.modele.filtres[f.nom]
        expression = self.expression(modele_f.champ, modele_f.produit)
        if f.op == "dans":
            return f"{expression} IN ({', '.join(self.lier(v) for v in f.valeur)})"
        return f"{expression} {_OPERATEURS[f.op]} {self.lier(f.valeur)}"


def _verifier_modes(
    requete: RequeteValidee, modele: ModeleSemantique, modes: Mapping[str, Mode] | None
) -> None:
    """Défense en profondeur : jamais de forme exacte sur une colonne généralisée."""
    if modes is None:
        return
    for champ, produit in requete.champs(modele):
        for colonne in modele.colonnes_catalogue(champ, produit):
            mode = modes.get(colonne)
            if mode is None or mode is Mode.REFUSE:
                raise ErreurCompilation("mode_absent", f"colonne {colonne} sans mode accordé")
            if mode is Mode.GENERALISE and modele.champs[champ].forme == "exacte":
                raise ErreurCompilation(
                    "mode_incompatible",
                    f"{champ} : forme exacte sur la colonne généralisée {colonne}",
                )


def compiler(
    requete: RequeteValidee,
    modele: ModeleSemantique,
    k: int,
    *,
    modes: Mapping[str, Mode] | None = None,
    chemin: Chemins | None = None,
) -> Compilation:
    """`k` : seuil de k-anonymat (aucune valeur par défaut). `modes` : colonne -> mode accordé par
    le PDP. `chemin` : plus court chemin de jointures (Neo4j `shortestPath`, sinon l'oracle pur)."""
    if k < 1:
        raise ErreurCompilation("k_invalide", "le seuil de k-anonymat doit être positif")
    _verifier_modes(requete, modele, modes)
    plan = _Plan(modele, chemin or modele.chemin)

    axes = [(d, plan.expression(modele.dimensions[d].champ, None)) for d in requete.dimensions]
    mesures = [(i.cle, plan.formule(i.nom, i.produit)) for i in requete.indicateurs]
    conditions = [plan.filtre(f) for f in requete.filtres]
    effectif = f"COUNT(DISTINCT {ALIAS_RACINE}.id_client)"
    seuil = plan.lier(k)

    racine = modele.tables[modele.racine].relation
    source = f"FROM {racine} AS {ALIAS_RACINE}" + "".join(f" {j}" for j in plan.jointures)
    where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    group = f" GROUP BY {', '.join(e for _, e in axes)}" if axes else ""
    having = f" HAVING {effectif} >= {seuil}"

    select = ", ".join(
        [f"{e} AS {nom}" for nom, e in axes]
        + [f"{e} AS {nom}" for nom, e in mesures]
        + [f"{effectif} AS {COLONNE_EFFECTIF}"]
    )
    if requete.tri is not None:
        cle, sens = requete.tri
        ordre = [f"{cle} {sens.upper()}"] + [nom for nom, _ in axes if nom != cle]
    else:
        ordre = [nom for nom, _ in axes] or [f"{COLONNE_EFFECTIF} DESC"]
    limite = plan.lier(requete.limite)
    sql = (
        f"SELECT {select} {source}{where}{group}{having} ORDER BY {', '.join(ordre)} LIMIT {limite}"
    )

    groupes_sql = (
        f"SELECT array_agg(DISTINCT x.idx) {source} "
        f"JOIN {RANGS} AS x ON x.id_client = {ALIAS_RACINE}.id_client{where}{group}{having}"
    )
    masques_sql = (
        f"SELECT COUNT(*) FROM (SELECT 1 {source}{where}{group} "
        f"HAVING {effectif} < {seuil}) AS ecartes"
    )
    return Compilation(
        sql=sql,
        params=dict(plan.params),
        colonnes=tuple(nom for nom, _ in axes)
        + tuple(nom for nom, _ in mesures)
        + (COLONNE_EFFECTIF,),
        groupes_sql=groupes_sql,
        masques_sql=masques_sql,
        relations=tuple(plan.relations) + (RANGS,),
    )
