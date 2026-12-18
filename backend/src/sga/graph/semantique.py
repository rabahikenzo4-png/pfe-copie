"""Graphe sémantique Neo4j (refonte v2, P6.2) : généré, jamais édité à la main.

Voir le rapport v2, partie 6.

Sources : `semantic/modele.yaml` (tables, jointures, indicateurs, dimensions, filtres, synonymes),
`policy/catalogue.yaml` (colonnes, groupes), `policy/matrice.yaml` (familles, postes, finalités,
`PEUT_VOIR`) et les référentiels (`sga.synthetic.domains`, source de `ref.produit` et
`ref.modele_score`). Le graphe ne contient **aucune personne** : des postes et des droits.

`amorcer` supprime puis recrée tous les nœuds de ces étiquettes (le graphe est une projection : rien
n'y est conservé d'un amorçage à l'autre). Les lectures du pipeline (contexte visible, chemins de
jointure) sont aussi ici, pour garder toute la connaissance de Cypher dans ce module.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import Any

from neo4j import Driver

from sga.pdp.acces.matrice import Matrice
from sga.semantique.modele import Jointure, ModeleSemantique
from sga.synthetic.domains import MODELES_SCORE, PRODUITS

ETIQUETTES = (
    "Table", "Colonne", "Groupe", "Indicateur", "Dimension", "Filtre", "Produit", "ModeleScore",
    "Synonyme", "Famille", "Poste", "Finalite", "VersionSemantique",
)  # fmt: skip

CONTRAINTES = [
    f"CREATE CONSTRAINT {e.lower()}_cle IF NOT EXISTS FOR (n:{e}) REQUIRE n.{cle} IS UNIQUE"
    for e, cle in (
        ("Table", "nom"), ("Colonne", "nom"), ("Groupe", "nom"), ("Indicateur", "nom"),
        ("Dimension", "nom"), ("Filtre", "nom"), ("Produit", "code"), ("ModeleScore", "code"),
        ("Famille", "code"), ("Poste", "code"), ("Finalite", "code"),
    )
]  # fmt: skip


class GrapheIndisponible(Exception):  # noqa: N818 - nom métier
    """Neo4j injoignable ou graphe incomplet : le Copilot répond 503 semantique_indisponible."""


# --- lignes à projeter (pures, testées sans Neo4j) ---------------------------------------------
def _tables_par_relation(modele: ModeleSemantique) -> dict[str, str]:
    return {t.relation: t.nom for t in modele.tables.values()}


def lignes(modele: ModeleSemantique, matrice: Matrice) -> dict[str, list[dict[str, Any]]]:
    cat = modele.catalogue
    par_relation = _tables_par_relation(modele)
    tables = [
        {"nom": t.nom, "relation": t.relation, "grain": t.grain} for t in modele.tables.values()
    ]
    jointures = [
        {"de": j.de, "vers": j.vers, "cle_de": j.cle_de, "cle_vers": j.cle_vers,
         "cardinalite": j.cardinalite}
        for j in modele.jointures
    ]  # fmt: skip
    colonnes = [
        {"nom": c.nom, "type": c.type, "groupe": c.groupe, "libelle": c.libelle,
         "rang": cat.groupes[c.groupe].rang, "table": par_relation.get(c.source or c.table)}
        for c in cat.colonnes
    ]  # fmt: skip
    groupes = [{"nom": g.nom, "rang": g.rang, "libelle": g.libelle} for g in cat.groupes.values()]

    def colonnes_de(champs: Sequence[str], produits: Sequence[str]) -> list[str]:
        noms: set[str] = set()
        for champ in champs:
            for p in produits if modele.champs[champ].par else (None,):
                noms.update(modele.colonnes_catalogue(champ, p))
        return sorted(noms)

    indicateurs = []
    for i in modele.indicateurs.values():
        produits = modele.produits_indicateur(i.nom)
        indicateurs.append(
            {"nom": i.nom, "libelle": i.libelle, "par": i.par, "produits": list(produits),
             "colonnes": colonnes_de(i.champs, produits)}
        )  # fmt: skip
    dimensions = [
        {"nom": d.nom, "libelle": d.libelle, "forme": modele.champs[d.champ].forme,
         "colonnes": colonnes_de([d.champ], ())}
        for d in modele.dimensions.values()
    ]  # fmt: skip
    filtres = [
        {"nom": f.nom, "produit": f.produit, "type": modele.champs[f.champ].type,
         "forme": modele.champs[f.champ].forme,
         "colonnes": sorted(modele.colonnes_catalogue(f.champ, f.produit))}
        for f in modele.filtres.values()
    ]  # fmt: skip
    produits = [{"code": c, "libelle": lib, "famille_produit": fam} for c, lib, fam in PRODUITS]
    modeles_score = [
        {"code": c, "libelle": lib, "type": t, "produit": p} for c, lib, t, p in MODELES_SCORE
    ]
    synonymes = [
        {"texte": s.texte, "cible": s.cible, "valeur": s.valeur} for s in modele.synonymes
    ]
    familles = [
        {"code": f.code, "libelle": f.libelle, "habilitation": f.habilitation,
         "finalites": sorted(f.finalites)}
        for f in matrice.familles.values()
    ]  # fmt: skip
    postes = [
        {"code": p.code, "libelle": p.libelle, "famille": p.famille, "produit": p.produit}
        for p in matrice.postes.values()
    ]
    peut_voir = [
        {"famille": f, "groupe": g, "mode": r.mode.value, "export": r.export, "portee": r.portee}
        for f, regles in matrice.acces.items()
        for g, r in regles.items()
    ]
    return {
        "tables": tables, "jointures": jointures, "colonnes": colonnes, "groupes": groupes,
        "indicateurs": indicateurs, "dimensions": dimensions, "filtres": filtres,
        "produits": produits, "modeles_score": modeles_score, "synonymes": synonymes,
        "familles": familles, "postes": postes, "peut_voir": peut_voir,
    }  # fmt: skip


def empreinte(donnees: dict[str, list[dict[str, Any]]]) -> str:
    texte = json.dumps(donnees, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(texte.encode()).hexdigest()[:16]


# --- écriture ----------------------------------------------------------------------------------
_CREATIONS = [
    ("groupes", "UNWIND $l AS g CREATE (:Groupe {nom: g.nom, rang: g.rang, libelle: g.libelle})"),
    ("tables", "UNWIND $l AS t CREATE (:Table {nom: t.nom, relation: t.relation, grain: t.grain})"),
    ("jointures",
     "UNWIND $l AS j MATCH (a:Table {nom: j.de}), (b:Table {nom: j.vers}) "
     "CREATE (a)-[:JOINT_AVEC {cle_de: j.cle_de, cle_vers: j.cle_vers, "
     "cardinalite: j.cardinalite}]->(b)"),
    ("colonnes",
     "UNWIND $l AS c CREATE (col:Colonne {nom: c.nom, type: c.type, groupe: c.groupe, "
     "rang: c.rang, libelle: c.libelle}) "
     "WITH col, c MATCH (g:Groupe {nom: c.groupe}) CREATE (col)-[:DU_GROUPE]->(g) "
     "WITH col, c OPTIONAL MATCH (t:Table {nom: c.table}) "
     "FOREACH (_ IN CASE WHEN t IS NULL THEN [] ELSE [1] END | CREATE (col)-[:DANS]->(t))"),
    ("produits",
     "UNWIND $l AS p CREATE (:Produit {code: p.code, libelle: p.libelle, "
     "famille_produit: p.famille_produit})"),
    ("modeles_score",
     "UNWIND $l AS m CREATE (ms:ModeleScore {code: m.code, libelle: m.libelle, type: m.type}) "
     "WITH ms, m MATCH (p:Produit {code: m.produit}) CREATE (p)-[:A_POUR_SCORE]->(ms)"),
    ("indicateurs",
     "UNWIND $l AS i CREATE (n:Indicateur {nom: i.nom, libelle: i.libelle, par: i.par}) "
     "WITH n, i UNWIND i.colonnes AS c MATCH (col:Colonne {nom: c}) CREATE (n)-[:UTILISE]->(col)"),
    ("indicateurs",
     "UNWIND $l AS i MATCH (n:Indicateur {nom: i.nom}) "
     "WITH n, i UNWIND i.produits AS p MATCH (pr:Produit {code: p}) "
     "CREATE (n)-[:PAR_PRODUIT]->(pr)"),
    ("dimensions",
     "UNWIND $l AS d CREATE (n:Dimension {nom: d.nom, libelle: d.libelle, forme: d.forme}) "
     "WITH n, d UNWIND d.colonnes AS c MATCH (col:Colonne {nom: c}) CREATE (n)-[:SUR]->(col)"),
    ("filtres",
     "UNWIND $l AS f CREATE (n:Filtre {nom: f.nom, produit: f.produit, type: f.type, "
     "forme: f.forme}) "
     "WITH n, f UNWIND f.colonnes AS c MATCH (col:Colonne {nom: c}) CREATE (n)-[:SUR]->(col)"),
    ("synonymes",
     "UNWIND $l AS s CREATE (n:Synonyme {texte: s.texte, cible: s.cible, valeur: s.valeur}) "
     "WITH n, s MATCH (x) WHERE (s.cible = 'produit' AND x:Produit AND x.code = s.valeur) "
     "OR (s.cible = 'indicateur' AND x:Indicateur AND x.nom = s.valeur) "
     "OR (s.cible = 'dimension' AND x:Dimension AND x.nom = s.valeur) "
     "CREATE (n)-[:DESIGNE]->(x)"),
    ("familles",
     "UNWIND $l AS f CREATE (n:Famille {code: f.code, libelle: f.libelle, "
     "habilitation: f.habilitation}) "
     "WITH n, f UNWIND f.finalites AS fin MERGE (x:Finalite {code: fin}) "
     "CREATE (n)-[:PEUT_DECLARER]->(x)"),
    ("postes",
     "UNWIND $l AS p MATCH (f:Famille {code: p.famille}) "
     "CREATE (n:Poste {code: p.code, libelle: p.libelle, "
     "attribut_portee: CASE WHEN p.produit IS NULL THEN null ELSE 'produit' END}) "
     "CREATE (n)-[:RATTACHE_A]->(f) "
     "WITH n, p MATCH (pr:Produit {code: p.produit}) CREATE (n)-[:LIMITE_A]->(pr)"),
    ("peut_voir",
     "UNWIND $l AS a MATCH (f:Famille {code: a.famille}), (g:Groupe {nom: a.groupe}) "
     "CREATE (f)-[:PEUT_VOIR {mode: a.mode, export: a.export, portee: a.portee}]->(g)"),
]


def amorcer(driver: Driver, modele: ModeleSemantique, matrice: Matrice) -> str:
    """Regénère tout le graphe sémantique. Retourne l'empreinte des données projetées."""
    donnees = lignes(modele, matrice)
    marque = empreinte(donnees)
    with driver.session() as session:
        for contrainte in CONTRAINTES:
            session.run(contrainte).consume()
        session.execute_write(lambda tx: _regenerer(tx, donnees, marque))
    return marque


