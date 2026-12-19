"""Chargement du corpus de questions de référence (`policy/corpus_optimiseur.yaml`, P7.1)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from sga.policy.catalogue import RACINE

CORPUS_PATH = RACINE / "policy" / "corpus_optimiseur.yaml"
SCHEMA_PATH = RACINE / "policy" / "schemas" / "corpus.schema.json"


@dataclass(frozen=True)
class Question:
    id: str
    famille: str
    poste: str | None
    texte: str
    requete: dict[str, Any]


def charger_corpus(chemin: Path = CORPUS_PATH, schema: Path = SCHEMA_PATH) -> list[Question]:
    """Questions du corpus, dans l'ordre du fichier. Un fichier non conforme lève `ValueError`."""
    data = yaml.safe_load(chemin.read_text(encoding="utf-8"))
    validateur = Draft202012Validator(json.loads(schema.read_text(encoding="utf-8")))
    erreurs = sorted(validateur.iter_errors(data), key=lambda e: list(map(str, e.path)))
    if erreurs:
        raise ValueError(
            "Corpus invalide :\n  - "
            + "\n  - ".join(f"{'.'.join(map(str, e.path))} : {e.message}" for e in erreurs)
        )
    return [
        Question(q["id"], q["famille"], q.get("poste"), q["texte"], q["requete"])
        for q in data["questions"]
    ]


def statut_corpus(chemin: Path = CORPUS_PATH) -> str:
    """`brouillon` ou `valide` : l'encadrante valide le corpus, la couverture en dépend."""
    return str(yaml.safe_load(chemin.read_text(encoding="utf-8"))["statut"])
