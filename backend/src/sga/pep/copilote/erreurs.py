"""Erreurs de contrôle de flux du pipeline : un refus (ou une erreur) devient une réponse 200."""

from __future__ import annotations

MOTIFS = (
    "rbac", "abac", "mls", "ucon", "sod", "k_anonymat", "inference", "finalite", "hors_perimetre",
)  # fmt: skip


class Refus(Exception):  # noqa: N818 - nom métier
    """Le Copilot ne répond pas à la question.

    `motif` : famille du contrat d'API (`MOTIFS`) ; `code` : code stable écrit dans l'audit ;
    `explication` : phrase pour l'utilisateur, sans détail interne. `erreur=True` : le refus vient
    d'un défaut interne (compilation, contrôle, exécution) et se rend `statut = erreur`.
    """

    def __init__(self, motif: str, code: str, explication: str, *, erreur: bool = False) -> None:
        super().__init__(f"{motif}/{code} : {explication}")
        self.motif, self.code, self.explication, self.erreur = motif, code, explication, erreur

    @property
    def statut(self) -> str:
        return "erreur" if self.erreur else "refus"


class ComposantIndisponible(Exception):  # noqa: N818 - nom métier
    """Un composant requis est arrêté : réponse 503 `<composant>_indisponible`."""

    def __init__(self, composant: str) -> None:
        super().__init__(composant)
        self.composant = composant
