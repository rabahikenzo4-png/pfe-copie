"""Chargement et validation du modèle sémantique (`semantic/modele.yaml`, refonte v2, P6.1).

Deux temps, comme le catalogue : le contrat JSON (`semantic/modele.schema.json`), puis les règles de
cohérence que le schéma ne sait pas exprimer (références croisées, gabarits, colonnes du catalogue,
produits et modèles de score connus, chemins de jointure). Un modèle invalide lève `ModeleError`,
qui liste **tous** les problèmes. Aucun import LLM : ce paquet est déterministe.
"""

from __future__ import annotations

import json
import re
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from sga.policy.catalogue import RACINE, Catalogue, charger_catalogue
from sga.synthetic.domains import MODELES_SCORE, PRODUIT_CODES

MODELE_PATH = RACINE / "semantic" / "modele.yaml"
SCHEMA_PATH = RACINE / "semantic" / "modele.schema.json"

ID_CLIENT = "id_client"
TABLE_INTERDITE = "core.client_identite"  # le radical : jamais lu par le Copilot
_GABARIT = re.compile(r"\{([a-z_]+)\}")
_EXTREMUM = re.compile(r"\b(MIN|MAX)\s*\(", re.IGNORECASE)
_DANGEREUX = (";", "--", "/*", "*/")
# Valeurs admises pour une restriction : le domaine de la colonne restreinte.
DOMAINES_RESTRICTION: dict[tuple[str, str], frozenset[str]] = {
    ("core.client_produit", "code_produit"): frozenset(PRODUIT_CODES),
    ("core.client_score", "code_modele"): frozenset(code for code, *_ in MODELES_SCORE),
}


class ModeleError(ValueError):
    def __init__(self, problemes: list[str]) -> None:
        self.problemes = problemes
        super().__init__("Modèle sémantique invalide :\n  - " + "\n  - ".join(problemes))


@dataclass(frozen=True)
class Table:
    nom: str
    relation: str
    grain: str
    cle: str | None = None


@dataclass(frozen=True)
class Jointure:
    de: str
    vers: str
    cle_de: str
    cle_vers: str
    cardinalite: str  # "N-1" | "1-N"


@dataclass(frozen=True)
class Restriction:
    colonne: str
    valeur: str  # gabarit : "{produit}", "app_{produit}" ou une constante
    dernier: str | None = None  # colonne de date : seule la dernière valeur est gardée

    def rendre(self, produit: str | None) -> str:
        return self.valeur.replace("{produit}", produit or "")


@dataclass(frozen=True)
class Champ:
    nom: str
    table: str
    expression: str
    type: str
    catalogue: Any  # str | {"groupe", "produit"?} | {"mesure"}
    forme: str = "exacte"
    par: str | None = None
    restriction: Restriction | None = None


@dataclass(frozen=True)
class Indicateur:
    nom: str
    libelle: str
    formule: str
    champs: tuple[str, ...]
    par: str | None = None


@dataclass(frozen=True)
class Dimension:
    nom: str
    libelle: str
    champ: str


@dataclass(frozen=True)
class Filtre:
    nom: str
    champ: str
    produit: str | None = None


@dataclass(frozen=True)
class Equivalence:
    de: str
    vers: str
    raison: str


@dataclass(frozen=True)
class Synonyme:
    texte: str
    cible: str  # "produit" | "indicateur" | "dimension"
    valeur: str


@dataclass(frozen=True)
class ModeleSemantique:
    racine: str
    tables: dict[str, Table]
    jointures: tuple[Jointure, ...]
    champs: dict[str, Champ]
    indicateurs: dict[str, Indicateur]
    dimensions: dict[str, Dimension]
    filtres: dict[str, Filtre]
    equivalences: tuple[Equivalence, ...]
    synonymes: tuple[Synonyme, ...]
    catalogue: Catalogue

    # --- colonnes du catalogue (ce sur quoi le PDP décide) ------------------------------------
    def colonnes_catalogue(self, champ: str, produit: str | None = None) -> tuple[str, ...]:
        return resoudre(self.catalogue, self.champs[champ].catalogue, produit)

    def produits(self, champ: str) -> tuple[str, ...]:
        """Produits admis pour un champ paramétré (ceux qui ont une colonne et une restriction)."""
        c = self.champs[champ]
        if c.par is None:
            return ()
        return tuple(p for p in PRODUIT_CODES if _produit_admis(self, c, p))

    def produits_indicateur(self, indicateur: str) -> tuple[str, ...]:
        ind = self.indicateurs[indicateur]
        if ind.par is None:
            return ()
        admis = [set(self.produits(c)) for c in ind.champs if self.champs[c].par]
        return tuple(p for p in PRODUIT_CODES if all(p in a for a in admis))

    # --- chemins (oracle pur ; en production, Neo4j shortestPath sur JOINT_AVEC) --------------
    def chemin(self, cible: str) -> tuple[Jointure, ...]:
        """Plus court chemin de jointures depuis la racine (ValueError s'il n'y en a pas)."""
        precedent: dict[str, Jointure | None] = {self.racine: None}
        file = deque([self.racine])
        while file:
            courante = file.popleft()
            if courante == cible:
                etapes: list[Jointure] = []
                while (j := precedent[courante]) is not None:
                    etapes.append(j)
                    courante = j.de
                return tuple(reversed(etapes))
            for j in self.jointures:
                if j.de == courante and j.vers not in precedent:
                    precedent[j.vers] = j
                    file.append(j.vers)
        raise ValueError(f"aucun chemin de jointure vers {cible!r}")


