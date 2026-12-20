"""Configuration de l'application : secrets obligatoires, aucune valeur par défaut (D3).

L'API **refuse de démarrer** si un secret manque, est un gabarit (`change-me`, `dev-salt`,
`<généré>`…) ou est trop court. Aucune valeur de repli n'existe dans le code : les secrets viennent
de l'environnement (fichier `.env`, hors Git). Générer un `.env` complet :

    uv run python -m sga.settings init            # écrit ../.env (refuse d'écraser)
"""

from __future__ import annotations

import os
import re
import secrets
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

MIN_SECRET_LENGTH = 16
MIN_HMAC_KEY_LENGTH = 32  # 32 caractères base64 URL-safe = 192 bits d'entropie au minimum

# Fragments (en minuscules) qui trahissent un gabarit ou un mot de passe de démonstration.
_PLACEHOLDERS = (
    "change-me", "change_me", "changeme", "dev-salt", "replace", "<", ">", "example", "password",
    "secret", "todo", "xxxx", "test-salt",
)  # fmt: skip
_KEY_ALPHABET = re.compile(r"^[A-Za-z0-9_-]+$")

DSN_VARIABLES = {
    "app_reader_dsn": "SGA_APP_READER_DSN",
    "audit_writer_dsn": "SGA_AUDIT_WRITER_DSN",
    "inference_dsn": "SGA_INFERENCE_DSN",
    "rag_dsn": "SGA_RAG_DSN",
    "auth_dsn": "SGA_AUTH_DSN",
}
ENVIRONNEMENTS = ("dev", "test", "prod")
LLM_MODES = ("mock", "local", "remote")
EMBED_MODES = ("mock", "ollama")
MODES_SIMULES_PERMIS = ("dev", "test")  # `mock` (LLM ou embeddings) refusé ailleurs (P5)
_KID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


class SettingsError(RuntimeError):
    """Configuration invalide : le message liste TOUS les problèmes (jamais une valeur)."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__(
            "Configuration refusée (aucune valeur par défaut n'est acceptée) :\n  - "
            + "\n  - ".join(problems)
            + "\nGénérer un fichier .env : uv run python -m sga.settings init"
        )


def weakness(value: str, *, min_length: int = MIN_SECRET_LENGTH) -> str | None:
    """Raison pour laquelle `value` n'est pas un secret acceptable, ou None."""
    lowered = value.lower()
    if any(fragment in lowered for fragment in _PLACEHOLDERS):
        return "valeur de gabarit ou de démonstration"
    if len(value) < min_length:
        return f"trop court (moins de {min_length} caractères)"
    return None


def _dsn_password(dsn: str) -> str | None:
    try:
        password = urlsplit(dsn).password
    except ValueError:
        return None
    return unquote(password) if password else None


def _check_secret(env: Mapping[str, str], name: str, problems: list[str], **kw: int) -> str | None:
    value = env.get(name, "")
    if not value:
        problems.append(f"{name} est absent ou vide")
        return None
    reason = weakness(value, **kw)
    if reason:
        problems.append(f"{name} : {reason}")
        return None
    return value


def _check_dsn(env: Mapping[str, str], name: str, problems: list[str]) -> str | None:
    value = env.get(name, "")
    if not value:
        problems.append(f"{name} est absent ou vide")
        return None
    password = _dsn_password(value)
    if password is None:
        problems.append(f"{name} : DSN sans mot de passe ou illisible")
        return None
    reason = weakness(password)
    if reason:
        problems.append(f"{name} : mot de passe {reason}")
        return None
    return value


