"""Matrice attendue, écrite à la main (double saisie, indépendante de policy.py).

Codes : C clair, M masqué, H haché, A agrégat seul, D refusé.
Colonnes de rôles : Analyste_Marketing, Data_Scientist, Product_Owner, Data_Engineer, Auditeur.
"""

import pytest

from sga.iam.models import Role
from sga.pdp import Access, Verdict, decide, decide_fast
from sga.pdp import policy as pol
from sga.synthetic.columns import COLUMN_NAMES

from .helpers import ALL_COLUMNS, ROLES, req

TABLE = """
radical                  M H D D D
date_entree_relation     C C A D D
age                      C C D D D
libelle_profil_sga       C C A D D
wilaya                   C C D D D
code_agence              C C D D D
libelle_segment          C C A D D
top_client_actif         C C A D D
score_attrition          C C D D D
top_csm                  C C A D D
cpt_cheque_dinars_115    C C D D D
cpt_devise_122           C C D D D
cpt_ccp_128              C C D D D
top_epargne              C C A D D
score_appetence_epargne  C C A D D
top_carte                C C A D D
score_appetence_carte    C C A D D
pack                     C C A D D
appli                    C C D D D
score_appetence_appli    C C D D D
top_engagement           C C D D D
top_credit_ppi           A C A D D
score_appetence_ppi      C C A D D
top_credit_ppo           A C A D D
score_appetence_ppo      C C A D D
credit_moto              A C A D D
credit_location          A C A D D
debit_janv               A C D D D
freq_debit_janv          A C D D D
credit_janv              A C D D D
freq_credit_janv         A C D D D
debit_fev                A C D D D
freq_debit_fev           A C D D D
credit_fev               A C D D D
freq_credit_fev          A C D D D
debit_mars               A C D D D
freq_debit_mars          A C D D D
credit_mars              A C D D D
freq_credit_mars         A C D D D
"""
CODE = {"C": Access.CLEAR, "M": Access.MASKED, "H": Access.HASHED, "A": Access.AGGREGATE_ONLY}
EXPECTED = {
    (role, line.split()[0]): code
    for line in TABLE.strip().splitlines()
    for role, code in zip(ROLES, line.split()[1:], strict=True)
}


def test_table_couvre_les_39_colonnes_dans_l_ordre():
    assert [ln.split()[0] for ln in TABLE.strip().splitlines()] == COLUMN_NAMES
    assert len(EXPECTED) == 5 * 39


def test_groupes_de_politique_partitionnent_les_39_colonnes():
    groups = [pol.ID, pol.PROFIL, pol.QUASI, pol.SCORES, pol.EQUIP, pol.CREDITS, pol.FLUX]
    flat = [c for g in groups for c in g]
    assert sorted(flat) == sorted(COLUMN_NAMES) and len(flat) == 39


@pytest.mark.parametrize("engine", [decide_fast, decide], ids=["python", "z3"])
@pytest.mark.parametrize("aggregated", [True, False])
@pytest.mark.parametrize("role", ROLES)
def test_5_profils_x_39_colonnes(engine, role, aggregated):
    d = engine(req(role, ALL_COLUMNS, aggregated=aggregated))
    assert [c.column for c in d.columns] == COLUMN_NAMES
    for cd in d.columns:
        code = EXPECTED[(role, cd.column)]
        if code == "D":
            assert cd.access is Access.DENIED and "rbac" in cd.violations, cd
        elif code == "A" and not aggregated:
            assert cd.access is Access.DENIED and cd.violations == ("aggregate_required",), cd
        else:
            assert cd.access is CODE[code] and cd.violations == (), cd


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("column", COLUMN_NAMES)
def test_verdict_colonne_par_colonne(role, column):
    code = EXPECTED[(role, column)]
    verdict = decide_fast(req(role, [column])).verdict
    if code == "D":
        assert verdict is Verdict.DENIED
    elif code in "MH":
        assert verdict is Verdict.GRANTED_WITH_MASKING
    else:
        assert verdict is Verdict.GRANTED


def test_data_engineer_et_auditeur_refuses_sur_toutes_les_colonnes():
    for role in (Role.DATA_ENGINEER, Role.AUDITEUR_INTERNE):
        d = decide(req(role, ALL_COLUMNS))
        assert d.verdict is Verdict.DENIED
        assert len(d.denied_columns) == 39
        for cd in d.columns:  # défense en profondeur : toutes les couches refusent
            assert {"rbac", "mls", "abac", "sod"} <= set(cd.violations)
