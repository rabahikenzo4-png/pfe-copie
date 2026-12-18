"""Contexte sémantique visible d'un utilisateur (refonte v2, P6.3 ; rapport v2, partie 6.3).

Un indicateur, une dimension ou un filtre est **visible** quand le PDP accorderait, dans une requête
agrégée, toutes les colonnes du catalogue qu'il révèle, et qu'aucune n'est en mode `GENERALISE` sous
sa forme exacte. Le LLM ne reçoit que ce contexte : il ignore jusqu'à l'existence du reste.

Le calcul passe par le PDP lui-même (`Moteur.decider`, sonde agrégée, groupe supposé de taille k) :
habilitation MLS, portée produit (ABAC), fin de contrat (UCON) sont donc les mêmes qu'à la décision.
En production, les candidats viennent d'abord de Neo4j (`PEUT_VOIR`) ; ce calcul pur sert d'oracle
et de seconde barrière.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime

from sga.pdp.acces import Demande, Mode, Moteur, Principal
from sga.semantique.modele import Equivalence, ModeleSemantique


@dataclass(frozen=True)
class Contexte:
    famille: str
    poste: str
    produit_poste: str | None
    indicateurs: Mapping[str, tuple[str, ...]]  # nom -> produits visibles (() : non paramétré)
    dimensions: frozenset[str]
    filtres: frozenset[str]
    equivalences: Mapping[str, Equivalence] = field(default_factory=dict)  # dimension -> substitut
    synonymes: tuple[tuple[str, str, str], ...] = ()

    @property
    def vide(self) -> bool:
        return not self.indicateurs


class Sonde:
    """Interroge le PDP sur un ensemble de colonnes, avec mémoïsation (une demande par ensemble)."""

    def __init__(self, moteur: Moteur, principal: Principal, maintenant: datetime) -> None:
        self.moteur, self.principal, self.maintenant = moteur, principal, maintenant
        self._cache: dict[tuple[str, ...], dict[str, Mode] | None] = {}

    def modes(self, colonnes: Iterable[str]) -> dict[str, Mode] | None:
        """Modes accordés, ou None si le PDP refuse (ou si aucune colonne n'est demandée)."""
        cle = tuple(sorted(set(colonnes)))
        if cle not in self._cache:
            self._cache[cle] = self._decider(cle)
        return self._cache[cle]

    def _decider(self, colonnes: tuple[str, ...]) -> dict[str, Mode] | None:
        decision = self.moteur.decider(
            Demande(
                self.principal, colonnes, agrege=True, maintenant=self.maintenant,
                inference_ok=True, taille_groupe=self.moteur.matrice.k,
            )
        )  # fmt: skip
        if not decision.accordee:
            return None
        return {c.colonne: c.mode for c in decision.colonnes}


def _champ_visible(modele: ModeleSemantique, sonde: Sonde, champ: str, produit: str | None) -> bool:
    colonnes = modele.colonnes_catalogue(champ, produit)
    modes = sonde.modes(colonnes)
    if modes is None:
        return False
    exacte = modele.champs[champ].forme == "exacte"
    return not (exacte and any(m is Mode.GENERALISE for m in modes.values()))


def calculer_contexte(
    modele: ModeleSemantique,
    moteur: Moteur,
    principal: Principal,
    maintenant: datetime,
    candidats: Mapping[str, set[str]] | None = None,
    synonymes: Iterable[tuple[str, str, str]] | None = None,
) -> Contexte:
    """`candidats` : sortie de Neo4j (`GrapheSemantique.candidats`) ; None = tout le modèle."""
    sonde = Sonde(moteur, principal, maintenant)

    def candidat(type_: str, nom: str) -> bool:
        return candidats is None or nom in candidats.get(type_, set())

    dimensions = frozenset(
        d.nom
        for d in modele.dimensions.values()
        if candidat("Dimension", d.nom) and _champ_visible(modele, sonde, d.champ, None)
    )
    equivalences = {
        e.de: e for e in modele.equivalences if e.de not in dimensions and e.vers in dimensions
    }
    filtres = frozenset(
        f.nom
        for f in modele.filtres.values()
        if candidat("Filtre", f.nom) and _champ_visible(modele, sonde, f.champ, f.produit)
    )
    indicateurs: dict[str, tuple[str, ...]] = {}
    for ind in modele.indicateurs.values():
        if not candidat("Indicateur", ind.nom):
            continue
        if not ind.champs:  # nb_clients : aucune colonne, il lui faut au moins un axe visible
            if dimensions:
                indicateurs[ind.nom] = ()
            continue
        if ind.par is None:
            if all(_champ_visible(modele, sonde, c, None) for c in ind.champs):
                indicateurs[ind.nom] = ()
            continue
        produits = tuple(
            p
            for p in modele.produits_indicateur(ind.nom)
            if all(_champ_visible(modele, sonde, c, p) for c in ind.champs)
        )
        if produits:
            indicateurs[ind.nom] = produits
    cibles = {"indicateur": set(indicateurs), "dimension": set(dimensions),
              "produit": {p for ps in indicateurs.values() for p in ps}}  # fmt: skip
    vocabulaire = (
        synonymes
        if synonymes is not None
        else ((s.texte, s.cible, s.valeur) for s in modele.synonymes)
    )
    return Contexte(
        famille=principal.famille,
        poste=principal.poste,
        produit_poste=principal.produit,
        indicateurs=indicateurs,
        dimensions=dimensions,
        filtres=filtres,
        equivalences=equivalences,
        synonymes=tuple(sorted(s for s in vocabulaire if s[2] in cibles.get(s[1], set()))),
    )