@dataclass(frozen=True)
class Settings:
    app_reader_dsn: str
    audit_writer_dsn: str
    inference_dsn: str
    rag_dsn: str
    auth_dsn: str
    neo4j_password: str
    pseudo_hmac_key: str  # clé HMAC du pseudonyme du radical (D4)
    jwt_private_key_file: str  # clé RS256 de signature des jetons (ADR 0019), hors Git
    jwt_kid: str
    env: str = "prod"  # absent = prod : le plus restrictif
    demo_selector: bool = False  # sélecteur de profils : SGA_ENV=dev uniquement
    jwt_previous_public_key_file: str | None = None  # rotation : ancienne clé publique
    jwt_previous_kid: str | None = None
    # LLM (P5). Pas des secrets : valeurs par défaut sûres, `mock` jamais implicite.
    llm_mode: str = "local"  # mock | local | remote (`local` et `remote` : même client, autre URL)
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5-coder:1.5b"
    ollama_num_ctx: int = 4096
    ollama_timeout: float = 180.0  # délai de génération ; la connexion a son propre délai (5 s)
    llm_fixtures_dir: str = "tests/fixtures/llm"  # lu seulement en mode `mock`
    embed_mode: str = "ollama"  # mock | ollama
    embed_base_url: str = "http://127.0.0.1:11434"
    embed_model: str = "nomic-embed-text"
    embed_num_gpu: int = 0  # 0 : CPU ; négatif : réglage par défaut d'Ollama

    @property
    def mode_demo(self) -> bool:
        return self.env == "dev" and self.demo_selector


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Lit et valide l'environnement ; lève `SettingsError` avec tous les problèmes trouvés."""
    env = os.environ if env is None else env
    problems: list[str] = []
    dsns = {field: _check_dsn(env, var, problems) for field, var in DSN_VARIABLES.items()}
    neo4j = _check_secret(env, "SGA_NEO4J_PASSWORD", problems)
    key = _check_secret(env, "SGA_PSEUDO_HMAC_KEY", problems, min_length=MIN_HMAC_KEY_LENGTH)
    if key is not None and not _KEY_ALPHABET.match(key):
        problems.append("SGA_PSEUDO_HMAC_KEY : caractères autorisés = A-Z a-z 0-9 _ - (base64 URL)")
    problems += _problemes_jetons(env)
    environnement = env.get("SGA_ENV", "prod")
    demo = env.get("SGA_DEMO_SELECTOR", "0")
    if environnement not in ENVIRONNEMENTS:
        problems.append(f"SGA_ENV : une de {ENVIRONNEMENTS} attendue")
    if demo not in ("0", "1"):
        problems.append("SGA_DEMO_SELECTOR : 0 ou 1 attendu")
    elif demo == "1" and environnement != "dev":
        problems.append("SGA_DEMO_SELECTOR=1 exige SGA_ENV=dev (accès sans mot de passe)")
    llm, problemes_llm = reglages_llm(env, environnement)
    problems += problemes_llm
    if problems:
        raise SettingsError(problems)
    assert neo4j and key  # noqa: S101 - garanti par l'absence de problème
    return Settings(
        **dsns,  # type: ignore[arg-type]
        neo4j_password=neo4j,
        pseudo_hmac_key=key,
        jwt_private_key_file=env["SGA_JWT_PRIVATE_KEY_FILE"],
        jwt_kid=env["SGA_JWT_KID"],
        env=environnement,
        demo_selector=demo == "1",
        jwt_previous_public_key_file=env.get("SGA_JWT_PREVIOUS_PUBLIC_KEY_FILE") or None,
        jwt_previous_kid=env.get("SGA_JWT_PREVIOUS_KID") or None,
        **llm,
    )


def _url_http(valeur: str) -> bool:
    try:
        parts = urlsplit(valeur)
        return parts.scheme in ("http", "https") and bool(parts.hostname) and not parts.password
    except ValueError:
        return False


def _nombre(env: Mapping[str, str], nom: str, defaut: str, conversion, minimum, problems) -> object:
    brut = env.get(nom, defaut)
    try:
        valeur = conversion(brut)
    except ValueError:
        problems.append(f"{nom} : nombre attendu")
        return None
    if valeur < minimum:
        problems.append(f"{nom} : au moins {minimum} attendu")
        return None
    return valeur


