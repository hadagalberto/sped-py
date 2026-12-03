"""Package metadata agrees with CI (plan item P3-11)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

yaml = pytest.importorskip("yaml")
tomllib = pytest.importorskip("tomllib")  # Python 3.11+

ROOT = Path(__file__).resolve().parent.parent


def _pyproject() -> dict[str, Any]:
    with (ROOT / "pyproject.toml").open("rb") as handle:
        data: dict[str, Any] = tomllib.load(handle)
    return data


def _test_matrix() -> dict[str, Any]:
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8"))
    matrix: dict[str, Any] = workflow["jobs"]["test"]["strategy"]["matrix"]
    return matrix


def test_classifiers_match_ci_matrix() -> None:
    classifiers = _pyproject()["project"]["classifiers"]
    declared = {
        match.group(1)
        for classifier in classifiers
        if (match := re.fullmatch(r"Programming Language :: Python :: (3\.\d+)", classifier))
    }
    tested = set(_test_matrix()["python-version"])
    assert declared == tested


def test_experimental_versions_are_not_advertised() -> None:
    matrix = _test_matrix()
    experimental = {entry["python-version"] for entry in matrix.get("include", ())}
    assert experimental.isdisjoint(matrix["python-version"])
    assert all(entry["experimental"] for entry in matrix.get("include", ()))


def test_minimum_python_is_tested() -> None:
    requires = _pyproject()["project"]["requires-python"]
    assert requires == ">=" + min(_test_matrix()["python-version"], key=lambda v: int(v[2:]))


def test_license_is_spdx() -> None:
    project = _pyproject()["project"]
    assert project["license"] == "MIT"
    assert project["license-files"] == ["LICENSE"]
    assert not any(c.startswith("License ::") for c in project["classifiers"])
    assert (ROOT / "LICENSE").read_text("utf-8").startswith("MIT License")
