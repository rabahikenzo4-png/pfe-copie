"""Commandes de l'optimiseur (`python -m sga.optimiseur ...`), hors ligne, sans base de données.

front [--sortie F] [--population N] [--generations N]   calcule le front, le prouve (Z3) et
                                                        l'écrit (reports/phase7_front.json)
proposer ID [--front F] [--sortie F]                    écrit la matrice de la solution ID en
                                                        proposition (jamais policy/matrice.yaml)
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from sga.optimiseur.corpus import charger_corpus
from sga.optimiseur.couverture import Couverture, analyser
from sga.optimiseur.espace import Espace
from sga.optimiseur.front import (
    FRONT_PATH,
    FrontError,
    construire_front,
    ecrire_front,
    lire_front,
    proposer,
)
from sga.optimiseur.nsga import GENERATIONS, SEED, TAILLE_POPULATION
from sga.optimiseur.objectifs import Evaluateur
from sga.pdp.acces.matrice import MatriceError, charger_matrice
from sga.policy.catalogue import RACINE, charger_catalogue
from sga.semantique.modele import charger_modele

PROPOSITION_PAR_DEFAUT = RACINE / "reports" / "matrice_proposee_{id}.yaml"


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m sga.optimiseur", description=__doc__.split("\n")[0])
    sous = p.add_subparsers(dest="commande", required=True)
    f = sous.add_parser("front", help="calcule et prouve le front de Pareto")
    f.add_argument("--sortie", type=Path, default=FRONT_PATH)
    f.add_argument("--population", type=int, default=TAILLE_POPULATION)
    f.add_argument("--generations", type=int, default=GENERATIONS)
    f.add_argument("--graine", type=int, default=SEED)
    r = sous.add_parser("proposer", help="écrit la matrice d'une solution du front")
    r.add_argument("id", type=int)
    r.add_argument("--front", type=Path, default=FRONT_PATH)
    r.add_argument("--sortie", type=Path, default=None)
    return p


def _front(args: argparse.Namespace) -> int:
    modele, matrice, catalogue = charger_modele(), charger_matrice(), charger_catalogue()
    espace = Espace(modele.catalogue, matrice)
    besoins = [analyser(q, modele, matrice) for q in charger_corpus()]
    evaluateur = Evaluateur(espace, Couverture(besoins, modele, matrice))
    t0 = time.monotonic()
    document, ecartees = construire_front(
        evaluateur, catalogue, espace.depuis_matrice(matrice),
        population=args.population, generations=args.generations, seed=args.graine,
    )  # fmt: skip
    chemin = ecrire_front(document, args.sortie)
    ref = document["reference"]
    hv = document["hypervolume"]
    print(f"{len(document['solutions'])} solutions prouvées par Z3 ({ecartees} écartées), "
          f"{time.monotonic() - t0:.0f} s -> {chemin}")  # fmt: skip
    print(f"matrice actuelle : {ref['objectifs']} (dominée : {ref['domine']})")
    print(f"hypervolume : NSGA-II {hv['nsga2']:.4f}, glouton {hv['glouton']:.4f}, "
          f"aléatoire {hv['aleatoire']:.4f}")  # fmt: skip
    print(f"corpus : {document['corpus']['statut']} ({document['corpus']['questions']} questions)")
    return 0


def _proposer(args: argparse.Namespace) -> int:
    document = lire_front(args.front)
    sortie = args.sortie or Path(str(PROPOSITION_PAR_DEFAUT).format(id=args.id))
    matrice = proposer(document, args.id, charger_catalogue(), sortie)
    print(f"proposition écrite : {sortie} (version {matrice.version}, preuves Z3 passées)")
    print("À relire et à faire valider par le DPO ; rien n'a été appliqué à policy/matrice.yaml.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return {"front": _front, "proposer": _proposer}[args.commande](args)
    except (FrontError, MatriceError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
