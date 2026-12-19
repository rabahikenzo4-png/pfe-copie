"""Front de Pareto publié (`reports/phase7_front.json`) et propositions de matrice (P7.5).

Contrat : `docs/contrats/front.schema.json`. Chaque solution est une matrice COMPLÈTE dont les
invariants sont prouvés par Z3 ; **une matrice qui échoue à une preuve n'est jamais proposée**.
Rien n'est appliqué automatiquement : `proposer` écrit un fichier à côté, jamais la matrice
en vigueur (`policy/matrice.yaml`).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from sga.optimiseur.comparaison import hypervolume, recherche_aleatoire, recherche_gloutonne
from sga.optimiseur.corpus import statut_corpus
from sga.optimiseur.espace import FAMILLES
from sga.optimiseur.nsga import GENERATIONS, SEED, TAILLE_POPULATION, Solution, executer
from sga.optimiseur.objectifs import Evaluateur, Objectifs
from sga.pdp.acces.matrice import (
    MATRICE_PATH,
    PORTEE_TOUTES,
    Matrice,
    charger_matrice,
)
from sga.pdp.acces.z3_preuves import prouver_invariants
from sga.policy.catalogue import RACINE, Catalogue

FRONT_SCHEMA = RACINE / "docs" / "contrats" / "front.schema.json"
FRONT_PATH = RACINE / "reports" / "phase7_front.json"


class FrontError(ValueError):
    """Front ou proposition impossible (aucune solution prouvée, identifiant inconnu...)."""


def acces_json(matrice: Matrice) -> dict[str, dict[str, Any]]:
    """Forme de `acces` dans `matrice.yaml` : une chaîne, ou un objet si export ou portée."""
    sortie: dict[str, dict[str, Any]] = {}
    for famille, ligne in matrice.acces.items():
        sortie[famille] = {}
        for groupe, regle in ligne.items():
            if not regle.export and regle.portee == PORTEE_TOUTES:
                sortie[famille][groupe] = regle.mode.value
                continue
            brut: dict[str, Any] = {"mode": regle.mode.value}
            if regle.export:
                brut["export"] = True
            if regle.portee != PORTEE_TOUTES:
                brut["portee"] = regle.portee
            sortie[famille][groupe] = brut
    return sortie


def _objectifs_json(o: Objectifs) -> dict[str, float | int]:
    return {"couverture": o.couverture, "exposition": o.exposition, "complexite": o.complexite}


def domine(a: Objectifs, b: Objectifs) -> bool:
    """`a` domine `b` : au moins aussi bon partout, différent."""
    va, vb = a.minimiser(), b.minimiser()
    return all(u <= v for u, v in zip(va, vb, strict=True)) and va != vb


def construire_front(
    evaluateur: Evaluateur,
    catalogue: Catalogue,
    base: Sequence[int],
    *,
    population: int = TAILLE_POPULATION,
    generations: int = GENERATIONS,
    seed: int = SEED,
) -> tuple[dict[str, Any], int]:
    """(document conforme au contrat, nombre de solutions écartées faute de preuve Z3)."""
    budget = population * generations
    nsga = executer(evaluateur, base, population=population, generations=generations, seed=seed)
    reference = evaluateur.evaluer(base)
    solutions, ecartees = [], 0
    for s in nsga:
        invariants = prouver_invariants(evaluateur.espace.vers_matrice(s.x), catalogue)
        if not all(invariants.values()):
            ecartees += 1
            continue
        solutions.append(_solution_json(len(solutions) + 1, s, evaluateur, invariants))
    if not solutions:
        raise FrontError("aucune solution du front ne passe les preuves Z3")
    nb_questions = len(evaluateur.couv.besoins)
    document = {
        "version": 1,
        "graine": seed,
        "budget": {"population": population, "generations": generations, "evaluations": budget},
        "corpus": {"statut": statut_corpus(), "questions": nb_questions},
        "reference": {
            "objectifs": _objectifs_json(reference),
            "domine": any(domine(s.objectifs, reference) for s in nsga),
        },
        "hypervolume": {
            "nsga2": hypervolume(evaluateur, nsga),
            "aleatoire": hypervolume(evaluateur, recherche_aleatoire(evaluateur, budget, seed)),
            "glouton": hypervolume(evaluateur, recherche_gloutonne(evaluateur, base, budget)),
        },
        "solutions": solutions,
    }
    verifier_document(document)
    return document, ecartees


def _solution_json(
    identifiant: int, s: Solution, evaluateur: Evaluateur, invariants: dict[str, bool]
) -> dict[str, Any]:
    matrice = evaluateur.espace.vers_matrice(s.x)
    return {
        "id": identifiant,
        "objectifs": _objectifs_json(s.objectifs),
        "couverture_par_famille": {f: s.objectifs.par_famille[f] for f in FAMILLES},
        "acces": acces_json(matrice),
        "preuves_z3": {"ok": True, "invariants": dict(invariants)},
    }


def verifier_document(document: dict[str, Any], schema: Path = FRONT_SCHEMA) -> None:
    validateur = Draft202012Validator(json.loads(schema.read_text(encoding="utf-8")))
    erreurs = sorted(validateur.iter_errors(document), key=lambda e: list(map(str, e.path)))
    if erreurs:
        raise FrontError(
            "front non conforme au contrat :\n  - "
            + "\n  - ".join(f"{'.'.join(map(str, e.path))} : {e.message}" for e in erreurs)
        )


def ecrire_front(document: dict[str, Any], chemin: Path = FRONT_PATH) -> Path:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return chemin


def lire_front(chemin: Path = FRONT_PATH) -> dict[str, Any]:
    if not chemin.exists():
        raise FrontError(f"{chemin} n'existe pas : lancer d'abord `python -m sga.optimiseur front`")
    document = json.loads(chemin.read_text(encoding="utf-8"))
    verifier_document(document)
    return document


def proposer(
    document: dict[str, Any],
    identifiant: int,
    catalogue: Catalogue,
    sortie: Path,
    courante: Path = MATRICE_PATH,
) -> Matrice:
    """Écrit `sortie` : la matrice actuelle dont seul `acces` est remplacé par la solution choisie,
    version + 1. Le fichier est relu par `charger_matrice` (contrat et invariants durs) et
    prouvé par Z3 : sinon il est supprimé et `FrontError` est levée. Refuse d'écraser la matrice
    en vigueur."""
    if sortie.resolve() == courante.resolve():
        raise FrontError("la proposition ne remplace jamais policy/matrice.yaml : autre fichier")
    choisies = [s for s in document["solutions"] if s["id"] == identifiant]
    if not choisies:
        ids = ", ".join(str(s["id"]) for s in document["solutions"])
        raise FrontError(f"solution {identifiant} inconnue (disponibles : {ids})")
    data = yaml.safe_load(courante.read_text(encoding="utf-8"))
    data["version"] += 1
    data["acces"] = choisies[0]["acces"]
    entete = (
        f"# PROPOSITION de l'optimiseur (solution {identifiant} du front, graine "
        f"{document['graine']}, corpus {document['corpus']['statut']}).\n"
        "# À relire et à valider par le DPO avant de remplacer policy/matrice.yaml (SoD S3).\n"
    )
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(
        entete + yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100),
        encoding="utf-8",
    )
    try:
        matrice = charger_matrice(sortie, catalogue)
        invariants = prouver_invariants(matrice, catalogue)
        if not all(invariants.values()):
            echecs = ", ".join(k for k, v in invariants.items() if not v)
            raise FrontError(f"preuves Z3 échouées : {echecs}")
    except Exception:
        sortie.unlink(missing_ok=True)
        raise
    return matrice
