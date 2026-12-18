"""Fixtures de la couche sémantique : modèle, catalogue et matrice réels, contextes par famille."""

from datetime import UTC, datetime

import pytest

from sga.pdp.acces import Moteur, Principal, charger_matrice
from sga.policy.catalogue import charger_catalogue
from sga.semantique.contexte import Contexte, calculer_contexte
from sga.semantique.modele import ModeleSemantique, charger_modele

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
POSTES = {
    "DIR": ("DIR_RETAIL", None), "MKT": ("RESP_CRM", None), "PRD": ("CDP_EPARGNE", "epargne"),
    "DAT": ("DATA_ANALYST", None), "AUD": ("DPO", None),
}  # fmt: skip


@pytest.fixture(scope="session")
def catalogue():
    return charger_catalogue()


@pytest.fixture(scope="session")
def modele(catalogue) -> ModeleSemantique:
    return charger_modele(catalogue=catalogue)


@pytest.fixture(scope="session")
def moteur(catalogue) -> Moteur:
    return Moteur(charger_matrice(catalogue=catalogue), catalogue)


def principal(famille: str) -> Principal:
    poste, produit = POSTES[famille]
    return Principal(f"u-{famille.lower()}-01", famille, poste, produit=produit)


@pytest.fixture(scope="session")
def contexte(modele, moteur):
    """Fabrique : `contexte("DIR")` calcule le contexte visible de la famille."""
    cache: dict[str, Contexte] = {}

    def fabriquer(famille: str) -> Contexte:
        if famille not in cache:
            cache[famille] = calculer_contexte(modele, moteur, principal(famille), NOW)
        return cache[famille]

    return fabriquer
