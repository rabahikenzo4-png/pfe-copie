import json
from pathlib import Path

from sga.graph import seed
from sga.iam.models import ROLE_DIRECTION, ROLE_MLS, Role
from sga.pdp import DEFAULT_CATALOG, DEFAULT_POLICY
from sga.pdp.model import Access
from sga.synthetic.columns import COLUMN_NAMES

from ..pdp.helpers import ident

REALM = json.loads(
    (Path(__file__).resolve().parents[3] / "infra" / "keycloak" / "realm-sga.json").read_text(
        encoding="utf-8"
    )
)


def test_seed_cypher_commite_est_a_jour():
    actual = seed.TARGET.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert actual == seed.render_cypher()


def test_litteraux_cypher_echappes():
    assert seed.lit("Score d'attrition") == "'Score d\\'attrition'"
    assert seed.lit("a\\b") == "'a\\\\b'"
    assert seed.lit({"k": ["x", 3]}) == "{k: ['x', 3]}"
    assert "Score d\\'attrition" in seed.render_cypher()


def test_colonnes_conformes_au_catalogue_du_pdp():
    rows = seed.column_rows()
    assert [r["name"] for r in rows] == COLUMN_NAMES and len(rows) == 39
    for r in rows:
        meta = DEFAULT_CATALOG[r["name"]]
        assert (r["rank"], r["compartment"]) == (meta.rank, meta.compartment.name)


def test_projection_identique_a_la_politique_pour_les_195_couples():
    edges = {(e["role"], e["column"]): e["mode"] for e in seed.access_edges()}
    for role in Role:
        for col in COLUMN_NAMES:
            mode = DEFAULT_POLICY.mode(role, col)
            if mode is Access.DENIED:
                assert (role.value, col) not in edges
            else:
                assert edges[(role.value, col)] == mode.name
    assert not [k for k in edges if k[0] in ("Data_Engineer", "Auditeur_Interne")]


def test_roles_et_directions_conformes_au_realm_keycloak():
    users = {u["attributes"]["role"][0]: u["attributes"] for u in REALM["users"]}
    for role in Role:
        assert users[role.value]["mls"] == [ROLE_MLS[role].value]
        assert users[role.value]["direction"] == [ROLE_DIRECTION[role]]
        assert ident(role).direction == ROLE_DIRECTION[role]
    rows = {r["name"]: r for r in seed.role_rows()}
    assert rows["Data_Scientist"]["clearance_rank"] == 3
    assert rows["Data_Engineer"]["compartment"] == "TECHNIQUE"


def test_instructions_idempotentes_et_projection_regeneree():
    statements = seed.build_statements()
    assert statements[: len(seed.CONSTRAINTS)] == seed.CONSTRAINTS
    assert all("IF NOT EXISTS" in s for s in seed.CONSTRAINTS)
    assert any(s.startswith("MATCH (:Role)-[a:CAN_ACCESS]->(:Column) DELETE a") for s in statements)
    assert all(" MERGE " in s or s.startswith(("CREATE", "MATCH")) for s in statements)