def _regenerer(tx, donnees: dict[str, list[dict[str, Any]]], marque: str) -> None:
    tx.run(
        "MATCH (n) WHERE any(e IN labels(n) WHERE e IN $etiquettes) DETACH DELETE n",
        etiquettes=list(ETIQUETTES),
    ).consume()
    for cle, requete in _CREATIONS:
        tx.run(requete, l=donnees[cle]).consume()
    tx.run("CREATE (:VersionSemantique {empreinte: $e})", e=marque).consume()


# --- lectures du pipeline ----------------------------------------------------------------------
_CANDIDATS = """
MATCH (f:Famille {code: $famille})
MATCH (n) WHERE n:Indicateur OR n:Dimension OR n:Filtre
OPTIONAL MATCH (n)-[:UTILISE|SUR]->(:Colonne)-[:DU_GROUPE]->(g:Groupe)
WITH f, n, collect(DISTINCT g) AS groupes
WHERE all(g IN groupes WHERE EXISTS {
  MATCH (f)-[a:PEUT_VOIR]->(g) WHERE a.mode <> 'REFUSE' })
RETURN labels(n)[0] AS type, n.nom AS nom
"""

_SYNONYMES = """
MATCH (s:Synonyme)-[:DESIGNE]->(x)
RETURN s.texte AS texte, s.cible AS cible, s.valeur AS valeur
"""

