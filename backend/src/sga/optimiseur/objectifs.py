"""Les trois objectifs de l'optimiseur (ADR 0017) : couverture, exposition, complexité.

* **Couverture** (à maximiser) : moyenne, sur les familles, de la part des questions de référence
  que le Copilot accepterait.
* **Exposition** (à minimiser) : somme, sur les cellules (famille, groupe), de
  colonnes x rang MLS du groupe x (poids du mode + 2 si la colonne est exportable). Le poids du mode
  croît avec ce que le mode laisse voir : REFUSE 0, AGREGE 1, GENERALISE 2, PSEUDONYMISE 3, CLAIR 4,
  EXPORT_FINALISE 5. Le groupe IDENTIFIANT (hors rang) compte pour 5.
* **Complexité** (à minimiser) : nombre d'exceptions, soit les familles qui s'écartent du mode
  majoritaire de leur groupe (à égalité, le moins exposé), plus les colonnes exportables et les
  portées par produit.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sga.optimiseur.couverture import Couverture
from sga.optimiseur.espace import FAMILLES, Espace
from sga.pdp.acces.matrice import PORTEE_TOUTES
from sga.pdp.acces.modele import Mode

POIDS_MODE = {
    Mode.REFUSE: 0, Mode.AGREGE: 1, Mode.GENERALISE: 2, Mode.PSEUDONYMISE: 3,
    Mode.CLAIR: 4, Mode.EXPORT_FINALISE: 5,
}  # fmt: skip
SURPOIDS_EXPORT = 2
RANG_IDENTIFIANT = 5


@dataclass(frozen=True)
class Objectifs:
    couverture: float  # 0 à 1, à maximiser
    exposition: float  # >= 0, à minimiser
    complexite: int  # >= 0, à minimiser
    par_famille: Mapping[str, float]  # couverture de chaque famille

    def minimiser(self) -> tuple[float, float, float]:
        """Vecteur à minimiser (pymoo) : (1 - couverture, exposition, complexité)."""
        return (1.0 - self.couverture, self.exposition, float(self.complexite))


class Evaluateur:
    def __init__(self, espace: Espace, couverture: Couverture) -> None:
        self.espace, self.couv = espace, couverture
        catalogue = espace.catalogue
        nb_colonnes = Counter(c.groupe for c in catalogue.colonnes)
        self._poids_cellule = {
            g: nb_colonnes[g] * (info.rang if info.rang is not None else RANG_IDENTIFIANT)
            for g, info in catalogue.groupes.items()
        }
        regles = espace.gabarit.acces
        self._surpoids = {
            (f, g): SURPOIDS_EXPORT * self._poids_cellule[g] * regles[f][g].exportable
            for f in FAMILLES for g in regles[f]
        }  # fmt: skip
        self._complexite_fixe = sum(
            regles[f][g].exportable + (regles[f][g].portee != PORTEE_TOUTES)
            for f in FAMILLES for g in regles[f]
        )  # fmt: skip

    @property
    def exposition_max(self) -> float:
        """Exposition de la matrice la plus ouverte (chaque gène à son mode le plus exposé)."""
        return self.exposition(self.espace.modes(self.espace.bornes))

    @property
    def complexite_max(self) -> int:
        """Majorant de la complexité : au plus 3 exceptions par groupe (un mode majoritaire)."""
        return (len(FAMILLES) - 1) * len(self.espace.groupes) + self._complexite_fixe

    def exposition(self, modes: Mapping[str, Mapping[str, Mode]]) -> float:
        return float(sum(
            self._poids_cellule[g] * POIDS_MODE[m] + self._surpoids[f, g]
            for f in FAMILLES for g, m in modes[f].items()
        ))  # fmt: skip

    def complexite(self, modes: Mapping[str, Mapping[str, Mode]]) -> int:
        exceptions = 0
        for g in self.espace.groupes:
            comptes = Counter(modes[f][g] for f in FAMILLES)
            majoritaire = min(comptes, key=lambda m: (-comptes[m], POIDS_MODE[m]))
            exceptions += len(FAMILLES) - comptes[majoritaire]
        return exceptions + self._complexite_fixe

    def evaluer(self, x: Sequence[int]) -> Objectifs:
        modes = self.espace.modes(x)
        par_famille = self.couv.par_famille(modes)
        return Objectifs(
            sum(par_famille.values()) / len(par_famille),
            self.exposition(modes), self.complexite(modes), par_famille,
        )  # fmt: skip
