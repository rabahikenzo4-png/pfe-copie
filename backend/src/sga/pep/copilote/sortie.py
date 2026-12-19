"""Étape `sortie` : graphique, synthèse déterministe et réponse au format de `api.md`.

Aucun LLM ici : la phrase de synthèse est construite depuis la requête validée et le résultat.
Les décimaux sont rendus en nombres JSON ; le SQL n'est jamais rendu.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sga.pep.copilote.erreurs import Refus
from sga.pep.copilote.execution import Resultat
from sga.semantique.modele import ModeleSemantique
from sga.semantique.validation import RequeteValidee
from sga.tools.chart import ChartBlocked, build_chart

_TYPES = {"barres": "bar", "lignes": "line", "secteurs": "pie"}


def _valeur(v: Any) -> Any:
    return float(v) if isinstance(v, Decimal) else v


def graphique(requete: RequeteValidee, resultat: Resultat, k: int) -> dict[str, Any] | None:
    """`None` pour « tableau », « carte » (non rendue), « aucun », résultat vide ou bloqué."""
    type_ = _TYPES.get(requete.graphique)
    if type_ is None or not resultat.lignes:
        return None
    try:
        option = build_chart(
            type_, resultat.colonnes, resultat.lignes, resultat.effectifs, k=k, aggregated=True
        )  # fmt: skip
    except ChartBlocked:  # le tableau reste libérable, pas le graphique
        return None
    return {"type": type_, "option_echarts": option}


def synthese(requete: RequeteValidee, resultat: Resultat, modele: ModeleSemantique, k: int) -> str:
    if not resultat.lignes:
        if resultat.masques:
            return f"Aucun groupe n'atteint le seuil de {k} clients : rien à afficher."
        return "Aucun client ne correspond à la demande."
    mesures = ", ".join(modele.indicateurs[i.nom].libelle for i in requete.indicateurs)
    axes = ", ".join(modele.dimensions[d].libelle for d in requete.dimensions)
    phrase = f"{len(resultat.lignes)} groupe(s) : {mesures or 'effectif'}"
    phrase += f", par {axes}." if axes else "."
    if resultat.masques:
        phrase += f" {resultat.masques} groupe(s) masqué(s) (moins de {k} clients)."
    return phrase


def reponse_ok(
    brute: dict[str, Any],
    requete: RequeteValidee,
    resultat: Resultat,
    modele: ModeleSemantique,
    k: int,
    *,
    mode_llm: str,
    audit_seq: int,
) -> dict[str, Any]:
    return {
        "statut": "ok",
        "outil": "donnees",
        "requete_semantique": brute,
        "colonnes": list(resultat.colonnes),
        "lignes": [[_valeur(v) for v in ligne] for ligne in resultat.lignes],
        "groupes_masques": resultat.masques,
        "graphique": graphique(requete, resultat, k),
        "synthese": synthese(requete, resultat, modele, k),
        "equivalences": [
            {"de": e.de, "vers": e.vers, "raison": e.raison} for e in requete.equivalences
        ],
        "mode_llm": mode_llm,
        "audit_seq": audit_seq,
    }


def reponse_refus(
    refus: Refus, *, mode_llm: str, audit_seq: int, reference: dict[str, Any] | None = None
) -> dict[str, Any]:
    if refus.erreur:
        return {
            "statut": "erreur", "explication": refus.explication,
            "mode_llm": mode_llm, "audit_seq": audit_seq,
        }  # fmt: skip
    reponse = {
        "statut": "refus", "motif": refus.motif, "explication": refus.explication,
        "mode_llm": mode_llm, "audit_seq": audit_seq,
    }  # fmt: skip
    if reference is not None:  # document de politique qui explique ce motif (P8.5)
        reponse["reference"] = reference
    return reponse
