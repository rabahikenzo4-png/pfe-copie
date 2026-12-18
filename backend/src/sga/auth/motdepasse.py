"""Mots de passe : argon2id, robustesse minimale, vérification à temps uniforme (rapport 10.4)."""

from __future__ import annotations

from functools import cache

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

MIN_LONGUEUR = 12
MAX_LONGUEUR = 256  # borne la charge d'une requête de connexion
MIN_CARACTERES_DISTINCTS = 5

# Paramètres par défaut de la bibliothèque (profil RFC 9106 à mémoire réduite), variante argon2id.
_HASHER = PasswordHasher(type=Type.ID)


class MotDePasseFaible(ValueError):
    """Le mot de passe ne respecte pas la robustesse minimale."""


def valider_robustesse(mot_de_passe: str, login: str = "") -> None:
    if not MIN_LONGUEUR <= len(mot_de_passe) <= MAX_LONGUEUR:
        raise MotDePasseFaible(f"entre {MIN_LONGUEUR} et {MAX_LONGUEUR} caractères exigés")
    if len(set(mot_de_passe)) < MIN_CARACTERES_DISTINCTS:
        raise MotDePasseFaible("trop répétitif")
    if login and login.lower() in mot_de_passe.lower():
        raise MotDePasseFaible("ne doit pas contenir l'identifiant")


def hacher(mot_de_passe: str) -> str:
    return _HASHER.hash(mot_de_passe)


def verifier(hache: str, mot_de_passe: str) -> bool:
    """Faux si le mot de passe ne correspond pas ou si le haché est illisible."""
    try:
        return _HASHER.verify(hache, mot_de_passe)
    except (VerificationError, InvalidHashError):
        return False


@cache
def faux_hache() -> str:
    """Haché d'un secret jeté : un login inconnu coûte le même temps qu'un mot de passe faux."""
    return hacher("\x00 secret jete, jamais comparé à un vrai mot de passe \x00")


def verifier_a_temps_uniforme(hache: str | None, mot_de_passe: str) -> bool:
    """Toujours un calcul argon2 complet ; un compte sans mot de passe ne réussit jamais."""
    ok = verifier(hache or faux_hache(), mot_de_passe)
    return ok and hache is not None
