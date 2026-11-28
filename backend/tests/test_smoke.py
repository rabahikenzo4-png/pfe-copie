import importlib

import pytest

import sga

SUBPACKAGES = ["pdp", "pep", "optimizer", "graph", "audit", "llm", "tools", "synthetic", "iam"]


def test_package_version() -> None:
    assert sga.__version__ == "0.1.0"


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackages_importable(name: str) -> None:
    module = importlib.import_module(f"sga.{name}")
    assert module.__doc__
