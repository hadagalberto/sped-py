"""What `split_file` puts in each part, for an annual ECD split by month.

The parts were worked out by hand: a journal entry (I200) belongs to the month
of its DT_LCTO and carries its lines (I250); the monthly balance (I150) carries
its accounts (I155); registrations go to every part.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sped import load_layout, write
from sped.analysis import split_file
from sped.core.reader import SpedParseError
from sped.factories import SyntheticOptions, write_synthetic

LAYOUT = load_layout("009", "ecd")


def _lines(path: Path) -> list[str]:
    return [line for line in path.read_bytes().decode("latin-1").split("\r\n") if line]


def _balance(month: str, last_day: str) -> list[str]:
    account = "|I155|TESTE||0,00|D|10,00|10,00|0,00|D|"
    return [f"|I150|01{month}2020|{last_day}{month}2020|", account]


def _entry(number: str, day: str) -> list[str]:
    return [
        f"|I200|{number}|{day}|10,00|N||",
        f"|I250|TESTE||10,00|D||HIST {number}D||",
        f"|I250|TESTE||10,00|C||HIST {number}C||",
    ]


@pytest.fixture
def ledger(tmp_path: Path) -> Path:
    """January to March: every balance comes first, then the journal entries."""
    options = SyntheticOptions(obrigacao="ecd", cod_ver="009")
    path = write_synthetic(tmp_path / "ecd.txt", options)
    lines = [line for line in _lines(path) if not line.startswith(("|I150|", "|I155|"))]
    lines[0] = lines[0].replace("|31122020|", "|31032020|", 1)
    end = next(i for i, line in enumerate(lines) if line.startswith("|I990|"))
    lines[end:end] = [
        *_balance("01", "31"),
        *_balance("02", "29"),
        *_balance("03", "31"),
        *_entry("1", "10012020"),
        *_entry("2", "10022020"),
        *_entry("3", "10032020"),
        "|I350|31032020|",
        "|I355|TESTE||5,00|C|",
    ]
    end = next(i for i, line in enumerate(lines) if line.startswith("|J990|"))
    lines[end:end] = ["|J005|01032020|31032020|1||", "|J100|1|T||1|A|ATIVO|0,00|D|10,00|D||"]
    write(lines, path, layout=LAYOUT)
    return path


def test_entries_go_to_the_month_of_their_date(ledger: Path, tmp_path: Path) -> None:
    parts = [_lines(part) for part in split_file(ledger, tmp_path / "parts")]
    assert len(parts) == 3
    details = ("|I150|", "|I155|", "|I200|", "|I250|", "|I350|", "|I355|")
    found = [[line for line in part if line.startswith(details)] for part in parts]
    assert found[0] == [*_balance("01", "31"), *_entry("1", "10012020")]
    assert found[1] == [*_balance("02", "29"), *_entry("2", "10022020")]
    assert found[2] == [
        *_balance("03", "31"),
        *_entry("3", "10032020"),
        "|I350|31032020|",
        "|I355|TESTE||5,00|C|",
    ]


def test_children_never_lose_their_parent(ledger: Path, tmp_path: Path) -> None:
    parts = [_lines(part) for part in split_file(ledger, tmp_path / "parts")]
    assert [sum(line.startswith("|J005|") for line in part) for part in parts] == [0, 0, 1]
    assert [sum(line.startswith("|J100|") for line in part) for part in parts] == [0, 0, 1]


def test_block_without_data_is_opened_as_empty_and_in_order(ledger: Path, tmp_path: Path) -> None:
    parts = [_lines(part) for part in split_file(ledger, tmp_path / "parts")]
    assert [next(line for line in part if line.startswith("|J001|")) for part in parts] == [
        "|J001|1|",
        "|J001|1|",
        "|J001|0|",
    ]
    for part in parts:
        codes = [line.split("|")[1] for line in part]
        openers = [code for code in codes if code.endswith("001")]
        assert openers == ["0001", "C001", "I001", "J001", "9001"]


def test_a_line_that_would_be_lost_stops_the_split(ledger: Path, tmp_path: Path) -> None:
    lines = _lines(ledger)
    lines.insert(6, "|I999|x|")
    ledger.write_bytes(("\r\n".join(lines) + "\r\n").encode("latin-1"))
    with pytest.raises(SpedParseError, match="I999"):
        split_file(ledger, tmp_path / "parts")
    assert not list((tmp_path / "parts").glob("*.txt"))
