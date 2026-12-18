"""Fixtures du PDP par famille : catalogue et matrice réels, moteur, fabriques de demandes."""

from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from sga.pdp.acces import Demande, Moteur, Principal, charger_matrice, construire
from sga.pdp.acces.matrice import MATRICE_PATH
from sga.policy.catalogue import charger_catalogue

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
FAMILLES = ("DIR", "MKT", "PRD", "DAT", "AUD")
POSTES = {
    "DIR": ("DIR_RETAIL", None), "MKT": ("RESP_CRM", None), "PRD": ("CDP_EPARGNE", "epargne"),
    "DAT": ("DATA_ANALYST", None), "AUD": ("DPO", None),
}  # fmt: skip


@pytest.fixture(scope="session")
def catalogue():
    return charger_catalogue()


@pytest.fixture(scope="session")
def matrice(catalogue):
    return charger_matrice(catalogue=catalogue)


@pytest.fixture(scope="session")
def moteur(matrice, catalogue):
    return Moteur(matrice, catalogue)


@pytest.fixture(scope="session")
def brut() -> dict:
    """Contenu YAML brut de la matrice réelle (à copier avant de le modifier)."""
    return yaml.safe_load(Path(MATRICE_PATH).read_text(encoding="utf-8"))


@pytest.fixture
def variante(brut):
    """Fabrique de matrices modifiées, SANS vérification (pour fabriquer des matrices invalides)."""

    def fabriquer(modif):
        data = deepcopy(brut)
        modif(data)
        return construire(data)

    return fabriquer


def principal(famille: str, produit: str | None = ..., **kw) -> Principal:
    poste, produit_poste = POSTES[famille]
    return Principal(
        sub=kw.pop("sub", f"u-{famille.lower()}-01"),
        famille=famille,
        poste=poste,
        produit=produit_poste if produit is ... else produit,
        **kw,
    )


def demande(famille: str, colonnes, *, produit=..., fin=None, **kw) -> Demande:
    """Demande agrégée valide par défaut ; chaque test ne change que ce qu'il veut tester."""
    base = {"agrege": True, "maintenant": NOW, "inference_ok": True, "taille_groupe": 40}
    base.update(kw)
    return Demande(
        principal=principal(famille, produit, valid_until=fin), colonnes=tuple(colonnes), **base
    )
