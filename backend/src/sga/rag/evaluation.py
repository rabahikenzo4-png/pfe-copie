"""Évaluation de la recherche documentaire (P8.6) : métriques, réglage et mesure du seuil.

30 questions (`rag/evaluation/questions.json`) : 10 servent à RÉGLER le seuil de similarité, les 20
autres à le MESURER (jamais le même jeu). Une question « négative » n'a aucun document attendu : la
bonne réponse est « aucun document pertinent ». Module pur : les listes classées viennent de la
recherche (`python -m sga.rag evaluer`), ce module ne touche ni la base ni les embeddings.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from sga.rag.corpus import RAG_DIR

QUESTIONS_PATH = RAG_DIR / "evaluation" / "questions.json"
JEUX = ("reglage", "mesure")
RANG_MAX = 4  # rappel@4 : les 4 extraits que renvoie la recherche
GRILLE = tuple(i / 100 for i in range(0, 101))  # seuils essayés : 0,00 à 1,00


class EvaluationError(ValueError):
    """Jeu de questions invalide."""


@dataclass(frozen=True)
class Question:
    id: str
    jeu: str
    famille: str
    produit: str | None
    question: str
    attendus: tuple[str, ...]

    @property
    def negative(self) -> bool:
        return not self.attendus


@dataclass(frozen=True)
class Resultat:
    """Réponse de la recherche à une question, sans seuil : (document, similarité) classés."""

    question: Question
    classes: tuple[tuple[str, float], ...]


def charger_questions(chemin: Path = QUESTIONS_PATH) -> list[Question]:
    brut = json.loads(chemin.read_text(encoding="utf-8"))
    questions = [
        Question(q["id"], q["jeu"], q["famille"], q["produit"], q["question"], tuple(q["attendus"]))
        for q in brut
    ]
    ids = [q.id for q in questions]
    doubles = sorted({i for i in ids if ids.count(i) > 1})
    problemes = [f"identifiant en double : {i}" for i in doubles]
    problemes += [f"{q.id} : jeu inconnu '{q.jeu}'" for q in questions if q.jeu not in JEUX]
    if problemes:
        raise EvaluationError("Questions invalides : " + " ; ".join(problemes))
    return questions


def rang(resultat: Resultat) -> int | None:
    """Rang (à partir de 1) du premier document attendu parmi les extraits classés, sinon `None`."""
    for i, (document, _) in enumerate(resultat.classes, start=1):
        if document in resultat.question.attendus:
            return i
    return None


def rappel_a_4(resultats: Sequence[Resultat]) -> float:
    """Part des questions positives dont un document attendu est parmi les 4 premiers classés."""
    positives = [r for r in resultats if not r.question.negative]
    if not positives:
        raise EvaluationError("aucune question positive")
    return sum(1 for r in positives if (rang(r) or RANG_MAX + 1) <= RANG_MAX) / len(positives)


def mrr(resultats: Sequence[Resultat]) -> float:
    """Moyenne des inverses du rang (0 si absent) sur les questions positives."""
    positives = [r for r in resultats if not r.question.negative]
    if not positives:
        raise EvaluationError("aucune question positive")
    return sum(1 / rang(r) if rang(r) else 0.0 for r in positives) / len(positives)


def bonne_reponse(resultat: Resultat, seuil: float) -> bool:
    """Avec ce seuil : une positive garde un document attendu parmi les 4 premiers ; une négative
    ne garde aucun extrait."""
    gardes = [d for d, s in resultat.classes[:RANG_MAX] if s >= seuil]
    if resultat.question.negative:
        return not gardes
    return any(d in resultat.question.attendus for d in gardes)


def exactitude(resultats: Sequence[Resultat], seuil: float) -> float:
    return sum(bonne_reponse(r, seuil) for r in resultats) / len(resultats)


def regler_seuil(resultats: Sequence[Resultat], grille: Sequence[float] = GRILLE) -> float:
    """Seuil de la grille qui maximise l'exactitude ; à égalité, le milieu des seuils optimaux
    (le plus loin des deux bords, donc le moins fragile)."""
    if not resultats:
        raise EvaluationError("aucune question pour régler le seuil")
    notes = [(exactitude(resultats, s), s) for s in grille]
    meilleur = max(n for n, _ in notes)
    optimaux = sorted(s for n, s in notes if n == meilleur)
    return optimaux[len(optimaux) // 2]


def metriques(resultats: Sequence[Resultat], seuil: float) -> dict[str, float | int]:
    negatives = [r for r in resultats if r.question.negative]
    positives = [r for r in resultats if not r.question.negative]
    return {
        "questions": len(resultats),
        "positives": len(positives),
        "negatives": len(negatives),
        "rappel_a_4": rappel_a_4(resultats),
        "mrr": mrr(resultats),
        "seuil": seuil,
        "exactitude": exactitude(resultats, seuil),
        "positives_repondues": sum(bonne_reponse(r, seuil) for r in positives),
        "negatives_ecartees": sum(bonne_reponse(r, seuil) for r in negatives),
    }


def detail(resultat: Resultat) -> dict[str, object]:
    """Une ligne par question : rang et similarité du document attendu, meilleure similarité."""
    attendu = [s for d, s in resultat.classes if d in resultat.question.attendus]
    return {
        "id": resultat.question.id,
        "jeu": resultat.question.jeu,
        "negative": resultat.question.negative,
        "rang": rang(resultat),
        "sim_attendu": round(max(attendu), 3) if attendu else None,
        "sim_max": round(max((s for _, s in resultat.classes), default=0.0), 3),
    }


def rapport(resultats: Sequence[Resultat]) -> dict[str, object]:
    """Règle le seuil sur le jeu `reglage`, le mesure sur le jeu `mesure`."""
    reglage = [r for r in resultats if r.question.jeu == "reglage"]
    mesure = [r for r in resultats if r.question.jeu == "mesure"]
    seuil = regler_seuil(reglage)
    return {
        "seuil_regle": seuil,
        "reglage": metriques(reglage, seuil),
        "mesure": metriques(mesure, seuil),
        "detail": [detail(r) for r in resultats],
        "echecs_mesure": [
            {"id": r.question.id, "attendus": list(r.question.attendus),
             "classes": [[d, round(s, 3)] for d, s in r.classes]}
            for r in mesure if not bonne_reponse(r, seuil)
        ],
    }  # fmt: skip
