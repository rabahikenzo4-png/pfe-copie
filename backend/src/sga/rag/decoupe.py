"""Découpage d'un document en extraits (P8.2) : code pur, déterministe.

On découpe aux paragraphes (lignes vides), jamais au milieu d'une phrase tant qu'un paragraphe tient
dans la taille cible. Chaque extrait commence par le titre du document, pour que la recherche
retrouve le document même quand le passage ne nomme pas son sujet.
"""

from __future__ import annotations

import re

from sga.rag.corpus import Document

TAILLE_CIBLE = 800
_PHRASE = re.compile(r"(?<=[.!?])\s+")


def _morceaux(paragraphe: str, taille: int) -> list[str]:
    """Paragraphe trop long : coupé aux fins de phrase, puis (en dernier recours) au caractère."""
    if len(paragraphe) <= taille:
        return [paragraphe]
    sortie: list[str] = []
    courant = ""
    for phrase in _PHRASE.split(paragraphe):
        while len(phrase) > taille:  # phrase sans fin possible : coupe dure
            if courant:
                sortie.append(courant)
                courant = ""
            sortie.append(phrase[:taille])
            phrase = phrase[taille:]
        candidat = f"{courant} {phrase}".strip()
        if len(candidat) > taille:
            sortie.append(courant)
            courant = phrase
        else:
            courant = candidat
    sortie.append(courant)  # jamais vide : chaque phrase restante a au moins un caractère
    return sortie


def decouper(document: Document, taille: int = TAILLE_CIBLE) -> list[str]:
    """Extraits de `document`, dans l'ordre ; un corps non vide donne au moins un extrait."""
    if taille < 100:
        raise ValueError("taille cible trop petite (minimum 100 caractères)")
    paragraphes = [p.strip() for p in re.split(r"\n\s*\n", document.corps) if p.strip()]
    morceaux = [m for p in paragraphes for m in _morceaux(p, taille)]
    entete = f"{document.titre}\n"
    extraits: list[str] = []
    courant = ""
    for morceau in morceaux:
        if courant and len(entete) + len(courant) + 2 + len(morceau) > taille:
            extraits.append(entete + courant)
            courant = morceau
        else:
            courant = f"{courant}\n\n{morceau}" if courant else morceau
    extraits.append(entete + courant)
    return extraits
