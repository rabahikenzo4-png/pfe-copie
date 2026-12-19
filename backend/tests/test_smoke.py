import importlib

import pytest

import sga

MODULES = [
    "pdp", "pep", "llm", "iam", "graph", "tools", "audit", "synthetic", "auth", "securite",
    "semantique",
]  # fmt: skip


def test_version():
    assert sga.__version__


@pytest.mark.parametrize("name", MODULES)
def test_modules_importables(name):
    importlib.import_module(f"sga.{name}")


def test_seed_fixe():
    from sga.synthetic import SEED

    assert SEED == 42
