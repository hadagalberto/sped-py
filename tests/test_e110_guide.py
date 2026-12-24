"""E110 totals checked against the text of the official guide.

Oracle: Guia Prático EFD ICMS/IPI v3.2.4, E110 fields 02, 06, 11, 13 and 14
(pp. 227-228). The base is the hand-written 019 fixture: one entry (ICMS
180.00), exits of 360.00 and a consistent E110. Every expected value below was
worked out by hand from the guide, not from the library.
"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import pytest

from sped import load_layout, read, validate, write
from sped.analysis import recompute_apuracao
from sped.validation.totals import compute_icms_totals

BASE = Path(__file__).parent / "fixtures" / "real" / "efd_icmsipi_019_perfil_a.txt"
LAYOUT = load_layout("019")
E110 = "|E110|360,00|0,00|0,00|0,00|180,00|0,00|0,00|0,00|0,00|180,00|0,00|180,00|0,00|0,00|"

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


def _before(lines: Lines, prefix: str, new: Lines) -> Lines:
    index = next(i for i, line in enumerate(lines) if line.startswith(prefix))
    return lines[:index] + new + lines[index:]


def _record(code: str, **values: str) -> str:
    names = LAYOUT.register(code).field_names[1:]
    assert set(values) <= set(names)
    return f"|{code}|" + "|".join(values.get(name, "") for name in names) + "|"


def _e110_values(path: Path) -> list[tuple[Decimal, ...]]:
    names = (
        "VL_TOT_DEBITOS",
        "VL_TOT_CREDITOS",
        "VL_SLD_APURADO",
        "VL_ICMS_RECOLHER",
        "VL_SLD_CREDOR_TRANSPORTAR",
    )
    with read(path) as reader:
        return [
            tuple(Decimal(record.raw_get(name).replace(",", ".")) for name in names)
            for record in reader.by_type("E110")
        ]


def _totals(path: Path) -> tuple[Decimal, Decimal]:
    with read(path) as reader:
        totals = compute_icms_totals(reader.iter_records())
    return totals.debitos, totals.creditos


def _energy_bill(lines: Lines) -> Lines:
    header = _record(
        "C500",
        IND_OPER="0",
        IND_EMIT="1",
        COD_PART="F001",
        COD_MOD="06",
        COD_SIT="00",
        COD_CONS="01",
        NUM_DOC="77",
        DT_DOC="10012025",
        DT_E_S="10012025",
        VL_DOC="100,00",
        VL_FORN="100,00",
        VL_BC_ICMS="100,00",
        VL_ICMS="18,00",
    )
    detail = "|C590|000|1253|18,00|100,00|100,00|18,00|0,00|0,00|0,00||"
    lines = _before(lines, "|C990|", [header, detail])
    return _replace(
        lines,
        E110,
        E110.replace(
            "|180,00|0,00|0,00|0,00|0,00|180,00|0,00|180,00|",
            "|198,00|0,00|0,00|0,00|0,00|162,00|0,00|162,00|",
        ),
    )


def test_c590_follows_its_own_c500_and_not_the_last_c100(build: Build) -> None:
    """The last C100 of the file is an exit; the C500 after it is an entry."""
    path = build(
        lambda lines: _replace(_energy_bill(lines), "|E116|000|180,00", "|E116|000|162,00")
    )
    assert _totals(path) == (Decimal("360.00"), Decimal("198.00"))
    assert not [issue for issue in validate(path) if "E110" in issue.rule]


def test_late_entry_is_a_credit_and_late_exit_is_not_a_debit(build: Build) -> None:
    entry = build(lambda lines: _replace(lines, "|C100|0|1|F001|55|00|", "|C100|0|1|F001|55|01|"))
    assert _totals(entry) == (Decimal("360.00"), Decimal("180.00"))
    exits = build(lambda lines: _replace(lines, "|C100|1|0|C001|55|00|", "|C100|1|0|C001|55|01|"))
    assert _totals(exits) == (Decimal(0), Decimal("180.00"))


def test_transferred_debit_balance_changes_side(build: Build) -> None:
    """CFOP 1605 (entry) is a debit and CFOP 5605 (exit) is a credit."""
    received = build(lambda lines: _replace(lines, "|1102|", "|1605|"))
    assert _totals(received) == (Decimal("540.00"), Decimal(0))
    sent = build(lambda lines: _replace(lines, "|5102|", "|5605|"))
    assert _totals(sent) == (Decimal(0), Decimal("540.00"))


@pytest.mark.parametrize(
    ("deduction", "due", "carried"),
    [("100,00", "80,00", "0,00"), ("180,00", "0,00", "0,00"), ("200,00", "0,00", "20,00")],
)
def test_deduction_larger_than_the_balance_is_carried_over(
    build: Build, deduction: str, due: str, carried: str
) -> None:
    line = E110.replace(
        "|180,00|0,00|180,00|0,00|0,00|", f"|180,00|{deduction}|{due}|{carried}|0,00|"
    )
    path = build(lambda lines: _replace(lines, E110, line))
    assert [issue for issue in validate(path) if "E110" in issue.rule] == []
    assert _e110_values(recompute_apuracao(path)) == _e110_values(path)


def test_each_e110_only_sums_the_documents_of_its_e100(build: Build) -> None:
    """Entry on day 1-20 (credit 180.00), exits on day 21-31 (debit 360.00)."""

    def two_periods(lines: Lines) -> Lines:
        lines = [line for line in lines if not line.startswith(("|E100|", "|E110|", "|E116|"))]
        return _before(
            lines,
            "|E990|",
            [
                "|E100|01012025|20012025|",
                "|E110|0|0|0|0|180,00|0|0|0|0|0|0|0|180,00|0|",
                "|E100|21012025|31012025|",
                "|E110|360,00|0|0|0|0|0|0|0|180,00|180,00|0|180,00|0|0|",
                "|E116|000|180,00|10022025|046-2|||||012025|",
            ],
        )

    path = build(two_periods)
    assert [issue for issue in validate(path) if "E110" in issue.rule] == []
    assert _e110_values(recompute_apuracao(path)) == [
        (Decimal(0), Decimal(180), Decimal(0), Decimal(0), Decimal(180)),
        (Decimal(360), Decimal(0), Decimal(180), Decimal(180), Decimal(0)),
    ]
