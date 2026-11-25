"""The imported version must match the distribution metadata and this checkout."""

from __future__ import annotations

import tomllib
from pathlib import Path

import nutria_plugin


def test_version_matches_pyproject() -> None:
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    expected = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["version"]

    assert nutria_plugin.__version__ == expected
