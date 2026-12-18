"""Modèle du PDP par famille (refonte v2, ADR 0012 et 0013). Aucune dépendance LLM (ADR 0002).

Une `Demande` décrit ce que l'utilisateur veut faire, jamais ce qu'il a le droit de faire : les
droits viennent de la matrice. Les paramètres de sûreté n'ont pas de valeur par défaut permissive :
`inference_ok` est obligatoire, et une taille de groupe ou une limite inconnue (None) refuse.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Mode(StrEnum):
    """Traitement d'une colonne (rapport v2, partie 3.4). Les valeurs sont celles de la matrice."""

    REFUSE = "REFUSE"
    AGREGE = "AGREGE"
    GENERALISE = "GENERALISE"
    PSEUDONYMISE = "PSEUDONYMISE"
    CLAIR = "CLAIR"
    EXPORT_FINALISE = "EXPORT_FINALISE"


class Verdict(StrEnum):
    ACCORDE = "ACCORDE"
    REFUSE = "REFUSE"


# Modes qui abaissent le rang MLS d'un niveau (rapport v2, partie 4 ; ADR 0006).
MODES_DECLASSANTS = frozenset({Mode.AGREGE, Mode.PSEUDONYMISE})
# Modes qui exigent un groupe d'au moins k clients distincts (rapport v2, partie 4).
MODES_AVEC_K = frozenset({Mode.AGREGE, Mode.GENERALISE})

FINALITE_EXPORT = "campagne"


def rang_effectif(rang: int | None, mode: Mode) -> int:
    """Rang MLS exigé pour lire une colonne dans ce mode (rapport v2, partie 4 ; ADR 0006).

    Hors rang (l'identifiant) : habilitation 1 au moins. Sinon agréger ou pseudonymiser abaisse le
    rang d'un niveau, avec un plancher de 1. La généralisation n'abaisse rien : choix prudent.
    """
    if rang is None:
        return 1
    return max(1, rang - 1) if mode in MODES_DECLASSANTS else rang

# Règles évaluées par colonne, dans l'ordre d'affichage des violations.
REGLES_COLONNE = ("rbac", "export", "agregat", "portee", "mls")
# Règles évaluées pour toute la demande.
REGLES_GLOBALES = ("ucon", "inference", "k_anonymat", "finalite", "plafond_export", "export")


def _aware(valeur: datetime | None, nom: str) -> None:
    if valeur is not None and valeur.tzinfo is None:
        raise ValueError(f"{nom} doit être un datetime avec fuseau horaire")


@dataclass(frozen=True)
class Principal:
    """Utilisateur authentifié : ce que dit son jeton (docs/contrats/jeton.md), rien de plus."""

    sub: str
    famille: str
    poste: str
    produit: str | None = None  # portée ABAC, PRD seulement
    valid_until: datetime | None = None  # None = sans expiration (CDI)

    def __post_init__(self) -> None:
        _aware(self.valid_until, "valid_until")


@dataclass(frozen=True)
class Demande:
    """Accès aux données demandé.

    `colonnes` : toutes les colonnes nécessaires, en sélection comme en filtre.

    - `agrege` : la requête ne renvoie que des agrégats (COUNT, AVG, SUM, taux) ;
    - `export` : export de ciblage nominatif ; exclut `agrege` ;
    - `taille_groupe` : plus petit groupe de clients **distincts** du résultat (mode agrégé), ou
      plus petite classe d'équivalence des quasi-identifiants généralisés (détail) ;
    - `limite` : nombre de lignes demandées (export) ;
    - `inference_ok` : verdict du détecteur d'attaques par différence, calculé hors PDP (ADR 0010).
      Obligatoire : l'oublier casse l'appel au lieu d'ouvrir l'accès (fail-closed).
    """

    principal: Principal
    colonnes: tuple[str, ...]
    agrege: bool
    maintenant: datetime
    inference_ok: bool
    export: bool = False
    finalite: str | None = None
    taille_groupe: int | None = None
    limite: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.inference_ok, bool):
            raise TypeError("inference_ok doit être un booléen explicite (True ou False)")
        if self.maintenant.tzinfo is None:
            raise ValueError("maintenant doit être un datetime avec fuseau horaire")


@dataclass(frozen=True)
class FaitsColonne:
    """Résultat brut des règles pour une colonne (moteur Python ou encodage Z3)."""

    mode: Mode  # mode effectif dans cette demande (avant décision)
    rbac: bool
    export: bool
    agregat: bool
    portee: bool
    mls: bool

    def controles(self) -> tuple[tuple[str, bool], ...]:
        return tuple((regle, getattr(self, regle)) for regle in REGLES_COLONNE)


@dataclass(frozen=True)
class FaitsGlobaux:
    ucon: bool
    inference: bool
    k_anonymat: bool
    finalite: bool
    plafond_export: bool
    export: bool

    def violations(self) -> tuple[str, ...]:
        return tuple(r for r in REGLES_GLOBALES if not getattr(self, r))


@dataclass(frozen=True)
class DecisionColonne:
    colonne: str
    mode: Mode  # REFUSE si la colonne n'est pas accordée
    violations: tuple[str, ...] = ()


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    colonnes: tuple[DecisionColonne, ...]
    violations: tuple[str, ...]  # violations de niveau demande (ucon, k_anonymat, finalite…)
    version: str

    @property
    def accordee(self) -> bool:
        return self.verdict is Verdict.ACCORDE

    def mode(self, colonne: str) -> Mode:
        return next(c.mode for c in self.colonnes if c.colonne == colonne)

    def to_dict(self) -> dict:
        """Forme sérialisable, destinée à la preuve du journal d'audit."""
        return {
            "verdict": self.verdict.value,
            "version": self.version,
            "violations": list(self.violations),
            "colonnes": [
                {"colonne": c.colonne, "mode": c.mode.value, "violations": list(c.violations)}
                for c in self.colonnes
            ],
        }


@dataclass(frozen=True)
class DecisionAction:
    autorisee: bool
    action: str
    violations: tuple[str, ...] = ()
