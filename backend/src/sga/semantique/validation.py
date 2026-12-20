"""Validation déterministe de la requête sémantique produite par le LLM (refonte v2, P6.3).

Le JSON du LLM n'est jamais cru : il est validé contre le contrat (`semantic/requete.schema.json`),
puis chaque indicateur, produit, dimension et filtre doit être **connu et visible** pour
l'utilisateur (`Contexte`). La seule substitution permise est une équivalence déclarée dans le
modèle (forme exacte refusée -> forme généralisée accordée) ; elle est signalée dans la réponse.

Règle de grain : une table non restreinte en 1-N (les 12 mois de mouvements) multiplie les lignes
par client. Dans ce cas, les indicateurs « par client » (moyennes de champs du client) seraient
faussés : ils sont refusés. `COUNT(DISTINCT id_client)` reste juste à tout grain.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator

from sga.policy.catalogue import RACINE
from sga.semantique.contexte import Contexte
from sga.semantique.modele import Equivalence, ModeleSemantique

REQUETE_SCHEMA = RACINE / "semantic" / "requete.schema.json"
LIMITE_PAR_DEFAUT = 50

_OPS = {
    "booleen": {"=", "!="},
    "entier": {"=", "!=", ">", ">=", "<", "<=", "dans"},
    "decimal": {"=", "!=", ">", ">=", "<", "<="},
    "texte": {"=", "!=", "dans"},
}


class Rejet(Exception):  # noqa: N818 - nom métier
    """Requête sémantique refusée avant le PDP. `motif` : code stable ; `explication` : phrase."""

    def __init__(self, motif: str, explication: str) -> None:
        super().__init__(f"{motif} : {explication}")
        self.motif, self.explication = motif, explication


@dataclass(frozen=True)
class Indicateur:
    nom: str
    produit: str | None = None

    @property
    def cle(self) -> str:
        """Nom de colonne du résultat (ex. `taux_detention_epargne`)."""
        return f"{self.nom}_{self.produit}" if self.produit else self.nom


@dataclass(frozen=True)
class Filtre:
    nom: str
    op: str
    valeur: Any


@dataclass(frozen=True)
class RequeteValidee:
    indicateurs: tuple[Indicateur, ...]
    dimensions: tuple[str, ...]
    filtres: tuple[Filtre, ...]
    tri: tuple[str, str] | None  # (clé de colonne du résultat, asc|desc)
    limite: int
    graphique: str
    equivalences: tuple[Equivalence, ...] = ()

    def champs(self, modele: ModeleSemantique) -> list[tuple[str, str | None]]:
        """(champ, produit) de toute la requête : indicateurs, dimensions puis filtres."""
        sortie = [
            (c, i.produit) for i in self.indicateurs for c in modele.indicateurs[i.nom].champs
        ]
        sortie += [(modele.dimensions[d].champ, None) for d in self.dimensions]
        sortie += [
            (modele.filtres[f.nom].champ, modele.filtres[f.nom].produit) for f in self.filtres
        ]
        return sortie

    def colonnes_catalogue(self, modele: ModeleSemantique) -> tuple[str, ...]:
        """Toutes les colonnes du catalogue nécessaires : ce que le PDP doit accorder."""
        vues: dict[str, None] = {}
        for champ, produit in self.champs(modele):
            for c in modele.colonnes_catalogue(champ, produit):
                vues.setdefault(c)
        return tuple(vues)


_VALIDATEUR: Draft202012Validator | None = None


def _validateur() -> Draft202012Validator:
    global _VALIDATEUR
    if _VALIDATEUR is None:
        _VALIDATEUR = Draft202012Validator(json.loads(REQUETE_SCHEMA.read_text(encoding="utf-8")))
    return _VALIDATEUR


def _valeur_conforme(type_: str, op: str, valeur: Any) -> bool:
    if op not in _OPS[type_]:
        return False
    if op == "dans":
        attendu = str if type_ == "texte" else int
        return (
            isinstance(valeur, list)
            and bool(valeur)
            and all(isinstance(v, attendu) and not isinstance(v, bool) for v in valeur)
        )
    if type_ == "booleen":
        return isinstance(valeur, bool)
    if type_ == "texte":
        return isinstance(valeur, str)
    if isinstance(valeur, bool) or not isinstance(valeur, int | float):
        return False
    return type_ == "decimal" or isinstance(valeur, int)


def question_documentaire(requete: Any) -> str | None:
    """Question à chercher dans les documents si `requete` est une demande documentaire conforme
    au schéma (outil = document), sinon `None`. La question vient du LLM : elle ne sert qu'à la
    recherche, jamais aux droits (ceux-ci viennent du jeton)."""
    if not isinstance(requete, dict) or not _validateur().is_valid(requete):
        return None
    if requete["outil"] != "document":
        return None
    texte = str(requete.get("question_documentaire", "")).strip()
    return texte or None


def filtres_valides(
    requete: Any, contexte: Contexte, modele: ModeleSemantique
) -> tuple[Filtre, ...]:
    """Critères seuls (export de ciblage) : requête conforme, sans indicateur ni axe."""
    if (
        not isinstance(requete, dict)
        or not _validateur().is_valid(requete)
        or requete["outil"] != "donnees"
        or set(requete) - {"outil", "filtres"}
    ):
        raise Rejet("requete_invalide", "Critères de ciblage mal formés.")
    return _filtres(requete.get("filtres", []), contexte, modele)


def valider(requete: Any, contexte: Contexte, modele: ModeleSemantique) -> RequeteValidee:
    """Lève `Rejet` au premier problème. Ne fait confiance à rien de ce que contient `requete`."""
    if not isinstance(requete, dict) or not _validateur().is_valid(requete):
        raise Rejet("requete_invalide", "La question n'a pas pu être traduite en requête valide.")
    outil = requete["outil"]
    if outil == "hors_perimetre":
        raise Rejet("hors_perimetre", "Cette question ne relève pas du Copilot.")
    if outil == "document":
        raise Rejet(
            "document_indisponible",
            "Une question documentaire ne se traduit pas en requête de données.",
        )
    indicateurs = _indicateurs(requete.get("indicateurs", []), contexte, modele)
    dimensions, equivalences = _dimensions(requete.get("dimensions", []), contexte)
    filtres = _filtres(requete.get("filtres", []), contexte, modele)
    tri = requete.get("tri")
    cles = [i.cle for i in indicateurs] + list(dimensions)
    if tri is not None and tri["champ"] not in cles:
        raise Rejet("tri_invalide", "Le tri doit porter sur un indicateur ou un axe demandé.")
    validee = RequeteValidee(
        indicateurs, dimensions, filtres,
        (tri["champ"], tri["sens"]) if tri else None,
        requete.get("limite", LIMITE_PAR_DEFAUT), requete.get("graphique", "tableau"),
        equivalences,
    )  # fmt: skip
    if not validee.colonnes_catalogue(modele):
        raise Rejet("axe_requis", "Précisez un axe d'analyse (segment, wilaya…) ou un filtre.")
    _verifier_grain(validee, modele)
    return validee


def _indicateurs(
    brut: list, contexte: Contexte, modele: ModeleSemantique
) -> tuple[Indicateur, ...]:
    if not brut:
        raise Rejet("indicateur_requis", "La question ne demande aucun indicateur chiffré.")
    vus: list[Indicateur] = []
    for i in brut:
        nom, produit = i["nom"], i.get("produit")
        if nom not in contexte.indicateurs:
            raise Rejet("indicateur_inconnu", f"Indicateur indisponible pour votre profil : {nom}.")
        parametre = modele.indicateurs[nom].par is not None
        if parametre and produit not in contexte.indicateurs[nom]:
            raise Rejet(
                "produit_invalide", f"Produit absent ou hors de votre périmètre pour {nom}."
            )
        if not parametre and produit is not None:
            raise Rejet("produit_invalide", f"L'indicateur {nom} ne prend pas de produit.")
        indicateur = Indicateur(nom, produit)
        if indicateur in vus:
            raise Rejet("requete_invalide", "Indicateur demandé deux fois.")
        vus.append(indicateur)
    return tuple(vus)


def _dimensions(brut: list, contexte: Contexte) -> tuple[tuple[str, ...], tuple[Equivalence, ...]]:
    dimensions: list[str] = []
    equivalences: list[Equivalence] = []
    for d in brut:
        if d in contexte.equivalences:
            e = contexte.equivalences[d]
            equivalences.append(e)
            d = e.vers
        if d not in contexte.dimensions:
            raise Rejet(
                "dimension_inconnue", f"Axe d'analyse indisponible pour votre profil : {d}."
            )
        if d in dimensions:
            raise Rejet("requete_invalide", "Axe d'analyse demandé deux fois.")
        dimensions.append(d)
    return tuple(dimensions), tuple(equivalences)


def _filtres(brut: list, contexte: Contexte, modele: ModeleSemantique) -> tuple[Filtre, ...]:
    filtres = []
    for f in brut:
        nom, op, valeur = f["champ"], f["op"], f["valeur"]
        if nom not in contexte.filtres:
            raise Rejet("filtre_inconnu", f"Filtre indisponible pour votre profil : {nom}.")
        type_ = modele.champs[modele.filtres[nom].champ].type
        if not _valeur_conforme(type_, op, valeur):
            raise Rejet("filtre_invalide", f"Opérateur ou valeur incompatible pour {nom}.")
        filtres.append(Filtre(nom, op, valeur))
    return tuple(filtres)


def _verifier_grain(r: RequeteValidee, modele: ModeleSemantique) -> None:
    fines = {j.vers for j in modele.jointures if j.cardinalite == "1-N"}
    tables = {modele.champs[c].table for c, _ in r.champs(modele)}
    multiplicatrices = {
        t for t in tables & fines if any(
            modele.champs[c].table == t and modele.champs[c].restriction is None
            for c, _ in r.champs(modele)
        )
    }  # fmt: skip
    if len(multiplicatrices) > 1:
        raise Rejet(
            "grains_incompatibles", "Cette combinaison multiplierait les lignes par client."
        )
    if not multiplicatrices:
        return
    (table,) = multiplicatrices
    for i in r.indicateurs:
        champs = modele.indicateurs[i.nom].champs
        if champs and any(modele.champs[c].table != table for c in champs):
            raise Rejet(
                "grains_incompatibles",
                f"L'indicateur {i.nom} ne peut pas être croisé avec des données mensuelles.",
            )
