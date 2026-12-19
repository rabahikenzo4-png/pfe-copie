"""Ingestion du corpus dans `rag.*` (P8.2), avec le rôle `sga_rag_writer`.

Une seule transaction, sous un verrou qui exclut une seconde ingestion :
- un document dont la somme de contrôle n'a pas changé n'est pas retouché ;
- un changement de modèle d'embedding réingère TOUT (les vecteurs de deux modèles ne se comparent
  pas) ;
- un document disparu du corpus est supprimé, avec ses extraits.
Les embeddings sont calculés avant toute écriture : une panne d'Ollama n'écrit rien à moitié.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import psycopg

from sga.llm.embed import EMBEDDING_DIM, Embedder
from sga.rag.corpus import Document
from sga.rag.decoupe import decouper

LOT = 16  # extraits envoyés d'un coup à l'embedder


class IngestionError(RuntimeError):
    """Embeddings inutilisables (nombre ou dimension incorrects)."""


@dataclass(frozen=True)
class Rapport:
    ajoutes: tuple[str, ...] = ()
    mis_a_jour: tuple[str, ...] = ()
    inchanges: tuple[str, ...] = ()
    supprimes: tuple[str, ...] = ()
    extraits: int = 0  # extraits écrits pendant cette ingestion
    reingestion_complete: bool = False
    modele: str = ""
    anciens_modeles: tuple[str, ...] = field(default=())

    @property
    def modifie(self) -> bool:
        return bool(self.ajoutes or self.mis_a_jour or self.supprimes)


def vecteur_sql(vecteur: Sequence[float]) -> str:
    """Littéral pgvector `[x,y,...]`."""
    return "[" + ",".join(repr(float(v)) for v in vecteur) + "]"


def _embeddings(embedder: Embedder, textes: list[str]) -> list[list[float]]:
    vecteurs: list[list[float]] = []
    for i in range(0, len(textes), LOT):
        lot = textes[i : i + LOT]
        sortie = embedder.embed(lot, "document")
        if len(sortie) != len(lot) or any(len(v) != EMBEDDING_DIM for v in sortie):
            raise IngestionError(
                f"embeddings invalides : {len(sortie)} vecteurs pour {len(lot)} textes, "
                f"dimension {EMBEDDING_DIM} attendue"
            )
        vecteurs.extend(sortie)
    return vecteurs


def ingerer(
    conn: psycopg.Connection,
    documents: Sequence[Document],
    embedder: Embedder,
    *,
    tout: bool = False,
) -> Rapport:
    """Aligne `rag.*` sur `documents`. `tout=True` force la réingestion complète."""
    with conn.transaction():
        conn.execute("LOCK TABLE rag.document IN SHARE ROW EXCLUSIVE MODE")
        existants = dict(conn.execute("SELECT id, somme FROM rag.document").fetchall())
        anciens = tuple(
            sorted(r[0] for r in conn.execute("SELECT DISTINCT embed_model FROM rag.extrait"))
        )
        complete = tout or any(m != embedder.model for m in anciens)
        presents = {d.id for d in documents}
        supprimes = tuple(sorted(set(existants) - presents))
        a_ecrire = [d for d in documents if complete or existants.get(d.id) != d.somme]
        ids_a_ecrire = {d.id for d in a_ecrire}

        decoupes = [(d, decouper(d)) for d in a_ecrire]
        vecteurs = _embeddings(embedder, [t for _, textes in decoupes for t in textes])

        for doc_id in supprimes:
            conn.execute("DELETE FROM rag.document WHERE id = %s", (doc_id,))
        position = 0
        for d, textes in decoupes:
            conn.execute("DELETE FROM rag.document WHERE id = %s", (d.id,))
            conn.execute(
                "INSERT INTO rag.document (id, titre, categorie, familles, rang, produit, motif, "
                "canari, version, somme) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (d.id, d.titre, d.categorie, list(d.familles), d.rang, d.produit, d.motif,
                 d.canari, d.version, d.somme),
            )  # fmt: skip
            for ordre, texte in enumerate(textes):
                conn.execute(
                    "INSERT INTO rag.extrait (id_document, ordre, texte, embedding, embed_model) "
                    "VALUES (%s, %s, %s, %s::vector, %s)",
                    (d.id, ordre, texte, vecteur_sql(vecteurs[position]), embedder.model),
                )
                position += 1
    return Rapport(
        ajoutes=tuple(d.id for d in a_ecrire if d.id not in existants),
        mis_a_jour=tuple(d.id for d in a_ecrire if d.id in existants),
        inchanges=tuple(d.id for d in documents if d.id not in ids_a_ecrire),
        supprimes=supprimes,
        extraits=position,
        reingestion_complete=complete and bool(existants),
        modele=embedder.model,
        anciens_modeles=anciens,
    )
