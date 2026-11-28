"""Portée de visibilité documentaire du PDP (RAG, niveau 1) : exhaustif sur les 5 profils."""

from dataclasses import replace
from datetime import timedelta

import pytest

from sga.iam.models import Role
from sga.pdp import DEFAULT_POLICY, Compartment, DocScope, document_scope

from .helpers import NOW, ROLES, ident

EXPECTED = {  # (compartiment, rang max) : cahier section 6 et ADR 0006
    Role.ANALYSTE_MARKETING: (Compartment.METIER, 2),
    Role.DATA_SCIENTIST: (Compartment.METIER, 3),
    Role.PRODUCT_OWNER: (Compartment.METIER, 2),
    Role.DATA_ENGINEER: (Compartment.TECHNIQUE, 3),
    Role.AUDITEUR_INTERNE: (Compartment.AUDIT, 3),
}


@pytest.mark.parametrize("role", ROLES)
def test_portee_de_chaque_profil(role):
    assert document_scope(ident(role), NOW) == DocScope(*EXPECTED[role])


@pytest.mark.parametrize("role", ROLES)
def test_visibilite_exhaustive_compartiment_x_rang(role):
    scope = document_scope(ident(role), NOW)
    compartment, max_rank = EXPECTED[role]
    for c in Compartment:
        for rank in (1, 2, 3):
            assert scope.sees(c, rank) == (c == compartment and rank <= max_rank), (c, rank)


def test_expiration_ucon_bornes_incluses():
    assert document_scope(ident(Role.DATA_SCIENTIST, valid_until=NOW), NOW) is not None
    expired = ident(Role.DATA_SCIENTIST, valid_until=NOW - timedelta(microseconds=1))
    assert document_scope(expired, NOW) is None
    assert document_scope(ident(Role.DATA_SCIENTIST, valid_until=NOW + timedelta(days=1)), NOW)


def test_direction_non_autorisee_abac():
    assert document_scope(ident(Role.ANALYSTE_MARKETING, direction="Autre direction"), NOW) is None
    # Compartiment sans direction exigée : la direction n'intervient pas.
    assert document_scope(ident(Role.DATA_ENGINEER, direction="Autre direction"), NOW)


def test_separation_des_taches():
    sod = frozenset({(Role.DATA_ENGINEER, Compartment.TECHNIQUE)})
    policy = replace(DEFAULT_POLICY, sod_forbidden=sod)
    assert document_scope(ident(Role.DATA_ENGINEER), NOW, policy) is None
    assert document_scope(ident(Role.AUDITEUR_INTERNE), NOW, policy) is not None


def test_dates_sans_fuseau_refusees():
    naive = NOW.replace(tzinfo=None)
    with pytest.raises(ValueError, match="now"):
        document_scope(ident(Role.DATA_SCIENTIST), naive)
    with pytest.raises(ValueError, match="valid_until"):
        document_scope(ident(Role.DATA_SCIENTIST, valid_until=naive), NOW)
