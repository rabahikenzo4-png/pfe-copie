"""Provisionnement (doublures) : création, mutation, départ, expiration, révocation en cascade."""

from datetime import UTC, datetime, timedelta

import pytest

from sga.iam.hr_rules import validate
from sga.iam.midpoint import MidpointUser
from sga.iam.models import DIRECTION_AUDIT, DIRECTION_RETAIL
from sga.iam.provisioning import Provisioner, ProvisioningError

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


class FakeMidpoint:
    def __init__(self):
        self.users_: dict[str, MidpointUser] = {}

    def find_user(self, username):
        return self.users_.get(username)

    def users(self):
        return list(self.users_.values())

    def create_user(self, username, first_name, last_name, role, direction, valid_to):
        self.users_[username] = MidpointUser(
            "oid-" + username, username, first_name, last_name, role, direction, "enabled", valid_to
        )  # fmt: skip
        return "oid-" + username

    def _replace(self, oid, **changes):
        user = next(u for u in self.users_.values() if u.oid == oid)
        self.users_[user.name] = MidpointUser(**{**user.__dict__, **changes})

    def reassign(self, oid, role, direction):
        self._replace(oid, role=role, direction=direction)

    def set_activation(self, oid, status, valid_to):
        self._replace(oid, admin_status=status, valid_to=valid_to)


class FakeKeycloak:
    def __init__(self):
        self.users: dict[str, dict] = {}
        self.logouts: list[str] = []

    def upsert_user(self, username, first_name, last_name, attributes, enabled):
        previous = self.users.get(username)
        before = dict(previous) if previous else None
        self.users[username] = {"id": "kc-" + username, "enabled": enabled,
                                "attributes": {k: [v] for k, v in attributes.items()}}  # fmt: skip
        return "kc-" + username, before

    @staticmethod
    def attributes_of(user):
        return {k: v[0] for k, v in user["attributes"].items()}

    def logout(self, user_id):
        self.logouts.append(user_id)


class FakeGraph:
    def __init__(self):
        self.calls = []

    def apply(self, sub, username, role, direction, valid_until, active, revoked_before):
        self.calls.append((sub, role, direction, valid_until, active, revoked_before))


def setup(now=NOW):
    mp, kc, graph = FakeMidpoint(), FakeKeycloak(), FakeGraph()
    clock = {"now": now}
    return Provisioner(mp, kc, graph, lambda: clock["now"]), mp, kc, graph, clock


def hire_cdd():
    raw = {"action": "hire", "first_name": "Nazim", "last_name": "Benali",
           "role": "Analyste_Marketing", "contract": "CDD", "duration_months": 6}  # fmt: skip
    return validate(raw, NOW)


def test_embauche_cdd_cree_dans_midpoint_keycloak_et_neo4j_sans_revocation():
    prov, mp, kc, graph, _ = setup()
    result = prov.apply(hire_cdd())
    assert result.created and not result.revoked and result.enabled
    assert mp.users_["nazim.benali"].valid_to == datetime(2027, 5, 28, 12, 0, tzinfo=UTC)
    attrs = FakeKeycloak.attributes_of(kc.users["nazim.benali"])
    assert attrs == {
        "role": "Analyste_Marketing", "direction": DIRECTION_RETAIL,
        "mls": "Confidentiel-Métier", "valid_until": "2027-05-28T12:00:00Z",
    }  # fmt: skip
    assert kc.logouts == [] and graph.calls[0][-1] is None
    assert {"midpoint_write", "midpoint_read", "keycloak", "graph", "total"} <= set(result.timings)


def test_embauche_cdi_sans_valid_until():
    prov, _, kc, _, _ = setup()
    plan = validate({"action": "hire", "first_name": "A", "last_name": "B",
                     "role": "Data_Engineer", "contract": "CDI"}, NOW)  # fmt: skip
    result = prov.apply(plan)
    assert result.valid_until is None
    assert "valid_until" not in FakeKeycloak.attributes_of(kc.users["a.b"])


def test_embauche_d_un_utilisateur_existant_refusee():
    prov, *_ = setup()
    prov.apply(hire_cdd())
    with pytest.raises(ProvisioningError) as exc:
        prov.apply(hire_cdd())
    assert exc.value.code == "utilisateur_existant"


