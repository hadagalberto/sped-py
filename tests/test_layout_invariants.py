"""Structural invariants of the bundled layouts (plan item P1-1).

The expected values come from the structure every SPED manual defines, not
from the JSON files: block openers carry ``REG`` plus one movement indicator,
block closers carry ``REG`` plus a line count, field numbers run 01..N, and
mnemonics are identifiers. Differences between consecutive versions must be
listed, with the official source, in ``tests/layout_changes.yaml``.
"""

from __future__ import annotations

import re
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
import yaml

from sped.layouts import OBRIGACOES, available_versions, load_layout

CHANGES = Path(__file__).parent / "layout_changes.yaml"
PAIRS = tuple((ob, ver) for ob in OBRIGACOES for ver in available_versions(ob))
IDENTIFIER = re.compile(r"^[A-Z0-9_]+$")


@pytest.mark.parametrize(("obrigacao", "cod_ver"), PAIRS)
def test_field_names_are_identifiers(obrigacao: str, cod_ver: str) -> None:
    layout = load_layout(cod_ver, obrigacao)
    bad = [
        f"{code}.{name}"
        for code, register in layout.registers.items()
        for name in register.field_names
        if not IDENTIFIER.match(name)
    ]
    assert bad == []


@pytest.mark.parametrize(("obrigacao", "cod_ver"), PAIRS)
def test_field_numbers_are_contiguous_and_start_with_reg(obrigacao: str, cod_ver: str) -> None:
    layout = load_layout(cod_ver, obrigacao)
    for code, register in layout.registers.items():
        assert [field.num for field in register.fields] == list(
            range(1, len(register.fields) + 1)
        ), code
        assert register.fields[0].name == "REG", code


@pytest.mark.parametrize(("obrigacao", "cod_ver"), PAIRS)
def test_block_openers_and_closers(obrigacao: str, cod_ver: str) -> None:
    """``x001`` = REG + IND_MOV (IND_DAD in block B and in ECD/ECF); ``x990`` = REG + QTD_LIN."""
    layout = load_layout(cod_ver, obrigacao)
    for code, register in layout.registers.items():
        names = register.field_names
        if code.endswith("001"):
            assert len(names) == 2, (code, names)
            assert names[1] in {"IND_MOV", "IND_DAD"}, (code, names)
        if code.endswith("990"):
            assert len(names) == 2, (code, names)
            assert names[1].startswith("QTD_LIN"), (code, names)


def test_c001_of_layout_020_has_ind_mov() -> None:
    """The 2026 extraction lost IND_MOV, so ``|C001|0|`` failed validation."""
    assert load_layout("020").register("C001").field_names == ("REG", "IND_MOV")


def _declared_changes() -> set[tuple[str, str, str, str]]:
    document: dict[str, list[dict[str, Any]]] = yaml.safe_load(CHANGES.read_text(encoding="utf-8"))
    declared = set()
    for obrigacao, entries in document.items():
        for entry in entries or []:
            assert entry["source"], entry
            declared.add((obrigacao, entry["register"], entry["from"], entry["to"]))
    return declared


def _actual_changes() -> set[tuple[str, str, str, str]]:
    actual = set()
    for obrigacao in OBRIGACOES:
        versions = available_versions(obrigacao)
        for old, new in pairwise(versions):
            before = load_layout(old, obrigacao).registers
            after = load_layout(new, obrigacao).registers
            for code in before.keys() & after.keys():
                if before[code].field_names != after[code].field_names:
                    actual.add((obrigacao, code, old, new))
    return actual


def test_every_cross_version_difference_is_documented() -> None:
    actual = _actual_changes()
    declared = _declared_changes()
    assert sorted(actual - declared) == [], "diferença entre versões sem fonte oficial"
    assert sorted(declared - actual) == [], "entrada obsoleta em layout_changes.yaml"


def test_icms_and_contribuicoes_changes_are_all_verified() -> None:
    document = yaml.safe_load(CHANGES.read_text(encoding="utf-8"))
    for obrigacao in ("efd_icmsipi", "efd_contribuicoes"):
        unverified = [
            entry["register"]
            for entry in document.get(obrigacao) or []
            if "NÃO CONFERIDO" in entry["source"]
        ]
        assert unverified == [], obrigacao