def reglages_llm(env: Mapping[str, str], environnement: str) -> tuple[dict, list[str]]:
    """LLM et embeddings : modes, URL, délais. `mock` n'existe qu'en `dev` et en `test`."""
    problems: list[str] = []
    defauts = Settings.__dataclass_fields__
    out: dict = {}
    for champ, variable, permis in (
        ("llm_mode", "LLM_MODE", LLM_MODES),
        ("embed_mode", "EMBED_MODE", EMBED_MODES),
    ):
        valeur = env.get(variable, defauts[champ].default)
        if valeur not in permis:
            problems.append(f"{variable} : une de {permis} attendue")
        elif valeur == "mock" and environnement not in MODES_SIMULES_PERMIS:
            problems.append(f"{variable}=mock exige SGA_ENV=dev ou test (réponses simulées)")
        out[champ] = valeur
    urls = (("ollama_base_url", "OLLAMA_BASE_URL"), ("embed_base_url", "EMBED_BASE_URL"))
    for champ, variable in urls:
        valeur = env.get(variable, defauts[champ].default)
        if not _url_http(valeur):
            problems.append(f"{variable} : URL http(s) sans mot de passe attendue")
        out[champ] = valeur
    for champ, variable in (("ollama_model", "OLLAMA_MODEL"), ("embed_model", "EMBED_MODEL")):
        valeur = env.get(variable, defauts[champ].default).strip()
        if not valeur:
            problems.append(f"{variable} est vide")
        out[champ] = valeur
    out["llm_fixtures_dir"] = env.get("LLM_FIXTURES_DIR", defauts["llm_fixtures_dir"].default)
    out["ollama_num_ctx"] = _nombre(env, "OLLAMA_NUM_CTX", "4096", int, 512, problems)
    out["ollama_timeout"] = _nombre(env, "OLLAMA_TIMEOUT", "180", float, 1.0, problems)
    out["embed_num_gpu"] = _nombre(env, "OLLAMA_EMBED_NUM_GPU", "0", int, -1, problems)
    return out, problems


def _problemes_jetons(env: Mapping[str, str]) -> list[str]:
    """Clé de signature : chemin et `kid` obligatoires ; le contenu est lu au démarrage."""
    problems: list[str] = []
    if not env.get("SGA_JWT_PRIVATE_KEY_FILE"):
        problems.append("SGA_JWT_PRIVATE_KEY_FILE est absent ou vide")
    if not _KID.match(env.get("SGA_JWT_KID", "")):
        problems.append("SGA_JWT_KID : 8 à 64 caractères A-Z a-z 0-9 _ - attendus")
    precedente = (env.get("SGA_JWT_PREVIOUS_PUBLIC_KEY_FILE"), env.get("SGA_JWT_PREVIOUS_KID"))
    if bool(precedente[0]) != bool(precedente[1]):
        problems.append("SGA_JWT_PREVIOUS_PUBLIC_KEY_FILE et SGA_JWT_PREVIOUS_KID vont ensemble")
    return problems


@lru_cache
def get_settings() -> Settings:
    """Configuration de l'API, validée une fois (lève `SettingsError`)."""
    return load_settings()


def require_secret(name: str, env: Mapping[str, str] | None = None) -> str:
    """Un seul secret obligatoire (outils hors API : graphe, audit)."""
    problems: list[str] = []
    value = _check_secret(os.environ if env is None else env, name, problems)
    if problems:
        raise SettingsError(problems)
    assert value  # noqa: S101
    return value


def require_dsn(name: str, env: Mapping[str, str] | None = None) -> str:
    """Un seul DSN obligatoire (outils hors API : chargeur des comptes)."""
    problems: list[str] = []
    value = _check_dsn(os.environ if env is None else env, name, problems)
    if problems:
        raise SettingsError(problems)
    assert value  # noqa: S101
    return value


# --- génération d'un .env --------------------------------------------------------------------
def token() -> str:
    """Secret aléatoire de 43 caractères (256 bits), alphabet base64 URL-safe.

    Un tirage qui contient par hasard un fragment de gabarit (« todo », « secret »…) serait refusé
    par `weakness` : on le retire (probabilité d'environ 1 sur 1000 par fichier généré)."""
    while True:
        valeur = secrets.token_urlsafe(32)
        if weakness(valeur) is None:
            return valeur


