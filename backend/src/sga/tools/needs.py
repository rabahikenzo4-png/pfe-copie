"""Besoins de l'optimiseur : colonnes candidates -> `Need` avec substitutions statiques."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from sga.optimizer.model import Need

# Colonne demandée -> substituts possibles et qualité de couverture (< 1 : approximation).
SUBSTITUTES: dict[str, dict[str, float]] = {
    "wilaya": {"code_agence": 0.7},
    "code_agence": {"wilaya": 0.6},
    "top_client_actif": {"top_csm": 0.6},
    "top_carte": {"score_appetence_carte": 0.4},
    "top_epargne": {"score_appetence_epargne": 0.4},
    "appli": {"score_appetence_appli": 0.4},
    "libelle_segment": {"libelle_profil_sga": 0.5},
    "libelle_profil_sga": {"libelle_segment": 0.5},
}


@dataclass(frozen=True)
class Substitution:
    wanted: str
    used: str
    quality: float


def build_needs(columns: Sequence[str]) -> tuple[Need, ...]:
    return tuple(
        Need(name=c, importance=1.0, alternatives={c: 1.0, **SUBSTITUTES.get(c, {})})
        for c in columns
    )


def substitutions(needs: Sequence[Need], selected: Collection[str]) -> list[Substitution]:
    """Besoins couverts par un substitut de qualité < 1 plutôt que par la colonne demandée."""
    found = []
    for need in needs:
        if need.name in selected:
            continue
        used = [(q, c) for c, q in need.alternatives.items() if c in selected]
        if used:
            quality, column = max(used)
            found.append(Substitution(need.name, column, quality))
    return found
