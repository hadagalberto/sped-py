"""C100/C170/C190 checks against Guia Prático EFD ICMS/IPI v3.2.4.

Oracle: C100 exceptions 1, 2, 9 and 10 (pp. 63-64), C100 field 16 (p. 68) and
C190 fields 06 to 10 (pp. 107-108). The base file is the hand-written 019
fixture, valid by itself.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from sped import load_layout, read, validate, write
from sped.analysis import recompute_apuracao
from sped.factories import SyntheticOptions, write_synthetic

BASE = Path(__file__).parent / "fixtures" / "real" / "efd_icmsipi_019_perfil_a.txt"
LAYOUT = load_layout("019")
ENTRY = "|C190|000|1102|18,00|1000,00|1000,00|180,00|0,00|0,00|0,00|0,00||"

Lines = list[str]
Build = Callable[[Callable[[Lines], Lines]], Path]


@pytest.fixture
def build(tmp_path: Path) -> Build:
    """Write the base file after ``change``, with the closing counts redone."""

    def make(change: Callable[[Lines], Lines]) -> Path:
        lines = [line for line in BASE.read_bytes().decode("latin-1").split("\r\n") if line]
        path = tmp_path / "file.txt"
        write(change(lines), path, layout=LAYOUT)
        return path

    return make


def _replace(lines: Lines, old: str, new: str) -> Lines:
    assert any(old in line for line in lines), old
    return [line.replace(old, new) for line in lines]


def _rules(path: Path) -> set[str]:
    return {issue.rule for issue in validate(path)}


def _c190(path: Path, field: str) -> list[str]:
    with read(path) as reader:
        return [record.raw_get(field) for record in reader.by_type("C190")]


def test_exempt_item_has_no_base_reduction(build: Build) -> None:
    """CST 040: no tax base, and nothing "not taxed because of a reduction"."""

    def exempt(lines: Lines) -> Lines:
        lines = _replace(
            lines, ENTRY, "|C190|040|1102|0,00|1000,00|0,00|0,00|0,00|0,00|0,00|0,00||"
        )
        return _replace(lines, "|000|1102||1000,00|18,00|180,00|", "|040|1102||0,00|0,00|0,00|")

    path = build(exempt)
    assert "SPED-TOT-ICMS-C190-001" not in _rules(path)
    assert _c190(recompute_apuracao(path), "VL_RED_BC")[0] == "0,00"


def test_rate_is_compared_as_a_number(build: Build) -> None:
    """A C190 with ALIQ "18" is the group of the C170 with ALIQ "18,00"."""
    wrong = ENTRY.replace("|18,00|1000,00|1000,00|", "|18|1000,00|999,00|")
    path = build(lambda lines: _replace(lines, ENTRY, wrong))
    assert "SPED-TOT-ICMS-C190-001" in _rules(path)
    assert _c190(recompute_apuracao(path), "VL_BC_ICMS")[0] == "1000,00"


def _with_one_item_of_two(lines: Lines) -> Lines:
    index = next(i for i, line in enumerate(lines) if line.startswith("|C100|1|0|"))
    item = (
        "|C170|1|PROD01||10,00000|UN|500,00|0,00|0|000|5102||500,00|18,00|90,00|0,00|0,00|0,00"
        "|||||||50|1000,00|1,6500|||16,50|50|1000,00|7,6000|||76,00||0,00|"
    )
    return [*lines[: index + 1], item, *lines[index + 1 :]]


def test_own_nfe_may_itemize_only_some_items(build: Build) -> None:
    path = build(_with_one_item_of_two)
    assert not _rules(path) & {"SPED-TOT-ICMS-C170-001", "SPED-TOT-ICMS-C190-001"}
    # Rewriting the C190 from half of the items would halve the debit.
    assert _c190(recompute_apuracao(path), "VL_ICMS") == ["180,00", "360,00"]


def test_items_of_a_third_party_invoice_must_add_up(build: Build) -> None:
    path = build(
        lambda lines: _replace(
            lines,
            "|1000,00|0|0,00|0,00|0,00|1000,00|180,00|",
            "|900,00|0|0,00|0,00|0,00|1000,00|180,00|",
        )
    )
    assert "SPED-TOT-ICMS-C170-001" in _rules(path)


def test_file_with_only_own_nfe_needs_no_c170(build: Build) -> None:
    path = build(
        lambda lines: [
            line for line in lines if not line.startswith(("|C100|0|", "|C170|", "|C190|000|1102|"))
        ]
    )
    assert "SPED-PERFIL-002" not in _rules(path)


def test_file_with_only_cancelled_documents_needs_no_children(build: Build) -> None:
    names = LAYOUT.register("C100").field_names[1:]
    values = {
        "IND_OPER": "1",
        "IND_EMIT": "0",
        "COD_MOD": "55",
        "COD_SIT": "02",
        "SER": "001",
        "NUM_DOC": "1",
        "CHV_NFE": "35250111222333000181550010000000011876543213",
    }
    cancelled = "|C100|" + "|".join(values.get(name, "") for name in names) + "|"

    def change(lines: Lines) -> Lines:
        kept = [line for line in lines if not line.startswith(("|C100|0|", "|C170|", "|C190|"))]
        return [cancelled if line.startswith("|C100|") else line for line in kept]

    assert "SPED-PERFIL-002" not in _rules(build(change))


@pytest.mark.parametrize("child", ["|C170|", "|C190|"])
def test_regular_third_party_invoice_still_needs_its_children(build: Build, child: str) -> None:
    path = build(lambda lines: [line for line in lines if not line.startswith(child)])
    assert "SPED-PERFIL-002" in _rules(path)


def test_unbalanced_ecd_period_points_to_its_i150(tmp_path: Path) -> None:
    path = write_synthetic(tmp_path / "ecd.txt", SyntheticOptions(obrigacao="ecd", cod_ver="009"))
    lines = path.read_text("latin-1").splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith("|I155|"))
    names = load_layout("009", "ecd").register("I155").field_names[1:]
    parts = lines[index].split("|")
    parts[2 + names.index("VL_DEB")] = "999999,00"
    lines[index] = "|".join(parts)
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("latin-1"))
    issue = next(issue for issue in validate(path) if issue.rule == "SPED-TOT-ECD-001")
    assert lines[issue.line_no - 1].startswith("|I150|")
    assert issue.code == "I150"
