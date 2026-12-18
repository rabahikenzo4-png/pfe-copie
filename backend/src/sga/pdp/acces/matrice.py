"""Chargement et vérification de la matrice d'accès (`policy/matrice.yaml`).

La matrice est validée en deux temps : le contrat JSON (`policy/schemas/matrice.schema.json`, P0.3),
puis les **invariants durs** du rapport v2 (parties 3.5, 4 et 8.2) que le schéma ne sait pas
exprimer. Les mêmes invariants servent à écarter les matrices candidates de l'optimiseur (P7) ;
`sga.pdp.acces.z3_preuves` les prouve ensuite sur le comportement du PDP.
Un fichier invalide lève `MatriceError`, qui liste tous les problèmes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator, FormatChecker

from sga.pdp.acces.modele import FINALITE_EXPORT, Mode, rang_effectif
from sga.policy.catalogue import RACINE, Catalogue, charger_catalogue
from sga.synthetic.domains import PRODUIT_CODES

MATRICE_PATH = RACINE / "policy" / "matrice.yaml"
SCHEMA_PATH = RACINE / "policy" / "schemas" / "matrice.schema.json"
PLAFOND_EXPORT_DEFAUT = 5000
HABILITATION_MAX = 4

# Contraintes métier dures (rapport v2, partie 8.2) : (famille, groupe) -> mode imposé,
# l'exigence « sans montants » du marketing et des produits.
CONTRAINTES_METIER = {("MKT", "FLUX"): Mode.REFUSE, ("PRD", "FLUX"): Mode.REFUSE}
PORTEE_PRODUIT = "produit_du_poste"
PORTEE_TOUTES = "toutes"
# ABAC : seul cas où le poste filtre les droits (rapport v2, partie 3.2) : un chef de produit ne
# voit que le score d'appétence de son produit.
CONTRAINTES_PORTEE = {("PRD", "SCORES_APPETENCE"): PORTEE_PRODUIT}


class MatriceError(ValueError):
    """Matrice invalide : le message liste tous les problèmes trouvés."""

    def __init__(self, problemes: list[str]) -> None:
        self.problemes = problemes
        super().__init__("Matrice invalide :\n  - " + "\n  - ".join(problemes))


@dataclass(frozen=True)
class Regle:
    mode: Mode
    export: bool = False  # la colonne peut figurer dans un export finalisé
    portee: str = PORTEE_TOUTES

    @property
    def exportable(self) -> bool:
        return self.export or self.mode is Mode.EXPORT_FINALISE


@dataclass(frozen=True)
class Famille:
    code: str
    libelle: str
    habilitation: int
    finalites: frozenset[str]


@dataclass(frozen=True)
class Poste:
    code: str
    libelle: str
    famille: str
    produit: str | None = None


@dataclass(frozen=True)
class Matrice:
    version: int
    k: int
    plafond_export: int
    familles: dict[str, Famille]
    postes: dict[str, Poste]
    acces: dict[str, dict[str, Regle]]

    def regle(self, famille: str, groupe: str) -> Regle:
        return self.acces[famille][groupe]

    @property
    def libelle_version(self) -> str:
        return f"matrice-v{self.version}"


def _regle(brut: Any) -> Regle:
    if isinstance(brut, str):
        return Regle(Mode(brut))
    return Regle(Mode(brut["mode"]), bool(brut.get("export", False)),
                 brut.get("portee", PORTEE_TOUTES))  # fmt: skip


def _problemes_contrat(data: Any, schema_path: Path) -> list[str]:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validateur = Draft202012Validator(schema, format_checker=FormatChecker())
    erreurs = sorted(validateur.iter_errors(data), key=lambda e: list(map(str, e.path)))
    return [f"{'.'.join(map(str, e.path)) or '(racine)'} : {e.message}" for e in erreurs]


def construire(data: dict[str, Any]) -> Matrice:
    """Type une matrice déjà conforme au contrat (aucune vérification métier)."""
    familles = {
        code: Famille(code, f["libelle"], f["habilitation"], frozenset(f["finalites"]))
        for code, f in data["familles"].items()
    }
    postes = {p["code"]: Poste(p["code"], p["libelle"], p["famille"], p.get("produit"))
              for p in data["postes"]}  # fmt: skip
    acces = {f: {g: _regle(r) for g, r in ligne.items()} for f, ligne in data["acces"].items()}
    return Matrice(
        data["version"], data["k_anonymat"], data.get("plafond_export", PLAFOND_EXPORT_DEFAUT),
        familles, postes, acces,
    )  # fmt: skip


def _problemes_postes(matrice: Matrice) -> list[str]:
    p: list[str] = []
    for poste in matrice.postes.values():
        if (poste.famille == "PRD") != (poste.produit is not None):
            p.append(f"poste {poste.code} : un produit est exigé pour PRD et interdit ailleurs")
        if poste.produit is not None and poste.produit not in PRODUIT_CODES:
            p.append(f"poste {poste.code} : produit inconnu ({poste.produit})")
    for code in matrice.familles:
        if not any(poste.famille == code for poste in matrice.postes.values()):
            p.append(f"famille {code} : aucun poste")
    return p


def _problemes_familles(matrice: Matrice) -> list[str]:
    p: list[str] = []
    for code, famille in matrice.familles.items():
        if (famille.habilitation == 0) != (not famille.finalites):
            p.append(f"famille {code} : sans finalité si et seulement si l'habilitation est 0")
        refus = all(r.mode is Mode.REFUSE for r in matrice.acces[code].values())
        if famille.habilitation == 0 and not refus:
            p.append(f"famille {code} : habilitation 0, donc aucune donnée client")
    if matrice.familles["AUD"].habilitation != 0:
        p.append("famille AUD : habilitation 0 exigée (le contrôle ne voit aucune donnée client)")
    return p


def _problemes_regle(
    code: str, famille: Famille, groupe: str, regle: Regle, catalogue: Catalogue
) -> list[str]:
    p: list[str] = []
    ou = f"{code}/{groupe}"
    infos = catalogue.groupes[groupe]
    if regle.mode.value not in infos.modes_applicables:
        p.append(f"{ou} : mode {regle.mode.value} non applicable à ce groupe")
    if regle.mode is Mode.REFUSE and (regle.export or regle.portee != PORTEE_TOUTES):
        p.append(f"{ou} : export ou portée sans objet pour un groupe refusé")
    if regle.portee == PORTEE_PRODUIT:
        par_produit = any(c.produit for c in catalogue.du_groupe(groupe))
        if code != "PRD" or not par_produit:
            p.append(f"{ou} : portée par produit réservée à PRD et aux colonnes par produit")
    if regle.exportable:
        if FINALITE_EXPORT not in famille.finalites:
            p.append(f"{ou} : export sans la finalité {FINALITE_EXPORT} pour la famille")
        if famille.habilitation >= HABILITATION_MAX:
            p.append(f"{ou} : pas d'export à l'habilitation {HABILITATION_MAX} (MLS, écriture)")
    if regle.mode is Mode.CLAIR and groupe == "IDENTIFIANT":
        p.append(f"{ou} : l'identifiant n'est jamais en clair")
    exige = rang_effectif(infos.rang, regle.mode)
    if regle.mode is not Mode.REFUSE and famille.habilitation < exige:
        p.append(f"{ou} : rang {exige} au-dessus de l'habilitation {famille.habilitation} (MLS)")
    return p


def verifier_matrice(matrice: Matrice, catalogue: Catalogue) -> list[str]:
    """Invariants durs de la matrice. Liste vide = matrice valide."""
    p = _problemes_postes(matrice) + _problemes_familles(matrice)
    for code, ligne in matrice.acces.items():
        for groupe, regle in ligne.items():
            p += _problemes_regle(code, matrice.familles[code], groupe, regle, catalogue)
    for (code, groupe), impose in CONTRAINTES_METIER.items():
        if matrice.acces[code][groupe].mode is not impose:
            p.append(f"{code}/{groupe} : doit rester {impose.value} (« sans montants »)")
    for (code, groupe), portee in CONTRAINTES_PORTEE.items():
        if matrice.acces[code][groupe].portee != portee:
            p.append(f"{code}/{groupe} : portée par produit exigée (ABAC du poste)")
    return p


def charger_matrice(
    chemin: Path = MATRICE_PATH, catalogue: Catalogue | None = None, schema: Path = SCHEMA_PATH
) -> Matrice:
    """Lit, valide (contrat puis invariants durs) et type la matrice ; lève `MatriceError`."""
    try:
        data = yaml.safe_load(Path(chemin).read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise MatriceError([f"YAML illisible : {exc}"]) from exc
    problemes = _problemes_contrat(data, schema)
    if problemes:
        raise MatriceError(problemes)
    codes = [poste["code"] for poste in data["postes"]]
    doublons = sorted({c for c in codes if codes.count(c) > 1})
    if doublons:  # le dictionnaire des postes les écraserait en silence
        raise MatriceError([f"poste en double : {c}" for c in doublons])
    matrice = construire(data)
    problemes = verifier_matrice(matrice, catalogue or charger_catalogue())
    if problemes:
        raise MatriceError(problemes)
    return matrice

