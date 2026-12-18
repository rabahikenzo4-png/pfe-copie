"""Chargement et validation du catalogue des données (`policy/catalogue.yaml`).

Le catalogue est la source de vérité unique des colonnes, de leur groupe et de leur sensibilité
(rapport v2, parties 2.2 et 3.3). Il est validé en deux temps :
  1. le contrat JSON (`policy/schemas/catalogue.schema.json`), figé en P0.3 ;
  2. des règles de cohérence que le schéma ne sait pas exprimer (produits connus, flux complets…).

Un catalogue invalide lève `CatalogueError` qui liste **tous** les problèmes (comme `sga.settings`).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator, FormatChecker

from sga.synthetic.domains import PRODUIT_CODES, PRODUITS_AVEC_SCORE

# Dans l'image Docker, le dépôt n'est pas au-dessus du paquet : SGA_RACINE désigne le dossier qui
# contient `policy/` (monté en lecture seule).
RACINE = Path(os.environ.get("SGA_RACINE") or Path(__file__).resolve().parents[4])
CATALOGUE_PATH = RACINE / "policy" / "catalogue.yaml"
SCHEMA_PATH = RACINE / "policy" / "schemas" / "catalogue.schema.json"

VUE = "copilot.client_360"
TABLE_IDENTITE = "core.client_identite"
SOURCES = {
    "core.client", "ref.wilaya", "ref.segment", "ref.categorie_client",
    "core.client_produit", "core.client_score", "core.mouvement_mensuel",
}  # fmt: skip

# Généralisation -> (colonne dérivée de la vue, type SQL, type attendu de la colonne de base).
GENERALISATIONS = {
    "tranche_age_10": ("tranche_age", "text", "entier"),
    "annee": ("annee_entree", "smallint", "date"),
}


class CatalogueError(ValueError):
    """Catalogue invalide : le message liste tous les problèmes trouvés."""

    def __init__(self, problemes: list[str]) -> None:
        self.problemes = problemes
        super().__init__("Catalogue invalide :\n  - " + "\n  - ".join(problemes))


@dataclass(frozen=True)
class Groupe:
    nom: str
    libelle: str
    rang: int | None
    modes_applicables: tuple[str, ...]


@dataclass(frozen=True)
class Colonne:
    nom: str
    table: str
    type: str
    groupe: str
    libelle: str
    description: str = ""
    source: str | None = None
    produit: str | None = None
    generalisation: str | None = None
    mois: int | None = None
    mesure: str | None = None

    @property
    def dans_la_vue(self) -> bool:
        return self.table == VUE

    @property
    def colonne_derivee(self) -> str | None:
        """Nom de la colonne généralisée exposée par la vue (ex. `tranche_age`), ou None."""
        gen = GENERALISATIONS.get(self.generalisation or "")
        return gen[0] if gen else None


@dataclass(frozen=True)
class Catalogue:
    version: int
    groupes: dict[str, Groupe]
    colonnes: tuple[Colonne, ...]

    def colonne(self, nom: str) -> Colonne:
        return next(c for c in self.colonnes if c.nom == nom)

    def du_groupe(self, groupe: str) -> tuple[Colonne, ...]:
        return tuple(c for c in self.colonnes if c.groupe == groupe)

    def rang(self, nom: str) -> int | None:
        return self.groupes[self.colonne(nom).groupe].rang

    @property
    def colonnes_de_la_vue(self) -> tuple[Colonne, ...]:
        return tuple(c for c in self.colonnes if c.dans_la_vue)

    def noms_de_la_vue(self) -> list[str]:
        """Colonnes de `copilot.client_360`, dans l'ordre : clé technique, puis le catalogue."""
        noms = ["id_client"]
        for c in self.colonnes_de_la_vue:
            noms.append(c.nom)
            if c.colonne_derivee:
                noms.append(c.colonne_derivee)
        return noms


def _erreurs_schema(data: Any, schema_path: Path) -> list[str]:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validateur = Draft202012Validator(schema, format_checker=FormatChecker())
    problemes = []
    for err in sorted(validateur.iter_errors(data), key=lambda e: list(map(str, e.path))):
        chemin = ".".join(str(p) for p in err.path) or "(racine)"
        problemes.append(f"{chemin} : {err.message}")
    return problemes


