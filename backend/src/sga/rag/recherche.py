"""Recherche hybride dans `rag.*` (P8.3), avec le rôle lecteur `sga_rag_reader`.

Deux recherches de 20 extraits chacune : plein texte (`tsvector` français, mots de la question
reliés par OU, classés par `ts_rank`) et similarité (`embedding <=> question`). Fusion par rang
réciproque, seuil de similarité, 4 extraits au plus. La RLS de PostgreSQL ne montre que ce que le
contexte (famille, habilitation, produit : `set_config` local à la transaction) autorise ; puis
`ensure_visible` revérifie en Python. Contexte absent ou inconnu = aucun extrait (échec fermé).
Aucun LLM : la réponse documentaire cite les extraits.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

import psycopg

from sga.llm.embed import Embedder
from sga.rag.corpus import Document
from sga.rag.fusion import (
    CANDIDATS,
    LIMITE,
    SEUIL_DEFAUT,
    Contexte,
    Extrait,
    appliquer_seuil,
    ensure_visible,
    fusionner,
    verifier_modele,
)
from sga.rag.ingestion import vecteur_sql

_COLONNES = (
    "e.id, e.id_document, e.ordre, e.texte, e.embed_model, "
    "1 - (e.embedding <=> %(v)s::vector) AS similarite"
)
_REQUETE = "replace(plainto_tsquery('french', %(q)s)::text, ' & ', ' | ')::tsquery"
SQL_PLEIN_TEXTE = (
    f"SELECT {_COLONNES} FROM rag.extrait e WHERE e.embed_model = %(m)s "
    f"AND e.tsv @@ {_REQUETE} ORDER BY ts_rank(e.tsv, {_REQUETE}) DESC, e.id LIMIT %(n)s"
)
SQL_VECTORIEL = (
    f"SELECT {_COLONNES} FROM rag.extrait e WHERE e.embed_model = %(m)s "
    "ORDER BY e.embedding <=> %(v)s::vector, e.id LIMIT %(n)s"
)


@dataclass(frozen=True)
class Resultat:
    extraits: tuple[Extrait, ...]
    pertinent: bool  # False : « aucun document pertinent » (rien de visible, ou sous le seuil)
    candidats: int  # extraits distincts examinés avant le seuil


def _extraits(lignes) -> list[Extrait]:
    return [Extrait(i, d, o, t, m, float(s)) for i, d, o, t, m, s in lignes]


def rechercher(
    conn: psycopg.Connection,
    question: str,
    contexte: Contexte,
    embedder: Embedder,
    corpus: Mapping[str, Document],
    *,
    seuil: float = SEUIL_DEFAUT,
    limite: int = LIMITE,
    candidats: int = CANDIDATS,
    mode: Literal["hybride", "texte", "vecteur"] = "hybride",
) -> Resultat:
    """`conn` : connexion du rôle `sga_rag_reader` (DSN `settings.rag_dsn`). Lève `RechercheError`
    (`ExtraitNonVisible`, `ModeleIncompatible`) si un résultat est inutilisable."""
    if not question.strip():
        return Resultat((), False, 0)
    vecteur = vecteur_sql(embedder.embed([question], "query")[0])  # avant toute transaction
    params = {"q": question, "v": vecteur, "m": embedder.model, "n": candidats}
    with conn.transaction():
        for nom, valeur in (
            ("sga.famille", contexte.famille),
            ("sga.habilitation", str(contexte.habilitation)),
            ("sga.produit", contexte.produit or ""),
        ):
            conn.execute("SELECT set_config(%s, %s, true)", (nom, valeur))
        # `mode` isole une des deux recherches : sert à l'évaluation (P8.6), jamais à la production.
        texte, similaires = [], []
        if mode != "vecteur":
            texte = _extraits(conn.execute(SQL_PLEIN_TEXTE, params).fetchall())
        if mode != "texte":
            similaires = _extraits(conn.execute(SQL_VECTORIEL, params).fetchall())
    fusion = fusionner(texte, similaires, limite=len(texte) + len(similaires) or 1)
    verifier_modele(fusion, embedder.model)
    ensure_visible(fusion, corpus, contexte)
    gardes = appliquer_seuil(fusion, seuil)[:limite]
    return Resultat(tuple(gardes), bool(gardes), len(fusion))
