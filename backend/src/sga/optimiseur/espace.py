"""Espace de recherche : une matrice d'accès codée en gènes entiers (ADR 0017).

Un gène = le mode d'un couple (famille, groupe) parmi ceux que `verifier_matrice` accepte. Comme
les invariants durs de la matrice portent sur chaque cellule séparément (MLS, export, portée,
identifiant), le domaine d'un gène est exactement l'ensemble de ses modes valides : tout individu
dont les indices sont dans les bornes est une matrice valide, et la **réparation** se réduit à
ramener un indice dans ses bornes. Restent fixes (exigences métier, non récompensées par le
corpus) : AUD, le groupe IDENTIFIANT, les flux de MKT et PRD, les indicateurs d'export et la
portée par produit de PRD.
Les modes d'un gène sont rangés par exposition croissante : l'indice 0 est le plus protecteur.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from math import prod

import numpy as np

from sga.pdp.acces.matrice import CONTRAINTES_METIER, Matrice, Regle, verifier_matrice
from sga.pdp.acces.modele import Mode
from sga.policy.catalogue import Catalogue

FAMILLES = ("DIR", "MKT", "PRD", "DAT")
GROUPE_FIXE = "IDENTIFIANT"


@dataclass(frozen=True)
class Gene:
    famille: str
    groupe: str
    modes: tuple[Mode, ...]  # modes valides, du plus protecteur au plus exposé


def _avec(matrice: Matrice, famille: str, groupe: str, mode: Mode) -> Matrice:
    regle = matrice.acces[famille][groupe]
    acces = {f: dict(ligne) for f, ligne in matrice.acces.items()}
    acces[famille][groupe] = replace(regle, mode=mode)
    return replace(matrice, acces=acces)


class Espace:
    def __init__(self, catalogue: Catalogue, gabarit: Matrice) -> None:
        """`gabarit` : matrice valide qui fournit tout ce qui n'est pas optimisé."""
        self.catalogue, self.gabarit = catalogue, gabarit
        self.groupes = tuple(catalogue.groupes)
        genes = []
        for famille in FAMILLES:
            for groupe in self.groupes:
                if groupe == GROUPE_FIXE or (famille, groupe) in CONTRAINTES_METIER:
                    continue
                valides = tuple(
                    m for m in (Mode(v) for v in catalogue.groupes[groupe].modes_applicables)
                    if not verifier_matrice(_avec(gabarit, famille, groupe, m), catalogue)
                )  # fmt: skip
                genes.append(Gene(famille, groupe, valides))
        self.genes = tuple(genes)
        self._position = {(g.famille, g.groupe): i for i, g in enumerate(self.genes)}

    # --- taille et tirage ---------------------------------------------------------------------
    @property
    def taille(self) -> int:
        """Nombre exact de matrices valides (les contraintes sont séparables par cellule)."""
        return prod(len(g.modes) for g in self.genes)

    @property
    def bornes(self) -> tuple[int, ...]:
        """Indice maximal de chaque gène (borne basse : 0)."""
        return tuple(len(g.modes) - 1 for g in self.genes)

    def aleatoire(self, rng: np.random.Generator) -> tuple[int, ...]:
        return tuple(int(rng.integers(len(g.modes))) for g in self.genes)

    # --- réparation et codage -----------------------------------------------------------------
    def reparer(self, x: Sequence[int]) -> tuple[int, ...]:
        """Ramène chaque indice dans ses bornes : le résultat est toujours une matrice valide."""
        if len(x) != len(self.genes):
            raise ValueError(f"{len(self.genes)} gènes attendus, {len(x)} reçus")
        return tuple(
            min(max(int(v), 0), len(g.modes) - 1) for v, g in zip(x, self.genes, strict=True)
        )

    def depuis_matrice(self, matrice: Matrice) -> tuple[int, ...]:
        """Codage d'une matrice existante ; `ValueError` si un mode sort du domaine d'un gène."""
        x = []
        for g in self.genes:
            mode = matrice.acces[g.famille][g.groupe].mode
            if mode not in g.modes:
                raise ValueError(f"{g.famille}/{g.groupe} : mode {mode.value} hors du domaine")
            x.append(g.modes.index(mode))
        return tuple(x)

    def modes(self, x: Sequence[int]) -> dict[str, dict[str, Mode]]:
        """Mode de chaque cellule des quatre familles optimisées (gènes sur le gabarit)."""
        modes = {f: {g: r.mode for g, r in self.gabarit.acces[f].items()} for f in FAMILLES}
        for gene, i in zip(self.genes, self.reparer(x), strict=True):
            modes[gene.famille][gene.groupe] = gene.modes[i]
        return modes

    def vers_matrice(self, x: Sequence[int]) -> Matrice:
        """Matrice complète : le gabarit dont les modes des gènes sont remplacés (export et portée
        conservés)."""
        acces = {f: dict(ligne) for f, ligne in self.gabarit.acces.items()}
        for famille, ligne in self.modes(x).items():
            for groupe, mode in ligne.items():
                acces[famille][groupe] = Regle(
                    mode, acces[famille][groupe].export, acces[famille][groupe].portee
                )
        return replace(self.gabarit, acces=acces)
