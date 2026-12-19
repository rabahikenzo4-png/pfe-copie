"""Commandes du RAG (`python -m sga.rag ...`).

    ingerer [--tout] [--dossier D] [--a-blanc]   aligne rag.* sur rag/corpus (rôle sga_rag_writer)
    evaluer [--sortie F]                         rappel@4, MRR, seuil sur 30 questions (SGA_RAG_DSN)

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
    e = sous.add_parser("evaluer", help="évalue la recherche sur rag/evaluation/questions.json")
    e.add_argument("--sortie", type=Path, default=RAPPORT_EVALUATION)
    return p


def _afficher(rapport: Rapport) -> None:
    print(
        f"{len(rapport.ajoutes)} ajoutés, {len(rapport.mis_a_jour)} mis à jour, "
        f"{len(rapport.inchanges)} inchangés, {len(rapport.supprimes)} supprimés ; "
        f"{rapport.extraits} extraits écrits (modèle {rapport.modele})."
    )
    if rapport.reingestion_complete:
        print("Réingestion complète (changement de modèle d'embedding ou option --tout).")


RAPPORT_EVALUATION = Path(__file__).resolve().parents[4] / "reports" / "phase8_eval.json"


def _classes(resultat) -> tuple[tuple[str, float], ...]:
    """Documents classés (le premier extrait de chaque document fixe son rang) et leur meilleure
    similarité."""
    meilleures: dict[str, float] = {}
    for e in resultat.extraits:
        meilleures[e.id_document] = max(e.similarite, meilleures.get(e.id_document, -1.0))
    return tuple(meilleures.items())


def evaluer(sortie: Path, embedder: Embedder) -> int:
    import json

    from sga.pdp.acces.matrice import charger_matrice
    from sga.rag.evaluation import Resultat, charger_questions, rapport
    from sga.rag.fusion import Contexte
    from sga.rag.recherche import rechercher

    corpus = {d.id: d for d in charger_corpus()}
    habilitations = {c: f.habilitation for c, f in charger_matrice().familles.items()}
    questions = charger_questions()
    dsn = require_dsn("SGA_RAG_DSN")
    rapports: dict[str, object] = {}
    with psycopg.connect(dsn) as conn:
        for mode in ("hybride", "texte", "vecteur"):
            resultats = []
            for q in questions:
                contexte = Contexte(q.famille, habilitations[q.famille], q.produit)
                brut = rechercher(
                    conn, q.question, contexte, embedder, corpus, seuil=-1.0, limite=20,
                    candidats=20, mode=mode,
                )  # fmt: skip
                resultats.append(Resultat(q, _classes(brut)))
            rapports[mode] = rapport(resultats)
    sortie.parent.mkdir(parents=True, exist_ok=True)
    complet = {"modele_embedding": embedder.model, "mode_embedding": embedder.mode, **rapports}
    sortie.write_text(json.dumps(complet, ensure_ascii=False, indent=1), encoding="utf-8")
    for mode, r in rapports.items():
        m = r["mesure"]
        print(
            f"{mode:8s} seuil réglé {r['seuil_regle']:.2f} | mesure : rappel@4 "
            f"{m['rappel_a_4']:.2f}, MRR {m['mrr']:.2f}, exactitude {m['exactitude']:.2f} "
            f"({m['positives_repondues']}/{m['positives']} positives, "
            f"{m['negatives_ecartees']}/{m['negatives']} négatives écartées)"
        )
    if embedder.mode == "mock":
        print("ATTENTION : embeddings mock, ces mesures ne prouvent aucune pertinence.")
    print(f"Rapport : {sortie}")
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    connexion: Callable[[], psycopg.Connection] | None = None,
    embedder: Embedder | None = None,
) -> int:
    args = _parser().parse_args(argv)
    if args.commande == "evaluer":
        try:
            if embedder is None:
                from sga.llm.factory import build_embedder_depuis_env

                embedder = build_embedder_depuis_env()
            return evaluer(args.sortie, embedder)
        except (psycopg.Error, OSError, LlmError, SettingsError) as exc:
            print(f"Erreur : {exc}", file=sys.stderr)
            return 1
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