def test_mutation_retail_vers_audit_revoque_en_cascade():
    prov, _, kc, graph, _ = setup()
    prov.apply(validate({"action": "hire", "first_name": "Sarah", "last_name": "Amrani",
                         "role": "Analyste_Marketing", "contract": "CDI"}, NOW))  # fmt: skip
    mutation = validate({"action": "mutate", "first_name": "Sarah", "last_name": "Amrani",
                         "direction": DIRECTION_AUDIT}, NOW)  # fmt: skip
    result = prov.apply(mutation)
    attrs = FakeKeycloak.attributes_of(kc.users["sarah.amrani"])
    assert (attrs["role"], attrs["direction"]) == ("Auditeur_Interne", DIRECTION_AUDIT)
    assert result.revoked and not result.created and kc.logouts == ["kc-sarah.amrani"]
    assert graph.calls[-1][-1] == int(NOW.timestamp()) + 1  # jetons émis avant : invalidés


def test_mutation_identique_ne_revoque_pas():
    prov, _, kc, _, _ = setup()
    prov.apply(hire_cdd())
    same = validate({"action": "mutate", "first_name": "Nazim", "last_name": "Benali",
                     "role": "Analyste_Marketing"}, NOW)  # fmt: skip
    assert not prov.apply(same).revoked and kc.logouts == []


def test_depart_desactive_et_revoque():
    prov, mp, kc, graph, _ = setup()
    prov.apply(hire_cdd())
    result = prov.apply(validate({"action": "terminate", "first_name": "Nazim",
                                  "last_name": "Benali"}, NOW))  # fmt: skip
    assert not result.enabled and result.revoked
    assert mp.users_["nazim.benali"].admin_status == "disabled"
    assert kc.users["nazim.benali"]["enabled"] is False and kc.logouts == ["kc-nazim.benali"]
    assert graph.calls[-1][4] is False


def test_depart_ou_mutation_d_un_inconnu_refuse():
    prov, *_ = setup()
    for raw in ({"action": "terminate"}, {"action": "mutate", "role": "Data_Engineer"}):
        plan = validate({**raw, "first_name": "Z", "last_name": "Z"}, NOW)
        with pytest.raises(ProvisioningError) as exc:
            prov.apply(plan)
        assert exc.value.code == "utilisateur_inconnu"
    with pytest.raises(ProvisioningError, match="utilisateur_inconnu"):
        prov.sync("personne")


def test_fin_de_cdd_reconciliation_desactive_et_revoque_une_seule_fois():
    prov, _, kc, graph, clock = setup()
    prov.apply(hire_cdd())
    prov.apply(validate({"action": "hire", "first_name": "Long", "last_name": "Terme",
                         "role": "Data_Scientist", "contract": "CDI"}, NOW))  # fmt: skip
    assert prov.reconcile_expired() == []  # rien n'a expiré
    clock["now"] = datetime(2027, 5, 28, 12, 0, 1, tzinfo=UTC)  # CDD de Nazim terminé
    (result,) = prov.reconcile_expired()
    assert result.username == "nazim.benali" and not result.enabled and result.revoked
    assert kc.users["nazim.benali"]["enabled"] is False and kc.logouts == ["kc-nazim.benali"]
    (again,) = prov.reconcile_expired()
    assert not again.revoked and kc.logouts == ["kc-nazim.benali"]  # déjà désactivé
    assert kc.users["long.terme"]["enabled"] is True and graph.calls


def test_synchronisation_d_un_utilisateur_sans_role_le_desactive_sans_ecrire_dans_neo4j():
    prov, mp, kc, graph, _ = setup()
    mp.users_["x.y"] = MidpointUser("o", "x.y", "X", "Y", None, None, "enabled", None)
    result = prov.sync("x.y")
    assert not result.enabled and kc.users["x.y"]["attributes"] == {} and graph.calls == []


def test_fin_de_validite_a_l_instant_exact_est_expiree():
    prov, mp, *_ = setup()
    prov.apply(hire_cdd())
    end = mp.users_["nazim.benali"].valid_to
    prov.clock = lambda: end - timedelta(seconds=1)
    assert prov.sync("nazim.benali").enabled
    prov.clock = lambda: end
    assert not prov.sync("nazim.benali").enabled
