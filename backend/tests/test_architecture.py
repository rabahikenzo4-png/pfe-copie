"""Garde-fous d'architecture : le LLM n'entre jamais dans le PDP (ADR 0002)."""

import ast
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
PDP_DIR = BACKEND / "src" / "sga" / "pdp"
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


def test_pdp_sans_import_llm_ast():
    violations = [
        f"{p.name}: {m}"
        for p in PDP_DIR.rglob("*.py")
        for m in _imports(p)
        if _is_forbidden(m)
    ]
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
