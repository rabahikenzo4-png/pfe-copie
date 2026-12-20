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
    for var in (
        "SGA_APP_READER_DSN",
        "SGA_AUDIT_WRITER_DSN",
        "SGA_INFERENCE_DSN",
        "SGA_RAG_DSN",
        "SGA_NEO4J_PASSWORD",
        "SGA_PSEUDO_HMAC_KEY",
    ):
        assert var in text


@pytest.mark.parametrize(
    "bad",
    [
        "change-me",
        "Change-me-1",
        "dev-salt",
        "<généré>",
        "court",
        "change-me-too-and-long-enough-1234",
        "test-salt",
    ],
)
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


def test_l_api_demarre_avec_des_secrets_valides(monkeypatch, tmp_path):
    from sga.auth.cles import generer_cle_privee
    from sga.auth.wiring import get_cles, get_matrice
    from sga.main import app

    cle = tmp_path / "jwt.pem"
    generer_cle_privee(cle, bits=2048)
    s.get_settings.cache_clear()
    get_cles.cache_clear()
    get_matrice.cache_clear()
    for var, value in generate_env(str(cle)).items():
        monkeypatch.setenv(var, value)
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
    s.get_settings.cache_clear()
    get_cles.cache_clear()


def test_l_api_refuse_de_demarrer_sans_cle_de_signature(monkeypatch, tmp_path):
    from sga.auth.cles import ClesError
    from sga.auth.wiring import get_cles
    from sga.main import app

    s.get_settings.cache_clear()
    get_cles.cache_clear()
    for var, value in generate_env(str(tmp_path / "absente.pem")).items():
        monkeypatch.setenv(var, value)
    with pytest.raises(ClesError, match="clé privée illisible"), TestClient(app):
        pass
    s.get_settings.cache_clear()
    get_cles.cache_clear()


def test_init_ecrit_un_env_valide_et_n_ecrase_jamais(tmp_path, capsys):
    target = tmp_path / ".env"
    assert s.main(["init", str(target)]) == 0
    values = dict(
        line.split("=", 1)
        for line in target.read_text("utf-8").splitlines()
        if line and not line.startswith("#")
    )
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


# --- Authentification interne (P3) -----------------------------------------------------------
def test_variables_d_authentification_generees():
    env = generate_env("/chemin/cle.pem")
    assert env["SGA_JWT_PRIVATE_KEY_FILE"] == "/chemin/cle.pem"
    assert len(env["SGA_JWT_KID"]) == 16 and (env["SGA_ENV"], env["SGA_DEMO_SELECTOR"]) == (
        "dev",
        "1",
    )
    assert env["SGA_AUTH_DSN"].startswith("postgresql://sga_auth:") and "SGA_AUTH_PASSWORD" in env


def test_les_reglages_d_authentification_sont_lus():
    reglages = load_settings(generate_env("/k.pem"))
    assert (reglages.jwt_private_key_file, reglages.env) == ("/k.pem", "dev")
    assert reglages.demo_selector and reglages.mode_demo
    assert reglages.jwt_previous_kid is None and reglages.jwt_previous_public_key_file is None


def test_sans_sga_env_l_environnement_est_prod_et_la_demo_est_fermee():
    env = {k: v for k, v in generate_env().items() if k not in ("SGA_ENV", "SGA_DEMO_SELECTOR")}
    reglages = load_settings(env)
    assert reglages.env == "prod" and not reglages.demo_selector and not reglages.mode_demo


@pytest.mark.parametrize("environnement", ["prod", "test", "staging"])
def test_le_selecteur_de_profils_exige_le_mode_dev(environnement):
    env = generate_env() | {"SGA_ENV": environnement, "SGA_DEMO_SELECTOR": "1"}
    with pytest.raises(SettingsError, match="SGA_DEMO_SELECTOR"):
        load_settings(env)


