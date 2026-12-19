"""Commandes du RAG (`python -m sga.rag ...`).

    ingerer [--tout] [--dossier D] [--a-blanc]   aligne rag.* sur rag/corpus (rôle sga_rag_writer)

Nécessite `SGA_RAG_WRITER_DSN` ; les embeddings suivent `EMBED_MODE` et `EMBED_MODEL` (Ollama sur le
CPU du portable par défaut, `mock` en dev et en test seulement).
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

import psycopg

from sga.llm.client import LlmError
from sga.llm.embed import Embedder
from sga.rag.corpus import CORPUS_DIR, CorpusError, charger_corpus
from sga.rag.ingestion import IngestionError, Rapport, ingerer
from sga.settings import SettingsError, require_dsn


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m sga.rag", description=__doc__.split("\n")[0])
    sous = p.add_subparsers(dest="commande", required=True)
    i = sous.add_parser("ingerer", help="ingère le corpus dans rag.*")
    i.add_argument("--dossier", type=Path, default=CORPUS_DIR)
    i.add_argument("--tout", action="store_true", help="réingère tous les documents")
    i.add_argument("--a-blanc", action="store_true", help="valide le corpus sans rien écrire")
    return p


def _afficher(rapport: Rapport) -> None:
    print(
        f"{len(rapport.ajoutes)} ajoutés, {len(rapport.mis_a_jour)} mis à jour, "
        f"{len(rapport.inchanges)} inchangés, {len(rapport.supprimes)} supprimés ; "
        f"{rapport.extraits} extraits écrits (modèle {rapport.modele})."
    )
    if rapport.reingestion_complete:
        print("Réingestion complète (changement de modèle d'embedding ou option --tout).")


def main(
    argv: Sequence[str] | None = None,
    *,
    connexion: Callable[[], psycopg.Connection] | None = None,
    embedder: Embedder | None = None,
) -> int:
    args = _parser().parse_args(argv)
    try:
        documents = charger_corpus(args.dossier)
        if args.a_blanc:
            print(f"Corpus valide : {len(documents)} documents.")
            return 0
        if embedder is None:
            from sga.llm.factory import build_embedder_depuis_env

            embedder = build_embedder_depuis_env()
        if connexion is None:
            dsn = require_dsn("SGA_RAG_WRITER_DSN")

            def connexion() -> psycopg.Connection:
                return psycopg.connect(dsn)

        with connexion() as conn:
            rapport = ingerer(conn, documents, embedder, tout=args.tout)
    except (CorpusError, IngestionError, psycopg.Error, OSError, LlmError, SettingsError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
    _afficher(rapport)
    return 0
