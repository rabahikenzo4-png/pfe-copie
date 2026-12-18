"""Étape `entree` : la question, seule entrée libre du pipeline, est bornée d'abord."""

from __future__ import annotations

from sga.pep.copilote.erreurs import Refus

MAX_QUESTION = 500


def normaliser(question: str) -> str:
    texte = question.strip()
    if not 1 <= len(texte) <= MAX_QUESTION:
        raise Refus(
            "hors_perimetre", "question_invalide",
            f"La question doit faire entre 1 et {MAX_QUESTION} caractères.",
        )  # fmt: skip
    return texte
