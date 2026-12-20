"""SQL de l'export de ciblage (P9.5) : le seul SQL compilé qui rend une ligne par client.

Il ne passe pas par le compilateur des agrégats : colonnes de sortie et filtres sont pris dans des
listes fermées (matrice, `export: true`), les valeurs sont liées et le texte vient du modèle relu.
Le PDP décide en plus sur les colonnes, en mode export (`Demande.export`).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sga.semantique.compilateur import ALIAS_RACINE, _Plan
from sga.semantique.modele import ModeleSemantique
from sga.semantique.validation import Filtre

IDENTIFIANT = "radical"
RELATION_IDENTITE = "core.client_identite"
# Critères permis : quasi-identifiants généralisés et scores. L'âge exact n'en fait pas partie.
FILTRES_EXPORT = frozenset({"wilaya", "tranche_age", "score_attrition"})
PREFIXE_SCORE = "score_appetence_"


@dataclass(frozen=True)
class Export:
    sql: str
    params: dict[str, Any]
    colonnes: tuple[str, ...]  # colonnes du fichier
    catalogue: tuple[str, ...]  # colonnes du catalogue que le PDP doit accorder


def filtre_exportable(nom: str) -> bool:
    return nom in FILTRES_EXPORT or nom.startswith(PREFIXE_SCORE)


def compiler_export(filtres: Sequence[Filtre], modele: ModeleSemantique, limite: int) -> Export:
    """`filtres` : déjà validés (noms connus, types conformes). Lève `ValueError` si l'un d'eux
    n'est pas exportable ou s'il n'y en a aucun : jamais d'export de toute la clientèle."""
    if not filtres or not all(filtre_exportable(f.nom) for f in filtres):
        raise ValueError("critères d'export absents ou interdits")
    plan = _Plan(modele, modele.chemin)
    champs: dict[str, tuple[str, str | None]] = {
        "tranche_age": ("tranche_age", None),
        "wilaya": ("wilaya", None),
    }
    for f in filtres:  # un score qui sert de critère figure dans le fichier
        if f.nom.startswith("score_"):
            declare = modele.filtres[f.nom]
            champs[f.nom] = (declare.champ, declare.produit)
    selection = [f"i.{IDENTIFIANT} AS {IDENTIFIANT}"] + [
        f"{plan.expression(champ, produit)} AS {nom}" for nom, (champ, produit) in champs.items()
    ]
    conditions = [plan.filtre(f) for f in filtres]
    catalogue = dict.fromkeys([IDENTIFIANT])
    for champ, produit in champs.values():
        catalogue.update(dict.fromkeys(modele.colonnes_catalogue(champ, produit)))
    racine = modele.tables[modele.racine].relation
    sql = (
        f"SELECT {', '.join(selection)} FROM {racine} AS {ALIAS_RACINE} "
        f"JOIN {RELATION_IDENTITE} AS i ON i.id_client = {ALIAS_RACINE}.id_client"
        + "".join(f" {j}" for j in plan.jointures)
        + f" WHERE {' AND '.join(conditions)} ORDER BY {ALIAS_RACINE}.id_client "
        f"LIMIT {plan.lier(limite)}"
    )
    return Export(sql, dict(plan.params), (IDENTIFIANT, *champs), tuple(catalogue))