def resoudre(catalogue: Catalogue, spec: Any, produit: str | None) -> tuple[str, ...]:
    """Colonnes du catalogue désignées par `spec` (voir l'en-tête de modele.yaml)."""
    if isinstance(spec, str):
        return (spec,) if any(c.nom == spec for c in catalogue.colonnes) else ()
    if "mesure" in spec:
        return tuple(c.nom for c in catalogue.colonnes if c.mesure == spec["mesure"])
    voulu = spec.get("produit")
    if voulu is not None:
        voulu = voulu.replace("{produit}", produit or "")
    return tuple(
        c.nom
        for c in catalogue.colonnes
        if c.groupe == spec["groupe"] and (voulu is None or c.produit == voulu)
    )


def _produit_admis(modele: ModeleSemantique, champ: Champ, produit: str) -> bool:
    if not resoudre(modele.catalogue, champ.catalogue, produit):
        return False
    r = champ.restriction
    if r is None:
        return True
    domaine = DOMAINES_RESTRICTION.get(
        (modele.tables[champ.table].relation, r.colonne), frozenset()
    )
    return r.rendre(produit) in domaine


# --- chargement ------------------------------------------------------------------------------
def _construire(data: dict[str, Any], catalogue: Catalogue) -> ModeleSemantique:
    champs = {}
    for nom, c in data["champs"].items():
        r = c.get("restriction")
        champs[nom] = Champ(
            nom, c["table"], c["expression"], c["type"], c["catalogue"], c.get("forme", "exacte"),
            c.get("par"), Restriction(r["colonne"], r["valeur"], r.get("dernier")) if r else None,
        )  # fmt: skip
    synonymes = []
    for s in data.get("synonymes", []):
        cible = next(k for k in s if k != "texte")
        synonymes.append(Synonyme(s["texte"], cible, s[cible]))
    return ModeleSemantique(
        racine=data["racine"],
        tables={
            n: Table(n, t["relation"], t["grain"], t.get("cle")) for n, t in data["tables"].items()
        },
        jointures=tuple(Jointure(**j) for j in data["jointures"]),
        champs=champs,
        indicateurs={
            n: Indicateur(n, i["libelle"], i["formule"], tuple(i["champs"]), i.get("par"))
            for n, i in data["indicateurs"].items()
        },
        dimensions={
            n: Dimension(n, d["libelle"], d["champ"]) for n, d in data["dimensions"].items()
        },
        filtres={n: Filtre(n, f["champ"], f.get("produit")) for n, f in data["filtres"].items()},
        equivalences=tuple(Equivalence(**e) for e in data.get("equivalences", [])),
        synonymes=tuple(synonymes),
        catalogue=catalogue,
    )


def _sur(texte: str) -> bool:
    return not any(d in texte for d in _DANGEREUX)


def _coherence(m: ModeleSemantique) -> list[str]:
    p: list[str] = []
    if m.racine not in m.tables:
        p.append(f"racine {m.racine!r} absente des tables")
        return p
    for t in m.tables.values():
        if t.relation == TABLE_INTERDITE:
            p.append(f"table {t.nom} : {TABLE_INTERDITE} (identifiant direct) est interdite")
    for j in m.jointures:
        if j.de not in m.tables or j.vers not in m.tables:
            p.append(f"jointure {j.de} -> {j.vers} : table inconnue")
    if p:
        return p
    for t in m.tables:
        try:
            m.chemin(t)
        except ValueError:
            p.append(f"table {t} : aucun chemin de jointure depuis la racine")
    restreignables = {j.vers for j in m.jointures if j.cardinalite == "1-N"}
    for c in m.champs.values():
        p += _coherence_champ(m, c, restreignables)
    for i in m.indicateurs.values():
        p += _coherence_indicateur(m, i)
    for d in m.dimensions.values():
        if d.champ not in m.champs:
            p.append(f"dimension {d.nom} : champ {d.champ!r} inconnu")
        elif m.champs[d.champ].par:
            p.append(f"dimension {d.nom} : un champ paramétré ne peut pas servir d'axe")
    for f in m.filtres.values():
        if f.champ not in m.champs:
            p.append(f"filtre {f.nom} : champ {f.champ!r} inconnu")
        elif bool(m.champs[f.champ].par) != (f.produit is not None):
            p.append(
                f"filtre {f.nom} : le produit est requis si et seulement si le champ est paramétré"
            )
        elif f.produit is not None and f.produit not in m.produits(f.champ):
            p.append(f"filtre {f.nom} : produit {f.produit!r} non admis pour {f.champ}")
    for e in m.equivalences:
        p += _coherence_equivalence(m, e)
    cibles = {"produit": set(PRODUIT_CODES), "indicateur": set(m.indicateurs),
              "dimension": set(m.dimensions)}  # fmt: skip
    for s in m.synonymes:
        if s.valeur not in cibles[s.cible]:
            p.append(f"synonyme {s.texte!r} : {s.cible} {s.valeur!r} inconnu")
    return p