def test_le_selecteur_desactive_est_permis_partout():
    for environnement in ("dev", "test", "prod"):
        env = generate_env() | {"SGA_ENV": environnement, "SGA_DEMO_SELECTOR": "0"}
        assert not load_settings(env).mode_demo


def test_valeurs_incorrectes_de_l_environnement_et_du_selecteur():
    with pytest.raises(SettingsError, match="SGA_ENV"):
        load_settings(generate_env() | {"SGA_ENV": "staging"})
    with pytest.raises(SettingsError, match="0 ou 1"):
        load_settings(generate_env() | {"SGA_DEMO_SELECTOR": "oui"})


@pytest.mark.parametrize("kid", ["", "court", "a" * 65, "contient un espace"])
def test_kid_invalide(kid):
    with pytest.raises(SettingsError, match="SGA_JWT_KID"):
        load_settings(generate_env() | {"SGA_JWT_KID": kid})


def test_cle_privee_obligatoire():
    env = {k: v for k, v in generate_env().items() if k != "SGA_JWT_PRIVATE_KEY_FILE"}
    with pytest.raises(SettingsError, match="SGA_JWT_PRIVATE_KEY_FILE est absent"):
        load_settings(env)


def test_rotation_de_cle_les_deux_variables_vont_ensemble():
    avec_fichier = generate_env() | {"SGA_JWT_PREVIOUS_PUBLIC_KEY_FILE": "/ancienne.pub"}
    with pytest.raises(SettingsError, match="vont ensemble"):
        load_settings(avec_fichier)
    avec_kid = generate_env() | {"SGA_JWT_PREVIOUS_KID": "ancien-kid-1"}
    with pytest.raises(SettingsError, match="vont ensemble"):
        load_settings(avec_kid)
    complet = generate_env() | {
        "SGA_JWT_PREVIOUS_PUBLIC_KEY_FILE": "/ancienne.pub",
        "SGA_JWT_PREVIOUS_KID": "ancien-kid-1",
    }
    reglages = load_settings(complet)
    assert (reglages.jwt_previous_public_key_file, reglages.jwt_previous_kid) == (
        "/ancienne.pub", "ancien-kid-1"
    )  # fmt: skip


def test_require_dsn():
    bon = "postgresql://sga_auth:Zq8_fT0wLm3-VxNc7b1Y@h/sga"
    assert s.require_dsn("SGA_AUTH_DSN", {"SGA_AUTH_DSN": bon}) == bon
    with pytest.raises(SettingsError, match="SGA_AUTH_DSN est absent"):
        s.require_dsn("SGA_AUTH_DSN", {})
    with pytest.raises(SettingsError, match="gabarit"):
        s.require_dsn("SGA_AUTH_DSN", {"SGA_AUTH_DSN": "postgresql://sga_auth:change-me@h/sga"})


def test_require_dsn_lit_l_environnement(monkeypatch):
    bon = "postgresql://sga_auth:Zq8_fT0wLm3-VxNc7b1Y@h/sga"
    monkeypatch.setenv("SGA_AUTH_DSN", bon)
    assert s.require_dsn("SGA_AUTH_DSN") == bon


def test_init_genere_la_cle_de_signature_a_cote_du_env_et_la_conserve(tmp_path, capsys):
    cible = tmp_path / ".env"
    assert s.main(["init", str(cible)]) == 0
    cle = tmp_path / "secrets" / "jwt-rs256.pem"
    assert b"BEGIN PRIVATE KEY" in cle.read_bytes()
    valeurs = dict(
        ligne.split("=", 1) for ligne in cible.read_text("utf-8").splitlines() if "=" in ligne
    )
    assert valeurs["SGA_JWT_PRIVATE_KEY_FILE"] == cle.resolve().as_posix()
    contenu = cle.read_bytes()
    cible.unlink()  # .env perdu : une nouvelle configuration réutilise la clé existante
    assert s.main(["init", str(cible)]) == 0
    assert cle.read_bytes() == contenu and "conservée" in capsys.readouterr().out


