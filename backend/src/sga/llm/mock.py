"""Simulateurs du LLM et des embeddings : développer et tester tout le pipeline sans GPU (P5).

`MockLlmClient` répond depuis des fixtures (`*.json`) : chacune est un objet ou une liste d'objets
`{"question": texte, "requete": objet}` (même forme que `semantic/exemples/requetes.exemple.json`).
La clé est la **question normalisée** : minuscules, sans accents, ponctuation réduite à un espace.
Contrat avec le pipeline (P6) : le message `user` envoyé à `chat` est la question de l'utilisateur,
seule ; le contexte (colonnes, glossaire) va dans `system`. Question inconnue : `LlmError`.

Ces simulateurs valident le pipeline **après** le LLM (validation, PDP, compilation), jamais la
qualité de la traduction ni la pertinence du RAG : aucune mesure n'est faite avec eux. Ils sont
refusés au démarrage hors `dev` et `test` (`sga.settings`).
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from sga.llm.client import LlmError
from sga.llm.embed import EMBEDDING_DIM

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normaliser_question(texte: str) -> str:
    sans_accents = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return _NON_ALNUM.sub(" ", sans_accents.lower()).strip()


class MockLlmClient:
    mode = "mock"

    def __init__(self, dossier: str | Path) -> None:
        self.reponses: dict[str, str] = {}
        fichiers = sorted(Path(dossier).glob("*.json"))
        if not fichiers:
            raise ValueError(f"aucune fixture LLM (*.json) dans {dossier}")
        for fichier in fichiers:
            contenu = json.loads(fichier.read_text(encoding="utf-8"))
            for entree in contenu if isinstance(contenu, list) else [contenu]:
                cle = normaliser_question(entree["question"])
                if not cle:
                    raise ValueError(f"{fichier.name} : question vide")
                if cle in self.reponses:
                    raise ValueError(f"{fichier.name} : question en double")
                self.reponses[cle] = json.dumps(entree["requete"], ensure_ascii=False)

    def chat(self, system: str, user: str, schema: dict[str, Any] | None = None) -> str:
        try:
            return self.reponses[normaliser_question(user)]
        except KeyError:
            raise LlmError("mock : question sans fixture") from None

    def disponible(self) -> bool:
        return True


class MockEmbedder:
    """Vecteurs déterministes dérivés d'un hachage, en 768 dimensions, de norme 1."""

    mode = "mock"
    model = "mock-sha256-768"

    def embed(
        self, texts: Sequence[str], kind: Literal["document", "query"]
    ) -> list[list[float]]:
        return [self._vecteur(t) for t in texts]

    @staticmethod
    def _vecteur(texte: str) -> list[float]:
        octets = b""
        compteur = 0
        while len(octets) < EMBEDDING_DIM:
            octets += hashlib.sha256(f"{compteur}:{texte}".encode()).digest()
            compteur += 1
        valeurs = [(b - 127.5) / 127.5 for b in octets[:EMBEDDING_DIM]]
        norme = sum(v * v for v in valeurs) ** 0.5
        return [v / norme for v in valeurs]
