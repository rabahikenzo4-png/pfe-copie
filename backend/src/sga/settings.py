"""Configuration de l'application : secrets obligatoires, aucune valeur par défaut (D3).

L'API **refuse de démarrer** si un secret manque, est un gabarit (`change-me`, `dev-salt`,
`<généré>`…) ou est trop court. Aucune valeur de repli n'existe dans le code : les secrets viennent
de l'environnement (fichier `.env`, hors Git). Générer un `.env` complet :

    uv run python -m sga.settings init            # écrit ../.env (refuse d'écraser)
"""

from __future__ import annotations

import base64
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
}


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
    neo4j_password: str
    pseudo_hmac_key: str  # clé HMAC du pseudonyme du radical (D4)
    midpoint_password: str | None = None  # famille « RH » : facultative en profil light
    provisioning_secret: str | None = None

    def require_hr(self) -> tuple[str, str]:
        """Secrets du service RH ; erreur explicite s'ils manquent (le reste de l'API démarre)."""
        if not (self.midpoint_password and self.provisioning_secret):
            raise SettingsError(
                ["SGA_MIDPOINT_PASSWORD et SGA_PROVISIONING_SECRET sont requis pour le service RH"]
            )
        return self.midpoint_password, self.provisioning_secret


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Lit et valide l'environnement ; lève `SettingsError` avec tous les problèmes trouvés."""
    env = os.environ if env is None else env
    problems: list[str] = []
    dsns = {field: _check_dsn(env, var, problems) for field, var in DSN_VARIABLES.items()}
    neo4j = _check_secret(env, "SGA_NEO4J_PASSWORD", problems)
    key = _check_secret(env, "SGA_PSEUDO_HMAC_KEY", problems, min_length=MIN_HMAC_KEY_LENGTH)
    if key is not None and not _KEY_ALPHABET.match(key):
        problems.append("SGA_PSEUDO_HMAC_KEY : caractères autorisés = A-Z a-z 0-9 _ - (base64 URL)")
    midpoint = provisioning = None
    if env.get("SGA_MIDPOINT_PASSWORD") or env.get("SGA_PROVISIONING_SECRET"):
        midpoint = _check_secret(env, "SGA_MIDPOINT_PASSWORD", problems)
        provisioning = _check_secret(env, "SGA_PROVISIONING_SECRET", problems)
    if problems:
        raise SettingsError(problems)
    assert neo4j and key  # noqa: S101 - garanti par l'absence de problème
    return Settings(
        **dsns,  # type: ignore[arg-type]
        neo4j_password=neo4j,
        pseudo_hmac_key=key,
        midpoint_password=midpoint,
        provisioning_secret=provisioning,
    )


@lru_cache
def get_settings() -> Settings:
    """Configuration de l'API, validée une fois (lève `SettingsError`)."""
    return load_settings()


def require_secret(name: str, env: Mapping[str, str] | None = None) -> str:
    """Un seul secret obligatoire (outils hors API : bootstrap, graphe, réconciliation)."""
    problems: list[str] = []
    value = _check_secret(os.environ if env is None else env, name, problems)
    if problems:
        raise SettingsError(problems)
    assert value  # noqa: S101
    return value


# --- génération d'un .env --------------------------------------------------------------------
def token() -> str:
    """Secret aléatoire de 43 caractères (256 bits), alphabet base64 URL-safe."""
    return secrets.token_urlsafe(32)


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
}
_PLAIN = (
    "POSTGRES_PASSWORD", "SGA_MIDPOINT_DB_PASSWORD", "SGA_MIDPOINT_ADMIN_PASSWORD",
    "SGA_NEO4J_PASSWORD", "KEYCLOAK_ADMIN_PASSWORD", "SGA_KC_USER_PASSWORD",
    "SGA_HR_CLIENT_SECRET", "SGA_PROVISIONING_SECRET",
)  # fmt: skip
# DSN de l'API (hôte) -> variable du mot de passe de son rôle.
_DSN_PASSWORDS = {
    "SGA_APP_READER_DSN": "SGA_APP_READER_PASSWORD",
    "SGA_AUDIT_WRITER_DSN": "SGA_AUDIT_WRITER_PASSWORD",
    "SGA_INFERENCE_DSN": "SGA_INFERENCE_PASSWORD",
    "SGA_RAG_DSN": "SGA_RAG_READER_PASSWORD",
}


def generate_env() -> dict[str, str]:
    """Toutes les variables secrètes, générées. Les DSN de l'hôte sont déduits des mots de passe."""
    values = {name: token() for name in (*_ROLE_PASSWORDS, *_PLAIN)}
    values["SGA_MIDPOINT_PASSWORD"] = values["SGA_MIDPOINT_ADMIN_PASSWORD"]
    raw_key = base64.urlsafe_b64encode(secrets.token_bytes(32))
    values["SGA_PSEUDO_HMAC_KEY"] = raw_key.decode().rstrip("=")
    for dsn_var, password_var in _DSN_PASSWORDS.items():
        role = _ROLE_PASSWORDS[password_var]
        values[dsn_var] = f"postgresql://{role}:{values[password_var]}@localhost:5432/{_DB}"
    return values


def render_env(values: Mapping[str, str]) -> str:
    lines = ["# Généré par `python -m sga.settings init` : ne JAMAIS commiter (.gitignore)."]
    lines += [f"{k}={v}" for k, v in sorted(values.items())]
    return "\n".join(lines) + "\n"


def _init(path: Path) -> int:
    if path.exists():
        print(f"{path} existe déjà : rien n'est écrasé.", file=sys.stderr)
        return 1
    path.write_text(render_env(generate_env()), encoding="utf-8")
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