# --- LLM et embeddings (P5) --------------------------------------------------------------------
def test_reglages_llm_par_defaut_sont_sur_local_et_jamais_mock():
    r = load_settings(generate_env())
    assert (r.llm_mode, r.embed_mode) == ("local", "ollama")
    assert (r.ollama_base_url, r.embed_base_url) == ("http://127.0.0.1:11434",) * 2
    assert (r.ollama_model, r.embed_model) == ("qwen2.5-coder:1.5b", "nomic-embed-text")
    assert (r.ollama_num_ctx, r.ollama_timeout, r.embed_num_gpu) == (4096, 180.0, 0)


def test_reglages_llm_lus_dans_l_environnement():
    r = load_settings({
        **generate_env(), "LLM_MODE": "remote", "OLLAMA_BASE_URL": "http://st:11434",
        "OLLAMA_MODEL": "qwen2.5-coder:14b", "OLLAMA_NUM_CTX": "8192", "OLLAMA_TIMEOUT": "60",
        "EMBED_MODE": "mock", "EMBED_BASE_URL": "https://emb:1", "EMBED_MODEL": "m",
        "OLLAMA_EMBED_NUM_GPU": "-1", "LLM_FIXTURES_DIR": "/f",
    })  # fmt: skip
    assert (r.llm_mode, r.ollama_base_url, r.ollama_model) == (
        "remote", "http://st:11434", "qwen2.5-coder:14b",
    )  # fmt: skip
    assert (r.ollama_num_ctx, r.ollama_timeout, r.embed_num_gpu) == (8192, 60.0, -1)
    assert (r.embed_mode, r.embed_base_url, r.embed_model, r.llm_fixtures_dir) == (
        "mock", "https://emb:1", "m", "/f",
    )  # fmt: skip


@pytest.mark.parametrize("variable", ["LLM_MODE", "EMBED_MODE"])
@pytest.mark.parametrize("environnement", ["prod", "staging"])
def test_mock_refuse_hors_dev_et_test(variable, environnement):
    env = {**generate_env(), "SGA_ENV": environnement, "SGA_DEMO_SELECTOR": "0", variable: "mock"}
    with pytest.raises(SettingsError) as e:
        load_settings(env)
    assert variable in str(e.value)


@pytest.mark.parametrize("environnement", ["dev", "test"])
def test_mock_permis_en_dev_et_en_test(environnement):
    env = {**generate_env(), "SGA_ENV": environnement, "SGA_DEMO_SELECTOR": "0"}
    r = load_settings({**env, "LLM_MODE": "mock", "EMBED_MODE": "mock"})
    assert (r.llm_mode, r.embed_mode) == ("mock", "mock")


@pytest.mark.parametrize(
    "variable, valeur",
    [
        ("LLM_MODE", "cloud"), ("EMBED_MODE", "remote"), ("OLLAMA_BASE_URL", "ftp://x"),
        ("OLLAMA_BASE_URL", "http://u:motdepasse@x:1"), ("EMBED_BASE_URL", "pas une url"),
        ("EMBED_BASE_URL", "http://[::1"), ("OLLAMA_MODEL", "  "), ("EMBED_MODEL", ""),
        ("OLLAMA_NUM_CTX", "grand"), ("OLLAMA_NUM_CTX", "10"), ("OLLAMA_TIMEOUT", "0"),
        ("OLLAMA_EMBED_NUM_GPU", "-2"),
    ],
)  # fmt: skip
def test_reglages_llm_invalides_refuses(variable, valeur):
    with pytest.raises(SettingsError) as e:
        load_settings({**generate_env(), variable: valeur})
    assert variable in str(e.value)


def test_token_ecarte_les_tirages_qui_contiennent_un_fragment_de_gabarit(monkeypatch):
    tirages = iter(["xxTODOxx" + "a" * 35, "b" * 43])
    monkeypatch.setattr(s.secrets, "token_urlsafe", lambda n: next(tirages))
    assert s.token() == "b" * 43
