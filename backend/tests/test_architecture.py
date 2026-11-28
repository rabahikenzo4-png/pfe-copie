"""Vérifie que le contrat lint-imports « PDP sans LLM » détecte réellement une violation.

On copie le projet dans un dossier temporaire, on y injecte un import LLM dans
sga.pdp, puis on exige que lint-imports échoue. Le vrai code n'est jamais modifié.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]


def _run_lint(cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-c",
            "import sys; from importlinter.cli import lint_imports_command as m; "
            "sys.argv=['lint-imports','--config','.importlinter']; m()",
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        env={"PYTHONPATH": str(cwd / "src"), "PATH": ""},
    )


def _copy_project(dest: Path) -> None:
    shutil.copytree(BACKEND / "src", dest / "src", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(BACKEND / ".importlinter", dest / ".importlinter")


def test_real_project_respects_contracts(tmp_path: Path) -> None:
    _copy_project(tmp_path)
    result = _run_lint(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "injected",
    ["import sga.llm\n", "import ollama\n", "from sga.llm import something\n"],
)
def test_pdp_importing_llm_is_rejected(tmp_path: Path, injected: str) -> None:
    _copy_project(tmp_path)
    (tmp_path / "src" / "sga" / "pdp" / "evil.py").write_text(injected, encoding="utf-8")
    result = _run_lint(tmp_path)
    assert result.returncode != 0, "lint-imports aurait dû rejeter l'import LLM dans le PDP"
