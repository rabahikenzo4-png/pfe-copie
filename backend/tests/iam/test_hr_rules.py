"""Validation déterministe des instructions RH : 100 % des branches (ADR 0011)."""

from datetime import UTC, datetime

import pytest

from sga.iam.hr_rules import (
    MAX_NAME,
    HrRejected,
    add_months,
    slug,
    username_of,
    validate,
)
from sga.iam.models import DIRECTION_AUDIT, DIRECTION_DSI, DIRECTION_RETAIL, Role

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


def hire(**over):
    raw = {"action": "hire", "first_name": "Nazim", "last_name": "Benali",
           "role": "Analyste_Marketing", "contract": "CDD", "duration_months": 6}  # fmt: skip
    raw.update(over)
    return {k: v for k, v in raw.items() if v is not None}


def rejected(raw, now=NOW):
    with pytest.raises(HrRejected) as exc:
        validate(raw, now)
    return exc.value.code


def test_embauche_cdd_6_mois_nazim():
    plan = validate(hire(), NOW)
    assert (plan.action, plan.username, plan.contract) == ("hire", "nazim.benali", "CDD")
    assert plan.role is Role.ANALYSTE_MARKETING and plan.direction == DIRECTION_RETAIL
    assert plan.mls == "Confidentiel-Métier"
    assert plan.valid_until == datetime(2027, 5, 28, 12, 0, tzinfo=UTC)


def test_embauche_cdi_sans_expiration_et_direction_coherente_explicite():
    plan = validate(hire(contract="CDI", duration_months=None, direction=DIRECTION_RETAIL), NOW)
    assert plan.valid_until is None and plan.contract == "CDI"


@pytest.mark.parametrize("months", [1, 24])
def test_bornes_de_duree_acceptees(months):
    assert validate(hire(duration_months=months), NOW).valid_until is not None


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        (hire(duration_months=0), "duree_hors_bornes"),
        (hire(duration_months=25), "duree_hors_bornes"),
        (hire(duration_months=-3), "duree_hors_bornes"),
        (hire(duration_months="6"), "duree_invalide"),
        (hire(duration_months=True), "duree_invalide"),
        (hire(duration_months=1.5), "duree_invalide"),
        (hire(duration_months=None), "duree_requise"),
        (hire(contract="CDI"), "duree_inattendue"),
        (hire(contract="Stage"), "contrat_invalide"),
        (hire(contract=None), "contrat_invalide"),
        (hire(role="Administrateur"), "role_inconnu"),
        (hire(role=None), "role_requis"),
        (hire(role=None, direction=DIRECTION_RETAIL), "role_requis"),
        (hire(direction="Direction inventée"), "direction_inconnue"),
        (hire(direction=DIRECTION_AUDIT), "role_direction_incoherents"),
        (hire(action="promote"), "action_inconnue"),
        (hire(action=None), "action_inconnue"),
        (hire(first_name=""), "nom_invalide"),
        (hire(first_name="   "), "nom_invalide"),
        (hire(first_name=None), "nom_invalide"),
        (hire(first_name=42), "nom_invalide"),
        (hire(last_name="Benali; DROP TABLE"), "nom_invalide"),
        (hire(last_name="X" * (MAX_NAME + 1)), "nom_invalide"),
        (hire(last_name="1234"), "nom_invalide"),
        (hire(last_name="'--'"), "nom_invalide"),
    ],
)
def test_instructions_invalides_refusees(raw, code):
    assert rejected(raw) == code


def test_mutation_sarah_retail_vers_audit_role_deduit_de_la_direction():
    raw = {"action": "mutate", "first_name": "Sarah", "last_name": "Amrani",
           "direction": DIRECTION_AUDIT}  # fmt: skip
    plan = validate(raw, NOW)
    assert plan.username == "sarah.amrani" and plan.role is Role.AUDITEUR_INTERNE
    assert plan.direction == DIRECTION_AUDIT and plan.mls == "Audit-Global"
    assert plan.valid_until is None and plan.contract is None


def test_mutation_vers_la_dsi_et_role_explicite():
    dsi = validate({"action": "mutate", "first_name": "A", "last_name": "B",
                    "direction": DIRECTION_DSI}, NOW)  # fmt: skip
    assert dsi.role is Role.DATA_ENGINEER
    ds = validate({"action": "mutate", "first_name": "A", "last_name": "B",
                   "role": "Data_Scientist"}, NOW)  # fmt: skip
    assert ds.direction == DIRECTION_RETAIL


def test_mutation_vers_retail_exige_un_role():
    raw = {"action": "mutate", "first_name": "A", "last_name": "B", "direction": DIRECTION_RETAIL}
    assert rejected(raw) == "role_requis"
    assert rejected({**raw, "contract": "CDD"}) == "role_requis"  # le rôle est vérifié d'abord


def test_mutation_ne_change_pas_le_contrat():
    raw = {"action": "mutate", "first_name": "A", "last_name": "B", "role": "Data_Engineer"}
    assert rejected({**raw, "duration_months": 3}) == "champs_inattendus"
    assert rejected({**raw, "contract": "CDI"}) == "champs_inattendus"


def test_depart_date_d_effet_immediate_et_aucun_autre_champ():
    plan = validate({"action": "terminate", "first_name": "Sarah", "last_name": "Amrani"}, NOW)
    assert plan.valid_until == NOW and plan.role is None and plan.direction is None
    base = {"action": "terminate", "first_name": "A", "last_name": "B"}
    for extra in ({"role": "Data_Engineer"}, {"direction": DIRECTION_DSI},
                  {"duration_months": 3}, {"contract": "CDD"}):  # fmt: skip
        assert rejected({**base, **extra}) == "champs_inattendus"


def test_date_sans_fuseau_refusee():
    with pytest.raises(ValueError, match="now"):
        validate(hire(), NOW.replace(tzinfo=None))


def test_noms_accentues_et_composes():
    plan = validate(hire(first_name="Élodie-Anne", last_name="O'Brien de Cœur"), NOW)
    assert plan.username == "elodie-anne.o-brien-de-cur"
    assert slug("  Éé  ") == "e" + "e" and username_of("Jean", "Dupont") == "jean.dupont"


def test_ajout_de_mois_fin_de_mois_et_changement_d_annee():
    assert add_months(datetime(2026, 1, 31, tzinfo=UTC), 1) == datetime(2026, 2, 28, tzinfo=UTC)
    assert add_months(datetime(2028, 1, 31, tzinfo=UTC), 1) == datetime(2028, 2, 29, tzinfo=UTC)
    assert add_months(datetime(2026, 11, 30, tzinfo=UTC), 3) == datetime(2027, 2, 28, tzinfo=UTC)
    assert add_months(datetime(2026, 12, 15, tzinfo=UTC), 24) == datetime(2028, 12, 15, tzinfo=UTC)
    assert add_months(datetime(2026, 5, 31, tzinfo=UTC), 1) == datetime(2026, 6, 30, tzinfo=UTC)
