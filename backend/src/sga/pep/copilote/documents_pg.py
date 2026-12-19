"""Recherche documentaire sur PostgreSQL (rôle `sga_rag_reader`, pool `sga.connexions`) et
embeddings de la question. Couvert par les tests d'intégration (PostgreSQL requis)."""

from __future__ import annotations

from collections.abc import Mapping

import psycopg

from sga.connexions import connexion
from sga.llm.client import LlmError
from sga.llm.embed import Embedder
from sga.pep.copilote.erreurs import ComposantIndisponible
from sga.rag.corpus import Document
from sga.rag.fusion import SEUIL_DEFAUT, Contexte
from sga.rag.recherche import Resultat, rechercher


class DocumentsPg:
    def __init__(
        self,
        dsn: str,
        embedder: Embedder,
        corpus: Mapping[str, Document],
        *,
        seuil: float = SEUIL_DEFAUT,
    ) -> None:
        self.dsn, self.embedder, self.corpus, self.seuil = dsn, embedder, corpus, seuil

    def rechercher(self, question: str, contexte: Contexte) -> Resultat:
        try:
            with connexion(self.dsn) as conn:
                return rechercher(
                    conn, question, contexte, self.embedder, self.corpus, seuil=self.seuil
                )
        except LlmError as exc:  # embeddings de la question (Ollama)
            raise ComposantIndisponible("llm") from exc
        except (psycopg.Error, OSError) as exc:  # PoolTimeout est une OperationalError
            raise ComposantIndisponible("documents") from exc