_DB = "sga"
# Mot de passe PostgreSQL de chaque rôle (variable lue par infra/postgres/init/05_passwords.sh).
_ROLE_PASSWORDS = {
    "SGA_LOADER_PASSWORD": "sga_loader",
    "SGA_APP_READER_PASSWORD": "sga_app_reader",
    "SGA_DATA_ENGINEER_PASSWORD": "sga_data_engineer",
    "SGA_AUDITOR_PASSWORD": "sga_auditor",
    "SGA_AUDIT_WRITER_PASSWORD": "sga_audit_writer",
    "SGA_INFERENCE_PASSWORD": "sga_inference",
    "SGA_RAG_READER_PASSWORD": "sga_rag_reader",
    "SGA_RAG_WRITER_PASSWORD": "sga_rag_writer",
    "SGA_AUTH_PASSWORD": "sga_auth",
    "SGA_MKT_PASSWORD": "sga_mkt",
}
_PLAIN = ("POSTGRES_PASSWORD", "SGA_NEO4J_PASSWORD")
# DSN de l'API (hôte) -> variable du mot de passe de son rôle.
_DSN_PASSWORDS = {
    "SGA_APP_READER_DSN": "SGA_APP_READER_PASSWORD",
    "SGA_AUDIT_WRITER_DSN": "SGA_AUDIT_WRITER_PASSWORD",
    "SGA_INFERENCE_DSN": "SGA_INFERENCE_PASSWORD",
    "SGA_RAG_DSN": "SGA_RAG_READER_PASSWORD",
    "SGA_AUTH_DSN": "SGA_AUTH_PASSWORD",
    "SGA_AUDITOR_DSN": "SGA_AUDITOR_PASSWORD",
    "SGA_MKT_DSN": "SGA_MKT_PASSWORD",
}
CLE_PAR_DEFAUT = "../secrets/jwt-rs256.pem"


def generate_env(cle_privee: str = CLE_PAR_DEFAUT) -> dict[str, str]:
    """Toutes les variables secrètes, générées. Les DSN de l'hôte sont déduits des mots de passe."""
    values = {name: token() for name in (*_ROLE_PASSWORDS, *_PLAIN)}
    values["SGA_JWT_PRIVATE_KEY_FILE"] = cle_privee
    values["SGA_JWT_KID"] = secrets.token_hex(8)
    values["SGA_ENV"] = "dev"  # le .env généré sert au développement local
    values["SGA_DEMO_SELECTOR"] = "1"
    values["SGA_PSEUDO_HMAC_KEY"] = token()
    # 127.0.0.1 et non localhost : sous Windows, localhost vise d'abord ::1 (non publié).
    for dsn_var, password_var in _DSN_PASSWORDS.items():
        role = _ROLE_PASSWORDS[password_var]
        values[dsn_var] = f"postgresql://{role}:{values[password_var]}@127.0.0.1:5432/{_DB}"
    return values


def render_env(values: Mapping[str, str]) -> str:
    lines = ["# Généré par `python -m sga.settings init` : ne JAMAIS commiter (.gitignore)."]
    lines += [f"{k}={v}" for k, v in sorted(values.items())]
    return "\n".join(lines) + "\n"


def _init(path: Path) -> int:
    if path.exists():
        print(f"{path} existe déjà : rien n'est écrasé.", file=sys.stderr)
        return 1
    from sga.auth.cles import generer_cle_privee

    cle = path.resolve().parent / "secrets" / "jwt-rs256.pem"
    if cle.exists():
        print(f"{cle} existe déjà : la clé de signature est conservée.")
    else:
        generer_cle_privee(cle)
        print(f"{cle} créé (clé RS256 de signature des jetons, hors Git).")
    path.write_text(render_env(generate_env(cle.as_posix())), encoding="utf-8")
    print(f"{path} créé (secrets aléatoires). À compléter avec les variables de .env.example.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["init"]:
        return _init(Path(args[1]) if len(args) > 1 else Path("../.env"))
    if args[:1] == ["check"]:
        try:
            load_settings()
        except SettingsError as exc:
            print(exc, file=sys.stderr)
            return 1
        print("configuration valide")
        return 0
    print("usage : python -m sga.settings (init [chemin] | check)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
