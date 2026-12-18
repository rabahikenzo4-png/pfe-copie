"""Chargeur des comptes : `policy/utilisateurs.yaml` -> `iam.*` (rapport v2, partie 10.1).

Le YAML est la source de vérité de **qui occupe quel poste** ; le poste donne la famille et, pour
PRD, le produit (`policy/matrice.yaml`). Le chargeur calcule d'abord un plan (fonction pure, testée
sans base), puis l'applique. Il est idempotent : relancé, il converge.

Un changement de poste, de famille, de produit ou de fin de contrat **révoque** les jetons du
compte ; un compte retiré du fichier est désactivé et révoqué. Un compte révoqué par un auditeur
reste bloqué : le chargeur ne le réactive pas, seule la commande `reactiver` le fait.
Aucun mot de passe n'est lu ni écrit ici. `version_source` est l'empreinte du YAML lors de la
dernière modification du compte.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator, FormatChecker

from sga.auth.modele import SYSTEME, Compte
from sga.auth.stockage import Stockage
from sga.pdp.acces.matrice import Matrice, Poste
from sga.policy.catalogue import RACINE

UTILISATEURS_PATH = RACINE / "policy" / "utilisateurs.yaml"
SCHEMA_PATH = RACINE / "policy" / "schemas" / "utilisateurs.schema.json"


class ChargementError(ValueError):
    """Fichier ou plan invalide : le message liste tous les problèmes, rien n'est écrit."""

    def __init__(self, problemes: list[str]) -> None:
        self.problemes = problemes
        super().__init__("Chargement refusé :\n  - " + "\n  - ".join(problemes))


@dataclass(frozen=True)
class Souhait:
    """Un compte tel que déclaré dans le YAML."""

    sub: str
    login: str
    nom: str
    prenom: str
    poste: str
    valid_until: datetime | None


@dataclass(frozen=True)
class Action:
    genre: str  # creer | modifier | desactiver | reactiver | garder_bloque
    sub: str
    compte: Compte | None = None
    motif_revocation: str | None = None


@dataclass(frozen=True)
class Plan:
    postes: tuple[Poste, ...]
    actions: tuple[Action, ...]
    version_source: str

    def genres(self, genre: str) -> list[str]:
        return [a.sub for a in self.actions if a.genre == genre]


def _dates_en_texte(valeur: Any) -> Any:
    """PyYAML lit `2027-04-05` comme une date ; le contrat attend un texte."""
    if isinstance(valeur, date):
        return valeur.isoformat()
    if isinstance(valeur, dict):
        return {k: _dates_en_texte(v) for k, v in valeur.items()}
    if isinstance(valeur, list):
        return [_dates_en_texte(v) for v in valeur]
    return valeur


def lire_utilisateurs(
    chemin: Path = UTILISATEURS_PATH, schema: Path = SCHEMA_PATH
) -> tuple[list[Souhait], str]:
    """Comptes du fichier et empreinte du contenu (`version_source`)."""
    brut = Path(chemin).read_bytes()
    try:
        data = _dates_en_texte(yaml.safe_load(brut))
    except yaml.YAMLError as exc:
        raise ChargementError([f"YAML illisible : {exc}"]) from exc
    validateur = Draft202012Validator(
        json.loads(Path(schema).read_text(encoding="utf-8")), format_checker=FormatChecker()
    )
    erreurs = sorted(validateur.iter_errors(data), key=lambda e: list(map(str, e.path)))
    if erreurs:
        raise ChargementError(
            [f"{'.'.join(map(str, e.path)) or '(racine)'} : {e.message}" for e in erreurs]
        )
    souhaits = [
        Souhait(
            u["sub"], u["login"], u["nom"], u["prenom"], u["poste"],
            _fin_de_contrat(u.get("valid_until")),
        )  # fmt: skip
        for u in data["utilisateurs"]
    ]
    problemes = []
    for champ in ("sub", "login"):
        valeurs = [getattr(s, champ) for s in souhaits]
        doubles = sorted({v for v in valeurs if valeurs.count(v) > 1})
        problemes += [f"{champ} en double : {v}" for v in doubles]
    if problemes:
        raise ChargementError(problemes)
    return souhaits, hashlib.sha256(brut).hexdigest()


def _fin_de_contrat(texte: str | None) -> datetime | None:
    """`2027-04-05` : l'accès est refusé dès le premier instant de ce jour (UTC)."""
    if texte is None:
        return None
    jour = date.fromisoformat(texte)
    return datetime(jour.year, jour.month, jour.day, tzinfo=UTC)


def planifier(
    souhaits: list[Souhait],
    existants: list[Compte],
    matrice: Matrice,
    version_source: str,
    maintenant: datetime,
) -> Plan:
    """Écart entre le YAML et la base. Aucune écriture."""
    problemes = [
        f"{s.sub} : poste inconnu ({s.poste})" for s in souhaits if s.poste not in matrice.postes
    ]
    par_sub = {c.sub: c for c in existants}
    souhaites = {s.sub for s in souhaits}
    for s in souhaits:
        autre = next((c for c in existants if c.login == s.login and c.sub != s.sub), None)
        if autre is not None:
            problemes.append(f"{s.sub} : le login {s.login} appartient déjà à {autre.sub}")
    if problemes:
        raise ChargementError(problemes)

    actions: list[Action] = []
    for s in souhaits:
        poste = matrice.postes[s.poste]
        voulu = Compte(
            sub=s.sub, login=s.login, nom=s.nom, prenom=s.prenom, poste=poste.code,
            famille=poste.famille, produit=poste.produit, valid_until=s.valid_until,
            version_source=version_source,
        )  # fmt: skip
        actuel = par_sub.get(s.sub)
        if actuel is None:
            actions.append(Action("creer", s.sub, voulu))
            continue
        ancien_poste = (actuel.poste, actuel.famille, actuel.produit)
        if ancien_poste != (voulu.poste, voulu.famille, voulu.produit):
            motif = "changement_poste"
        elif actuel.valid_until != voulu.valid_until:
            motif = "changement_contrat"
        else:
            motif = None
        identite = (actuel.login, actuel.nom, actuel.prenom)
        if motif or identite != (voulu.login, voulu.nom, voulu.prenom):
            actions.append(Action("modifier", s.sub, voulu, motif))
        if not actuel.actif:
            bloque = actuel.desactive_par != SYSTEME  # révoqué par un auditeur : ne pas rouvrir
            actions.append(Action("garder_bloque" if bloque else "reactiver", s.sub))
    actions += [
        Action("desactiver", c.sub, motif_revocation="depart")
        for c in existants
        if c.sub not in souhaites and c.actif
    ]
    return Plan(tuple(matrice.postes.values()), tuple(actions), version_source)


def appliquer(plan: Plan, stockage: Stockage, maintenant: datetime) -> None:
    """Postes d'abord (les comptes y renvoient), puis les comptes ; une révocation suit sa cause."""
    stockage.enregistrer_postes(list(plan.postes))
    for a in plan.actions:
        if a.genre == "creer" and a.compte is not None:
            stockage.creer_compte(a.compte, maintenant)
        elif a.genre == "modifier" and a.compte is not None:
            stockage.mettre_a_jour_compte(a.compte, maintenant)
            if a.motif_revocation:
                stockage.revoquer(a.sub, a.motif_revocation, SYSTEME, maintenant, desactiver=False)
        elif a.genre == "desactiver":
            stockage.desactiver(a.sub, SYSTEME, "depart", maintenant)
            stockage.revoquer(a.sub, "depart", SYSTEME, maintenant, desactiver=False)
        elif a.genre == "reactiver":
            stockage.reactiver(a.sub)
