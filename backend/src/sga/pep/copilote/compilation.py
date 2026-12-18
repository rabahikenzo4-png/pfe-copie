"""Étapes `compilation` et `controle` : requête validée -> SQL, puis seconde barrière indépendante.

Les modes accordés par le PDP (exact, généralisé…) vont au compilateur. Le contrôle relit le SQL
compilé avec son propre analyseur : un défaut du compilateur ne peut pas ouvrir une fuite.
Les codes d'erreur détaillés vont dans l'audit ; l'utilisateur ne voit qu'une erreur générique.
"""

from __future__ import annotations

from sga.pdp.acces import Decision
from sga.pep.copilote.erreurs import Refus
from sga.semantique.compilateur import Chemins, Compilation, ErreurCompilation, compiler
from sga.semantique.controle import ControleRefuse, controler
from sga.semantique.modele import ModeleSemantique
from sga.semantique.validation import RequeteValidee

_GENERIQUE = "La requête n'a pas pu être exécutée en toute sécurité."


def compiler_requete(
    requete: RequeteValidee,
    modele: ModeleSemantique,
    k: int,
    decision: Decision,
    chemin: Chemins | None = None,
) -> Compilation:
    modes = {c.colonne: c.mode for c in decision.colonnes}
    try:
        return compiler(requete, modele, k, modes=modes, chemin=chemin)
    except (ErreurCompilation, ValueError) as exc:  # ValueError : aucun chemin de jointure
        code = exc.motif if isinstance(exc, ErreurCompilation) else "chemin_introuvable"
        raise Refus("hors_perimetre", f"compilation:{code}", _GENERIQUE, erreur=True) from exc


def controler_sql(compilation: Compilation, modele: ModeleSemantique, k: int) -> None:
    try:
        controler(compilation, modele, k)
    except ControleRefuse as exc:
        raise Refus("hors_perimetre", f"controle:{exc.code}", _GENERIQUE, erreur=True) from exc
