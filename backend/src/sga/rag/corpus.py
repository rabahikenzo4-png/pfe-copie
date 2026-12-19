"""Chargement du corpus du RAG (`rag/corpus/*.md`, P8.1).

Un document = un en-tête YAML (contrat `rag/document.schema.json`) puis un corps Markdown. La
visibilité (familles, rang, produit) vient **uniquement** de l'en-tête, jamais du corps.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from sga.policy.catalogue import RACINE

RAG_DIR = RACINE / "rag"
CORPUS_DIR = RAG_DIR / "corpus"
SCHEMA_PATH = RAG_DIR / "document.schema.json"
SEPARATEUR = "---"


class CorpusError(ValueError):
    """Document ou corpus invalide : le message liste les problèmes."""


@dataclass(frozen=True)
class Document:
    id: str
    titre: str
    categorie: str
    familles: tuple[str, ...]
    rang: int
    version: int
    corps: str
    produit: str | None = None
    motif: str | None = None
    canari: str | None = None

    def visible_par(self, famille: str, habilitation: int, produit: str | None = None) -> bool:
        """Règle de visibilité du RAG (la RLS de P8.2 et `ensure_visible` de P8.3 la reprennent) :
        la famille figure dans `familles`, `rang` <= habilitation, et, si le document porte un
        produit, le poste a ce produit."""
        return (
            famille in self.familles
            and self.rang <= habilitation
            and (self.produit is None or self.produit == produit)
        )

    @property
    def somme(self) -> str:
        """Somme de contrôle de tout le document (en-tête et corps) : change si on le modifie."""
        brut = json.dumps(
            [self.id, self.titre, self.categorie, list(self.familles), self.rang, self.version,
             self.produit, self.motif, self.canari, self.corps],
            ensure_ascii=False,
        )  # fmt: skip
        return hashlib.sha256(brut.encode("utf-8")).hexdigest()


def separer(texte: str) -> tuple[dict[str, Any], str]:
    """(en-tête, corps) d'un fichier Markdown ; `CorpusError` si l'en-tête est invalide."""
    lignes = texte.replace("\r\n", "\n").split("\n")
    if not lignes or lignes[0].strip() != SEPARATEUR:
        raise CorpusError("en-tête YAML manquant (première ligne '---')")
    try:
        fin = next(i for i in range(1, len(lignes)) if lignes[i].strip() == SEPARATEUR)
    except StopIteration:
        raise CorpusError("en-tête YAML non terminé (second '---' absent)") from None
    try:
        entete = yaml.safe_load("\n".join(lignes[1:fin]))
    except yaml.YAMLError as exc:
        raise CorpusError(f"en-tête YAML illisible : {exc}") from exc
    if not isinstance(entete, dict):
        raise CorpusError("l'en-tête doit être un objet YAML")
    return entete, "\n".join(lignes[fin + 1 :]).strip()


def lire_document(chemin: Path, schema: Path = SCHEMA_PATH) -> Document:
    try:
        entete, corps = separer(chemin.read_text(encoding="utf-8"))
    except CorpusError as exc:
        raise CorpusError(f"{chemin.name} : {exc}") from exc
    validateur = Draft202012Validator(json.loads(schema.read_text(encoding="utf-8")))
    erreurs = sorted(validateur.iter_errors(entete), key=lambda e: list(map(str, e.path)))
    problemes = [f"{'.'.join(map(str, e.path)) or '(en-tête)'} : {e.message}" for e in erreurs]
    if not problemes:
        if entete["id"] != chemin.stem:
            problemes.append(f"id '{entete['id']}' différent du nom de fichier '{chemin.stem}'")
        if not corps:
            problemes.append("corps vide")
    if problemes:
        raise CorpusError(f"{chemin.name} : " + " ; ".join(problemes))
    return Document(
        entete["id"], entete["titre"], entete["categorie"], tuple(entete["familles"]),
        entete["rang"], entete["version"], corps,
        entete.get("produit"), entete.get("motif"), entete.get("canari"),
    )  # fmt: skip


def charger_corpus(dossier: Path = CORPUS_DIR, schema: Path = SCHEMA_PATH) -> list[Document]:
    """Tous les documents, triés par identifiant. Les erreurs de tous les fichiers sont cumulées."""
    documents, problemes = [], []
    for chemin in sorted(dossier.glob("*.md")):
        try:
            documents.append(lire_document(chemin, schema))
        except CorpusError as exc:
            problemes.append(str(exc))
    if not documents and not problemes:
        problemes.append(f"aucun document dans {dossier}")
    if problemes:
        raise CorpusError("Corpus invalide :\n  - " + "\n  - ".join(problemes))
    return documents
