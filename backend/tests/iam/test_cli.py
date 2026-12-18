"""Commandes `python -m sga.iam` : charger, mot-de-passe, reactiver."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from sga.auth.modele import Compte
from sga.auth.motdepasse import verifier
from sga.auth.stockage import StockageMemoire
from sga.iam import cli
from sga.pdp.acces.matrice import charger_matrice

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
YAML = (
    "version: 1\nutilisateurs:\n"
    "  - {sub: u-a-01, login: s.haddad, nom: Haddad, prenom: Sarah, poste: DPO}\n"
    "  - {sub: u-a-02, login: b.khelifi, nom: Khelifi, prenom: Bilal, poste: RSSI}\n"
)


class Journal:
    def __init__(self):
        self.entrees = []

    def __call__(self, sub, famille, evenement, payload):
        self.entrees.append((sub, famille, evenement, dict(payload)))


@pytest.fixture(scope="module")
def matrice():
    return charger_matrice()


@pytest.fixture
def fichier(tmp_path) -> Path:
    chemin = tmp_path / "utilisateurs.yaml"
    chemin.write_text(YAML, encoding="utf-8")
    return chemin


@pytest.fixture
def env(matrice):
    return {"stockage": StockageMemoire(), "audit": Journal(), "matrice": matrice, "maintenant": T0}


def lancer(args, env, **plus) -> int:
    return cli.main(args, **{**env, **plus})


# --- charger ------------------------------------------------------------
def test_charger_a_blanc_ne_touche_a_rien(fichier, env, capsys):
    assert lancer(["charger", "--fichier", str(fichier), "--a-blanc"], env) == 0
    assert "2 creer" in capsys.readouterr().out
    assert env["stockage"].comptes() == [] and env["audit"].entrees == []


def test_charger_cree_les_comptes_et_journalise(fichier, env, capsys):
    assert lancer(["charger", "--fichier", str(fichier)], env) == 0
    assert "Chargement terminé" in capsys.readouterr().out
    assert [c.login for c in env["stockage"].comptes()] == ["s.haddad", "b.khelifi"]
    ((sub, famille, evenement, payload),) = env["audit"].entrees
    assert (sub, famille, evenement) == ("systeme", "systeme", "iam_chargement")
    assert payload["creer"] == ["u-a-01", "u-a-02"] and len(payload["version_source"]) == 64


def test_charger_signale_un_compte_bloque_par_un_auditeur(fichier, env, capsys):
    lancer(["charger", "--fichier", str(fichier)], env)
    env["stockage"].revoquer("u-a-01", "incident", "u-a-02", T0, desactiver=True)
    capsys.readouterr()
    assert lancer(["charger", "--fichier", str(fichier)], env) == 0
    sortie = capsys.readouterr().out
    assert "u-a-01 reste bloqué" in sortie and "reactiver" in sortie
    assert not env["stockage"].compte("u-a-01").actif  # le chargeur ne le rouvre pas


def test_charger_refuse_un_fichier_ou_un_poste_invalide(tmp_path, env, capsys):
    casse = tmp_path / "casse.yaml"
    casse.write_text("utilisateurs: [", encoding="utf-8")
    assert lancer(["charger", "--fichier", str(casse)], env) == 1
    inconnu = tmp_path / "inconnu.yaml"
    inconnu.write_text(
        "version: 1\nutilisateurs:\n"
        "  - {sub: u-a-01, login: a.un, nom: U, prenom: A, poste: FANTOME}\n",
        encoding="utf-8",
    )
    assert lancer(["charger", "--fichier", str(inconnu)], env) == 1
    assert "poste inconnu (FANTOME)" in capsys.readouterr().err
    assert env["stockage"].comptes() == []


# --- mot-de-passe ------------------------------------------------------------
@pytest.fixture
def avec_comptes(fichier, env):
    lancer(["charger", "--fichier", str(fichier)], env)
    env["audit"].entrees.clear()
    return env


def saisies(*valeurs):
    file = iter(valeurs)
    return lambda _invite: next(file)


def test_definir_un_mot_de_passe(avec_comptes, capsys):
    env = avec_comptes
    env["stockage"].creer_session("u-a-01", b"s" * 32, T0, datetime(2027, 1, 1, tzinfo=UTC))
    saisie = saisies("un mot de passe solide", "un mot de passe solide")
    assert lancer(["mot-de-passe", "S.Haddad"], env, saisie=saisie) == 0
    compte = env["stockage"].compte("u-a-01")
    assert verifier(compte.mot_de_passe_hache, "un mot de passe solide")
    assert env["stockage"].consommer_session(b"s" * 32, T0) is None  # sessions fermées
    assert env["audit"].entrees == [("systeme", "systeme", "iam_mot_de_passe", {"sub": "u-a-01"})]
    assert "un mot de passe solide" not in capsys.readouterr().out  # jamais affiché


def test_deux_saisies_differentes_refusees(avec_comptes, capsys):
    assert (
        lancer(["mot-de-passe", "s.haddad"], avec_comptes, saisie=saisies("a" * 14, "b" * 14)) == 1
    )
    assert "diffèrent" in capsys.readouterr().err
    assert avec_comptes["stockage"].compte("u-a-01").mot_de_passe_hache is None


@pytest.mark.parametrize("faible", ["court", "aaaaaaaaaaaaaaaa", "contient s.haddad ici !"])
def test_mot_de_passe_trop_faible_refuse(avec_comptes, faible, capsys):
    assert lancer(["mot-de-passe", "s.haddad"], avec_comptes, saisie=saisies(faible, faible)) == 1
    assert avec_comptes["stockage"].compte("u-a-01").mot_de_passe_hache is None
    assert capsys.readouterr().err


def test_login_inconnu(avec_comptes, capsys):
    assert lancer(["mot-de-passe", "fantome"], avec_comptes, saisie=saisies("x")) == 1
    assert "Aucun compte" in capsys.readouterr().err


def test_depuis_stdin_une_seule_saisie(avec_comptes):
    appels = []

    def saisie(invite):
        appels.append(invite)
        return "un mot de passe solide"

    assert lancer(["mot-de-passe", "s.haddad", "--depuis-stdin"], avec_comptes, saisie=saisie) == 0
    assert len(appels) == 1  # pas de confirmation en mode non interactif


def test_lecture_sur_l_entree_standard(monkeypatch):
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO("par stdin, assez long\nsuite"))
    assert cli._depuis_stdin("invite") == "par stdin, assez long"


# --- reactiver ------------------------------------------------------------
def test_reactiver_un_compte_bloque(avec_comptes, capsys):
    env = avec_comptes
    env["stockage"].revoquer("u-a-01", "incident", "u-a-02", T0, desactiver=True)
    assert lancer(["reactiver", "s.haddad", "--motif", "faux positif"], env) == 0
    assert env["stockage"].compte("u-a-01").actif
    assert (
        env["stockage"].revoque_avant("u-a-01") is not None
    )  # ses anciens jetons restent révoqués
    assert env["audit"].entrees[-1][2:] == (
        "iam_reactivation",
        {"sub": "u-a-01", "motif": "faux positif"},
    )


def test_reactiver_un_compte_actif_ou_inconnu_echoue(avec_comptes, capsys):
    assert lancer(["reactiver", "s.haddad", "--motif", "x"], avec_comptes) == 1
    assert lancer(["reactiver", "fantome", "--motif", "x"], avec_comptes) == 1
    assert capsys.readouterr().err.count("introuvable ou déjà actif") == 2


# --- Magasins par défaut ------------------------------------------------------------
def test_sans_configuration_la_commande_echoue_proprement(monkeypatch, capsys):
    monkeypatch.delenv("SGA_AUTH_DSN", raising=False)
    assert cli.main(["reactiver", "x", "--motif", "m"]) == 1
    assert "SGA_AUTH_DSN" in capsys.readouterr().err


def test_les_magasins_par_defaut_viennent_de_la_configuration(monkeypatch, env):
    construits = {}

    class FauxStockage(StockageMemoire):
        def __init__(self, dsn):
            super().__init__()
            construits["auth"] = dsn

    class FauxAudit:
        def __init__(self, dsn):
            construits["audit"] = dsn
            self.append = env["audit"]

    monkeypatch.setenv("SGA_AUTH_DSN", "postgresql://sga_auth:Zq8_fT0wLm3-VxNc7b1Y@h/sga")
    monkeypatch.setenv(
        "SGA_AUDIT_WRITER_DSN", "postgresql://sga_audit_writer:Zq8_fT0wLm3-VxNc7b1Y@h/sga"
    )
    monkeypatch.setattr("sga.auth.stockage_pg.StockagePg", FauxStockage)
    monkeypatch.setattr("sga.audit.store.PgAuditStore", FauxAudit)
    assert cli.main(["reactiver", "x", "--motif", "m"], maintenant=T0) == 1  # compte inconnu
    assert set(construits) == {"auth", "audit"}


def test_un_compte_n_est_pas_modifie_par_la_commande_de_chargement_a_blanc(env, fichier):
    env["stockage"].creer_compte(Compte("u-a-01", "s.haddad", "H", "S", "DPO", "AUD"), T0)
    lancer(["charger", "--fichier", str(fichier), "--a-blanc"], env)
    assert env["stockage"].compte("u-a-01").nom == "H"
