"""Formula injection in exports (plan item P2-8).

SPED files come from third parties: a supplier name, ``TXT_COMPL`` or
``DESCR_ITEM`` can start with ``=``. The oracles are the OWASP "CSV
Injection" guidance (cells starting with ``=``, ``+``, ``-``, ``@``, tab or
carriage return are interpreted as formulas, and a leading ``'`` neutralises
them) and openpyxl's own cell model, where ``data_type == "f"`` is a live
formula and ``"s"`` is text.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from sped.cli import main
from sped.exports import export_csv, to_excel
from sped.exports.csv_export import neutralize

openpyxl = pytest.importorskip("openpyxl")

BASE = Path(__file__).parent / "fixtures" / "real" / "efd_icmsipi_019_perfil_a.txt"
FORMULA = '=HYPERLINK("http://x.invalid","a")'


def _injected(tmp_path: Path, payload: str) -> Path:
    data = BASE.read_bytes()
    # 0150 of participant F001: NOME is field 03 (column 3 of the sheet).
    old = b"|0150|F001|FORNECEDOR EXEMPLO SA|"
    assert data.count(old) == 1
    path = tmp_path / "injected.txt"
    path.write_bytes(data.replace(old, b"|0150|F001|" + payload.encode("latin-1") + b"|"))
    return path


def _sheet_cell(path: Path, code: str, row: int, column: int) -> object:
    workbook = openpyxl.load_workbook(path)
    return workbook[code].cell(row=row, column=column)


def test_excel_cell_with_formula_text_is_a_string(tmp_path: Path) -> None:
    target = to_excel(_injected(tmp_path, FORMULA), tmp_path / "x.xlsx")
    cell = _sheet_cell(target, "0150", 2, 3)
    assert cell.data_type == "s"  # type: ignore[attr-defined]
    assert cell.value == FORMULA  # type: ignore[attr-defined]


def test_excel_every_cell_is_text(tmp_path: Path) -> None:
    target = to_excel(BASE, tmp_path / "x.xlsx")
    workbook = openpyxl.load_workbook(target)
    kinds = {cell.data_type for sheet in workbook for row in sheet.iter_rows() for cell in row}
    # Empty cells read back as "n" (no value); every filled cell is text.
    assert kinds <= {"s", "n"}
    values = [
        cell.value
        for sheet in workbook
        for row in sheet.iter_rows()
        for cell in row
        if cell.data_type == "n"
    ]
    assert set(values) == {None}


def test_cli_excel_export_is_safe(tmp_path: Path) -> None:
    source = _injected(tmp_path, FORMULA)
    target = tmp_path / "cli.xlsx"
    assert main(["export", str(source), "--to", "excel", str(target)]) == 0
    cell = _sheet_cell(target, "0150", 2, 3)
    assert (cell.data_type, cell.value) == ("s", FORMULA)  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("=1+1", "'=1+1"),
        ("+1", "'+1"),
        ("-1,00", "'-1,00"),
        ("@SUM(A1)", "'@SUM(A1)"),
        ("\t=1", "'\t=1"),
        ("\r=1", "'\r=1"),
        ("FORNECEDOR", "FORNECEDOR"),
        ("1000,00", "1000,00"),
        ("", ""),
        ("a=1", "a=1"),
    ],
)
def test_neutralize(value: str, expected: str) -> None:
    assert neutralize(value) == expected


def _csv_name(directory: Path) -> str:
    with (directory / "0150.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0][2] == "NOME"
    return next(row[2] for row in rows[1:] if row[1] == "F001")


def test_csv_is_raw_by_default(tmp_path: Path) -> None:
    export_csv(_injected(tmp_path, FORMULA), tmp_path / "raw")
    assert _csv_name(tmp_path / "raw") == FORMULA


def test_csv_safe_prefixes_formulas(tmp_path: Path) -> None:
    export_csv(_injected(tmp_path, FORMULA), tmp_path / "safe", safe=True)
    assert _csv_name(tmp_path / "safe") == "'" + FORMULA


def test_cli_csv_safe(tmp_path: Path) -> None:
    source = _injected(tmp_path, FORMULA)
    assert main(["export", str(source), "--to", "csv", "--csv-safe", str(tmp_path / "out")]) == 0
    assert _csv_name(tmp_path / "out").startswith("'=")
