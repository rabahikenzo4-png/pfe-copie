"""Garde-fous d'architecture : le LLM n'entre jamais dans le PDP (ADR 0002)."""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
PDP_DIR = BACKEND / "src" / "sga" / "pdp"
SECURITE_DIR = BACKEND / "src" / "sga" / "securite"
SEMANTIQUE_DIR = BACKEND / "src" / "sga" / "semantique"
OPTIMISEUR_DIR = BACKEND / "src" / "sga" / "optimiseur"
FORBIDDEN = {
    "sga.llm", "ollama", "openai", "anthropic", "langchain", "langchain_core",
    "litellm", "transformers", "llama_cpp",
}  # fmt: skip


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def _is_forbidden(module: str) -> bool:
    return any(module == f or module.startswith(f + ".") for f in FORBIDDEN)


CHART = BACKEND / "src" / "sga" / "tools" / "chart.py"


@pytest.mark.parametrize(
    "package_dir",
    [PDP_DIR, SECURITE_DIR, SEMANTIQUE_DIR, OPTIMISEUR_DIR, CHART],
    ids=["pdp", "securite", "semantique", "optimiseur", "chart"],
)
def test_decision_sans_import_llm_ast(package_dir):
    files = list(package_dir.rglob("*.py")) if package_dir.is_dir() else [package_dir]
    assert files
    violations = [f"{p.name}: {m}" for p in files for m in _imports(p) if _is_forbidden(m)]
    assert violations == []


def test_detecteur_attrape_une_violation():
    # Le détecteur doit réellement détecter (sinon le test ci-dessus serait vide de sens).
    assert _is_forbidden("sga.llm.client")
    assert _is_forbidden("ollama")
    assert not _is_forbidden("sga.audit")


def test_lint_imports_vert():
    res = subprocess.run(
        [sys.executable, "-m", "importlinter.cli", "--config", ".importlinter"],
        cwd=BACKEND, capture_output=True, text=True,
    )  # fmt: skip
    assert res.returncode == 0, res.stdout + res.stderr
