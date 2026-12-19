"""Couverture du corpus par une matrice : version rapide, sans PDP ni Neo4j (P7.2).

Une question est couverte si le Copilot l'accepterait pour sa famille. Le Copilot décide en deux
temps (`sga.semantique.contexte`, `validation`) ; on en garde l'essentiel, précalculé une fois :

* une colonne est accordée en requête agrégée si son mode n'est ni REFUSE ni EXPORT_FINALISE, si la
  portée par produit de la règle la laisse passer et si l'habilitation atteint le rang effectif ;
* un champ est visible si toutes ses colonnes sont accordées et si, quand sa forme est exacte,
  aucune n'est en GENERALISE ;
* un axe peut être remplacé par son équivalent généralisé (`age` -> `tranche_age`) ;
* un indicateur sans colonne (`nb_clients`) n'est visible que si au moins un axe l'est.

`sga.optimiseur.reference` rejoue le vrai chemin du Copilot : un test compare les deux.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from sga.optimiseur.corpus import Question
from sga.pdp.acces.matrice import PORTEE_TOUTES, Matrice
from sga.pdp.acces.modele import Mode, rang_effectif
from sga.policy.catalogue import Catalogue
from sga.semantique.contexte import Contexte
from sga.semantique.modele import ModeleSemantique
from sga.semantique.validation import valider

NON_ACCORDES = frozenset({Mode.REFUSE, Mode.EXPORT_FINALISE})


@dataclass(frozen=True)
class Exigence:
    """Un champ du modèle : ses colonnes, vues par groupe."""

    cellules: tuple[tuple[str, bool, bool], ...]  # (groupe, forme exacte, produit dans la portée)


@dataclass(frozen=True)
class Besoin:
    """Ce qu'une question exige : chaque élément est satisfait par l'une de ses alternatives."""

    question: str
    famille: str
    elements: tuple[tuple[Exigence, ...], ...]
    sans_colonne: bool  # un indicateur sans colonne : il lui faut au moins un axe visible


def _exigence(
    modele: ModeleSemantique, champ: str, produit: str | None, poste: str | None
) -> Exigence:
    forme = modele.champs[champ].forme == "exacte"
    cellules = {
        (c.groupe, forme, c.produit is not None and c.produit == poste)
        for c in modele.catalogue.colonnes
        if c.nom in modele.colonnes_catalogue(champ, produit)
    }
    return Exigence(tuple(sorted(cellules)))


def tout_visible(modele: ModeleSemantique, famille: str, poste: str) -> Contexte:
    """Contexte où le PDP ne refuse rien : sert à analyser la forme d'une question."""
    return Contexte(
        famille=famille, poste=poste, produit_poste=None,
        indicateurs={n: modele.produits_indicateur(n) for n in modele.indicateurs},
        dimensions=frozenset(modele.dimensions), filtres=frozenset(modele.filtres),
    )  # fmt: skip


def analyser(question: Question, modele: ModeleSemantique, matrice: Matrice) -> Besoin:
    """Décompose une question en exigences (indépendantes de la matrice optimisée)."""
    poste = (
        matrice.postes[question.poste]
        if question.poste
        else next(p for p in matrice.postes.values() if p.famille == question.famille)
    )
    requete = valider(question.requete, tout_visible(modele, question.famille, poste.code), modele)
    elements: list[tuple[Exigence, ...]] = []
    sans_colonne = False
    for i in requete.indicateurs:
        champs = modele.indicateurs[i.nom].champs
        sans_colonne = sans_colonne or not champs
        if champs:
            cellules = {
                c for ch in champs for c in _exigence(modele, ch, i.produit, poste.produit).cellules
            }
            elements.append((Exigence(tuple(sorted(cellules))),))
    equivalences = {e.de: e.vers for e in modele.equivalences}
    for d in requete.dimensions:
        alternatives = [d] + ([equivalences[d]] if d in equivalences else [])
        elements.append(
            tuple(
                _exigence(modele, modele.dimensions[a].champ, None, poste.produit)
                for a in alternatives
            )
        )
    for f in requete.filtres:
        filtre = modele.filtres[f.nom]
        elements.append((_exigence(modele, filtre.champ, filtre.produit, poste.produit),))
    return Besoin(question.id, question.famille, tuple(elements), sans_colonne)


class Couverture:
    """Évalue la couverture de chaque famille pour une matrice (modes par famille et groupe)."""

    def __init__(self, besoins: list[Besoin], modele: ModeleSemantique, matrice: Matrice) -> None:
        self.besoins = besoins
        catalogue: Catalogue = modele.catalogue
        self.familles = tuple(dict.fromkeys(b.famille for b in besoins))
        self.nb = {f: sum(b.famille == f for b in besoins) for f in self.familles}
        self._ok: dict[tuple[str, str], dict[Mode, bool]] = {
            (f, g): {
                m: m not in NON_ACCORDES
                and matrice.familles[f].habilitation >= rang_effectif(info.rang, m)
                for m in Mode
            }
            for f in self.familles
            for g, info in catalogue.groupes.items()
        }
        self._borne = {
            (f, g): matrice.acces[f][g].portee != PORTEE_TOUTES
            for f in self.familles
            for g in catalogue.groupes
        }
        self._axes = tuple(
            tuple(
                _exigence(modele, d.champ, None, None)
                for d in (modele.dimensions[n] for n in (a, *eq))
            )
            for a, eq in (
                (n, [e.vers for e in modele.equivalences if e.de == n]) for n in modele.dimensions
            )
        )

    def _visible(self, e: Exigence, famille: str, modes: Mapping[str, Mode]) -> bool:
        return bool(e.cellules) and all(
            self._ok[famille, g][modes[g]]
            and (not self._borne[famille, g] or dans)
            and not (exacte and modes[g] is Mode.GENERALISE)
            for g, exacte, dans in e.cellules
        )

    def _couverte(self, b: Besoin, modes: Mapping[str, Mode], un_axe: bool) -> bool:
        return (un_axe or not b.sans_colonne) and all(
            any(self._visible(a, b.famille, modes) for a in alternatives)
            for alternatives in b.elements
        )

    def par_famille(self, modes: Mapping[str, Mapping[str, Mode]]) -> dict[str, float]:
        """Part des questions couvertes, par famille ; `modes[famille][groupe]` -> Mode."""
        axes = {
            f: any(any(self._visible(a, f, modes[f]) for a in alts) for alts in self._axes)
            for f in self.familles
        }
        couvertes = dict.fromkeys(self.familles, 0)
        for b in self.besoins:
            couvertes[b.famille] += self._couverte(b, modes[b.famille], axes[b.famille])
        return {f: couvertes[f] / self.nb[f] for f in self.familles}