def _coherence(groupes: dict[str, Groupe], colonnes: tuple[Colonne, ...]) -> list[str]:
    p: list[str] = []
    noms = [c.nom for c in colonnes]
    p += [f"colonne en double : {n}" for n in sorted({n for n in noms if noms.count(n) > 1})]
    p += [f"groupe sans colonne : {g}" for g in groupes if not any(c.groupe == g for c in colonnes)]
    for g in groupes.values():
        if (g.rang is None) != (g.nom == "IDENTIFIANT"):
            p.append(f"groupe {g.nom} : seul IDENTIFIANT est hors rang (rang null)")
    derivees = {c.colonne_derivee for c in colonnes if c.colonne_derivee}
    p += [f"colonne {n} : nom réservé à une généralisation" for n in noms if n in derivees]
    p += [f"colonne {n} : nom réservé (clé technique)" for n in noms if n == "id_client"]

    vus: set[tuple] = set()
    for c in colonnes:
        ou = f"colonne {c.nom}"
        if c.groupe == "IDENTIFIANT":
            if c.table != TABLE_IDENTITE:
                p.append(f"{ou} : l'identifiant se lit dans {TABLE_IDENTITE}")
            continue
        if c.table != VUE:
            p.append(f"{ou} : toute colonne hors identifiant se lit dans {VUE}")
        if c.source not in SOURCES:
            p.append(f"{ou} : source absente ou inconnue ({c.source})")
            continue
        cle: tuple
        if c.source == "core.client_produit":
            cle = ("produit", c.produit)
            if c.groupe != "PRODUITS" or c.produit not in PRODUIT_CODES:
                p.append(f"{ou} : détention d'un produit connu attendue (groupe PRODUITS)")
        elif c.source == "core.client_score":
            if c.groupe == "SCORE_ATTRITION" and c.produit is None:
                cle = ("score", "attrition")
            elif c.groupe == "SCORES_APPETENCE" and c.produit in PRODUITS_AVEC_SCORE:
                cle = ("score", c.produit)
            else:
                p.append(f"{ou} : score d'attrition, ou d'appétence d'un produit qui en a un")
                cle = ("score", c.nom)
        elif c.source == "core.mouvement_mensuel":
            cle = ("flux", c.mois, c.mesure)
            if c.groupe != "FLUX" or c.mois is None or c.mesure is None:
                p.append(f"{ou} : un flux exige le groupe FLUX, un mois et une mesure")
        else:
            cle = ("nom", c.nom)
        if cle in vus:
            p.append(f"{ou} : double emploi de {cle[1:]} dans la source {c.source}")
        vus.add(cle)
        if c.groupe == "FLUX" and c.source != "core.mouvement_mensuel":
            p.append(f"{ou} : le groupe FLUX se lit dans core.mouvement_mensuel")
        if (c.mois is not None or c.mesure is not None) and c.groupe != "FLUX":
            p.append(f"{ou} : mois et mesure sont réservés aux flux")
        if c.produit is not None and c.source not in ("core.client_produit", "core.client_score"):
            p.append(f"{ou} : produit sans objet pour la source {c.source}")
        if c.generalisation:
            gen = GENERALISATIONS.get(c.generalisation)
            if gen is None:
                p.append(f"{ou} : généralisation {c.generalisation} non prise en charge")
            elif c.groupe != "QUASI_ID" or c.type != gen[2]:
                p.append(f"{ou} : {c.generalisation} s'applique à un quasi-identifiant {gen[2]}")
    return p


def charger_catalogue(
    chemin: Path = CATALOGUE_PATH, schema: Path = SCHEMA_PATH
) -> Catalogue:
    """Lit, valide (contrat puis cohérence) et type le catalogue ; lève `CatalogueError`."""
    try:
        data = yaml.safe_load(Path(chemin).read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise CatalogueError([f"YAML illisible : {exc}"]) from exc
    problemes = _erreurs_schema(data, schema)
    if problemes:
        raise CatalogueError(problemes)
    groupes = {
        nom: Groupe(nom, g["libelle"], g["rang"], tuple(g["modes_applicables"]))
        for nom, g in data["groupes"].items()
    }
    colonnes = tuple(Colonne(**c) for c in data["colonnes"])
    problemes = _coherence(groupes, colonnes)
    if problemes:
        raise CatalogueError(problemes)
    return Catalogue(data["version"], groupes, colonnes)