_CHEMIN = """
MATCH (a:Table {nom: $racine}), (b:Table {nom: $cible})
MATCH p = shortestPath((a)-[:JOINT_AVEC*..6]->(b))
RETURN [r IN relationships(p) | {de: startNode(r).nom, vers: endNode(r).nom,
        cle_de: r.cle_de, cle_vers: r.cle_vers, cardinalite: r.cardinalite}] AS etapes
"""


class GrapheSemantique:
    """Accès en lecture au graphe pour le pipeline. Toute erreur devient `GrapheIndisponible`."""

    def __init__(self, driver: Driver) -> None:
        self._driver = driver

    def _lire(self, requete: str, **params: Any) -> list[dict[str, Any]]:
        try:
            with self._driver.session() as session:
                return [r.data() for r in session.run(requete, **params)]
        except Exception as exc:  # Neo4j arrêté, délai dépassé, requête invalide : fail-closed
            raise GrapheIndisponible(str(exc)) from exc

    def version(self) -> str:
        lignes_ = self._lire("MATCH (v:VersionSemantique) RETURN v.empreinte AS e")
        if len(lignes_) != 1:
            raise GrapheIndisponible("graphe sémantique absent : lancer python -m sga.graph seed")
        return lignes_[0]["e"]

    def candidats(self, famille: str) -> dict[str, set[str]]:
        """Indicateurs, dimensions et filtres dont aucune colonne n'est refusée à la famille
        (`PEUT_VOIR`). Le PDP affine ensuite (habilitation MLS, portée produit, généralisation)."""
        sortie: dict[str, set[str]] = {"Indicateur": set(), "Dimension": set(), "Filtre": set()}
        for ligne in self._lire(_CANDIDATS, famille=famille):
            sortie[ligne["type"]].add(ligne["nom"])
        return sortie

    def synonymes(self) -> list[tuple[str, str, str]]:
        return [(r["texte"], r["cible"], r["valeur"]) for r in self._lire(_SYNONYMES)]

    def chemin(self, racine: str, cible: str) -> tuple[Jointure, ...]:
        if racine == cible:
            return ()
        lignes_ = self._lire(_CHEMIN, racine=racine, cible=cible)
        if not lignes_:
            raise ValueError(f"aucun chemin de jointure vers {cible!r}")
        return tuple(Jointure(**e) for e in lignes_[0]["etapes"])
