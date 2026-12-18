"""D3 : l'application refuse de démarrer sans secrets valides ; aucune valeur par défaut."""

import pytest
from fastapi.testclient import TestClient

from sga import settings as s
from sga.settings import SettingsError, generate_env, load_settings, render_env, require_secret


def valid_env() -> dict[str, str]:
    return generate_env()


def test_un_env_genere_est_accepte():
    for _ in range(50):
        loaded = load_settings(generate_env())
        assert len(loaded.pseudo_hmac_key) >= s.MIN_HMAC_KEY_LENGTH
        assert set(generate_env()) >= {"POSTGRES_PASSWORD", "SGA_NEO4J_PASSWORD"}


def test_variables_absentes_toutes_signalees():
    with pytest.raises(SettingsError) as exc:
        load_settings({})
    text = str(exc.value)
    for var in ("SGA_APP_READER_DSN", "SGA_AUDIT_WRITER_DSN", "SGA_INFERENCE_DSN", "SGA_RAG_DSN",
                "SGA_NEO4J_PASSWORD", "SGA_PSEUDO_HMAC_KEY"):
        assert var in text


@pytest.mark.parametrize("bad", ["change-me", "Change-me-1", "dev-salt", "<généré>", "court",
                                 "change-me-too-and-long-enough-1234", "test-salt"])
def test_gabarits_et_secrets_courts_refuses(bad):
    env = valid_env() | {"SGA_NEO4J_PASSWORD": bad}
    with pytest.raises(SettingsError, match="SGA_NEO4J_PASSWORD"):
        load_settings(env)


def test_dsn_avec_mot_de_passe_de_gabarit_refuse_sans_afficher_la_valeur():
    env = valid_env() | {"SGA_APP_READER_DSN": "postgresql://sga_app_reader:change-me@h:5432/sga"}
    with pytest.raises(SettingsError) as exc:
        load_settings(env)
    assert "SGA_APP_READER_DSN" in str(exc.value) and "change-me" not in str(exc.value)


@pytest.mark.parametrize("dsn", ["postgresql://sga_app_reader@h/sga", "http://[::1"])
def test_dsn_sans_mot_de_passe_ou_illisible_refuse(dsn):
    with pytest.raises(SettingsError, match="DSN sans mot de passe"):
        load_settings(valid_env() | {"SGA_APP_READER_DSN": dsn})


def test_cle_hmac_trop_courte_ou_caracteres_interdits():
    with pytest.raises(SettingsError, match="SGA_PSEUDO_HMAC_KEY"):
        load_settings(valid_env() | {"SGA_PSEUDO_HMAC_KEY": "a" * 31})
    with pytest.raises(SettingsError, match="caractères autorisés"):
        load_settings(valid_env() | {"SGA_PSEUDO_HMAC_KEY": "Ab1" * 8 + "'; DROP TABLE x; --Zk9"})


def test_plus_aucun_secret_keycloak_ni_midpoint():
    names = " ".join(generate_env())
    for fragment in ("MIDPOINT", "KEYCLOAK", "_KC_", "HR_CLIENT", "PROVISIONING"):
        assert fragment not in names


def test_require_secret():
    good = "Zq8_fT0wLm3-VxNc7b1Y"
    assert require_secret("A_SECRET", {"A_SECRET": good}) == good
    with pytest.raises(SettingsError, match="A_SECRET est absent"):
        require_secret("A_SECRET", {})
    with pytest.raises(SettingsError, match="gabarit"):
        require_secret("A_SECRET", {"A_SECRET": "change-me-prov"})


def test_require_secret_lit_l_environnement(monkeypatch):
    monkeypatch.setenv("SGA_NEO4J_PASSWORD", "Zq8_fT0wLm3-VxNc7b1Y")
    assert require_secret("SGA_NEO4J_PASSWORD") == "Zq8_fT0wLm3-VxNc7b1Y"


def test_get_settings_lit_l_environnement_et_est_mis_en_cache(monkeypatch):
    s.get_settings.cache_clear()
    for var, value in generate_env().items():
        monkeypatch.setenv(var, value)
    assert s.get_settings() is s.get_settings()
    s.get_settings.cache_clear()


def test_l_api_refuse_de_demarrer_sans_secrets(monkeypatch):
    from sga.main import app

    s.get_settings.cache_clear()
    for var in ("SGA_APP_READER_DSN", "SGA_PSEUDO_HMAC_KEY", "SGA_NEO4J_PASSWORD"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(SettingsError), TestClient(app):
        pass
    s.get_settings.cache_clear()


def test_l_api_demarre_avec_des_secrets_valides(monkeypatch):
    from sga.main import app

    s.get_settings.cache_clear()
    for var, value in generate_env().items():
        monkeypatch.setenv(var, value)
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
    s.get_settings.cache_clear()


def test_init_ecrit_un_env_valide_et_n_ecrase_jamais(tmp_path, capsys):
    target = tmp_path / ".env"
    assert s.main(["init", str(target)]) == 0
    values = dict(line.split("=", 1) for line in target.read_text("utf-8").splitlines()
                  if line and not line.startswith("#"))
    load_settings(values)
    before = target.read_text("utf-8")
    assert s.main(["init", str(target)]) == 1 and target.read_text("utf-8") == before
    assert "existe déjà" in capsys.readouterr().err


def test_render_env_trie_et_commente():
    out = render_env({"B": "2", "A": "1"})
    assert out.splitlines()[1:] == ["A=1", "B=2"] and out.startswith("# ")


def test_cli_check_et_usage(monkeypatch, capsys):
    for var in ("SGA_APP_READER_DSN", "SGA_PSEUDO_HMAC_KEY"):
        monkeypatch.delenv(var, raising=False)
    assert s.main(["check"]) == 1 and "SGA_PSEUDO_HMAC_KEY" in capsys.readouterr().err
    for var, value in generate_env().items():
        monkeypatch.setenv(var, value)
    assert s.main(["check"]) == 0
    assert s.main([]) == 2

def test_dsn_generes_en_ipv4_explicite():
    # Docker ne publie que sur 127.0.0.1 ; "localhost" peut viser ::1 sous Windows et bloquer.
    for var, dsn in generate_env().items():
        if var.endswith("_DSN"):
            assert "@127.0.0.1:5432/" in dsn, var