def _coherence_champ(m: ModeleSemantique, c: Champ, restreignables: set[str]) -> list[str]:
    p: list[str] = []
    if c.table not in m.tables:
        return [f"champ {c.nom} : table {c.table!r} inconnue"]
    if set(_GABARIT.findall(c.expression)) != {"t"} or not _sur(c.expression):
        p.append(
            f"champ {c.nom} : l'expression doit citer {{t}} et seulement lui, sans ; ni commentaire"
        )
    if c.restriction is not None and c.table not in restreignables:
        p.append(f"champ {c.nom} : restriction sur une table qui n'est pas en 1-N")
    if c.forme == "generalisee" and isinstance(c.catalogue, str):
        groupe = m.catalogue.colonne(c.catalogue).groupe if _existe(m, c.catalogue) else None
        if groupe != "QUASI_ID":
            p.append(f"champ {c.nom} : seule une colonne QUASI_ID a une forme généralisée")
    if c.par:
        parametre = "{produit}" in str(c.catalogue) or (
            c.restriction is not None and "{produit}" in c.restriction.valeur
        )
        if not parametre:
            p.append(f"champ {c.nom} : paramétré par produit sans {{produit}} dans sa définition")
        elif not m.produits(c.nom):
            p.append(f"champ {c.nom} : aucun produit admis")
    elif c.restriction is not None and not _produit_admis(m, c, ""):
        p.append(f"champ {c.nom} : restriction {c.restriction.valeur!r} hors du domaine")
    elif c.restriction is None and not resoudre(m.catalogue, c.catalogue, None):
        p.append(f"champ {c.nom} : aucune colonne du catalogue ne correspond à {c.catalogue!r}")
    return p


def _existe(m: ModeleSemantique, colonne: str) -> bool:
    return any(c.nom == colonne for c in m.catalogue.colonnes)


def _coherence_indicateur(m: ModeleSemantique, i: Indicateur) -> list[str]:
    p: list[str] = []
    inconnus = [c for c in i.champs if c not in m.champs]
    if inconnus:
        return [f"indicateur {i.nom} : champs inconnus {inconnus}"]
    cites = set(_GABARIT.findall(i.formule))
    if cites != set(i.champs) | ({ID_CLIENT} & cites):
        p.append(
            f"indicateur {i.nom} : la formule doit citer exactement ses champs (et {{id_client}})"
        )
    if _EXTREMUM.search(i.formule):
        p.append(f"indicateur {i.nom} : MIN et MAX interdits (valeur d'un seul client)")
    if not _sur(i.formule):
        p.append(f"indicateur {i.nom} : ; et commentaires interdits")
    parametres = [c for c in i.champs if m.champs[c].par]
    if bool(parametres) != (i.par is not None):
        p.append(f"indicateur {i.nom} : `par` doit refléter ses champs paramétrés")
    elif i.par and not m.produits_indicateur(i.nom):
        p.append(f"indicateur {i.nom} : aucun produit admis")
    return p


def _coherence_equivalence(m: ModeleSemantique, e: Equivalence) -> list[str]:
    if e.de not in m.dimensions or e.vers not in m.dimensions:
        return [f"équivalence {e.de} -> {e.vers} : dimension inconnue"]
    de, vers = m.champs[m.dimensions[e.de].champ], m.champs[m.dimensions[e.vers].champ]
    if (de.forme, vers.forme) != ("exacte", "generalisee") or de.catalogue != vers.catalogue:
        return [f"équivalence {e.de} -> {e.vers} : de la forme exacte vers la forme généralisée "
                "d'une même colonne seulement"]  # fmt: skip
    return []


def charger_modele(
    chemin: Path = MODELE_PATH,
    schema: Path = SCHEMA_PATH,
    catalogue: Catalogue | None = None,
) -> ModeleSemantique:
    data = yaml.safe_load(chemin.read_text(encoding="utf-8"))
    validateur = Draft202012Validator(json.loads(schema.read_text(encoding="utf-8")))
    erreurs = sorted(
        f"{'/'.join(str(x) for x in e.absolute_path) or '(racine)'} : {e.message}"
        for e in validateur.iter_errors(data)
    )
    if erreurs:
        raise ModeleError(erreurs)
    modele = _construire(data, catalogue or charger_catalogue())
    problemes = _coherence(modele)
    if problemes:
        raise ModeleError(problemes)
    return modele
