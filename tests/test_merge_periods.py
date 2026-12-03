"""Monthly obligations cannot be merged across months (plan item P2-6).

Oracles: Guia Prático EFD ICMS/IPI 3.1.7, registro 0000 campo 05 (p. 29):
DT_FIN "pertence ao mesmo mês/ano da data informada no campo DT_INI";
Guia Prático EFD-Contribuições 1.35, registro 0000 campos 06 e 07 (p. 68):
same month/year, first and last day of the month unless IND_SIT_ESP is
filled. The base file is the hand-written 019 fixture (January 2025).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sped import validate
from sped.analysis import PeriodError, merge_files
from sped.cli import main
from sped.factories.synthetic import SyntheticOptions, write_synthetic

BASE = Path(__file__).parent / "fixtures" / "real" / "efd_icmsipi_019_perfil_a.txt"
HEADER = b"|0000|019|0|01012025|31012025|"


def _with_period(tmp_path: Path, name: str, start: bytes, end: bytes) -> Path:
    data = BASE.read_bytes()
    assert data.count(HEADER) == 1
    path = tmp_path / name
    path.write_bytes(data.replace(HEADER, b"|0000|019|0|" + start + b"|" + end + b"|"))
    return path


def test_two_month_file_reports_periodo(tmp_path: Path) -> None:
    path = _with_period(tmp_path, "jan-fev.txt", b"01012025", b"28022025")
    issues = [issue for issue in validate(path) if issue.rule == "SPED-PERIODO-001"]
    assert len(issues) == 1
    assert issues[0].line_no == 1
    assert "mesmo mês" in issues[0].message


def test_reversed_period_reports_periodo(tmp_path: Path) -> None:
    path = _with_period(tmp_path, "reversed.txt", b"31012025", b"01012025")
    assert "SPED-PERIODO-001" in {issue.rule for issue in validate(path)}


def test_icms_partial_month_is_accepted(tmp_path: Path) -> None:
    # Start of activities on 15/01: the ICMS guide allows another first day
    # and has no field that says so, so only the month is checked.
    path = _with_period(tmp_path, "inicio.txt", b"15012025", b"31012025")
    assert "SPED-PERIODO-001" not in {issue.rule for issue in validate(path)}


def test_merge_january_and_february_icms_raises(tmp_path: Path) -> None:
    january = BASE
    february = _with_period(tmp_path, "fev.txt", b"01022025", b"28022025")
    with pytest.raises(PeriodError, match="mensal"):
        merge_files([january, february], tmp_path / "acumulado.txt")
    assert not (tmp_path / "acumulado.txt").exists()


def test_merge_cli_exits_2_for_two_months(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    february = _with_period(tmp_path, "fev.txt", b"01022025", b"28022025")
    target = tmp_path / "acumulado.txt"
    assert main(["merge", str(BASE), str(february), "-o", str(target)]) == 2
    assert "mensal" in capsys.readouterr().err


def test_merge_same_month_parts_is_allowed(tmp_path: Path) -> None:
    first = write_synthetic(tmp_path / "jan-1.txt", SyntheticOptions())
    second = write_synthetic(tmp_path / "jan-2.txt", SyntheticOptions(participant="CLIENTE002"))
    merged = merge_files([first, second], tmp_path / "jan.txt")
    assert validate(merged) == []


def test_merging_a_file_with_itself_reports_duplicates(tmp_path: Path) -> None:
    # Same month, so merge is allowed, but every C100 is now there twice.
    merged = merge_files([BASE, BASE], tmp_path / "jan.txt")
    rules = [issue.rule for issue in validate(merged)]
    assert rules.count("SPED-DUP-C100-001") == 2


def test_contribuicoes_months_and_days(tmp_path: Path) -> None:
    options = SyntheticOptions(obrigacao="efd_contribuicoes", cod_ver="006")
    january = write_synthetic(tmp_path / "jan.txt", options)
    assert validate(january) == []
    text = january.read_bytes()
    # 2020 is the first year of layout 006 (synthetic period 01/01-31/01/2020).
    period = b"|01012020|31012020|"
    assert text.count(period) == 1
    february = tmp_path / "fev.txt"
    february.write_bytes(text.replace(period, b"|01022020|29022020|"))
    with pytest.raises(PeriodError):
        merge_files([january, february], tmp_path / "acumulado.txt")
    # Without IND_SIT_ESP the period must start on day 1 and end on the last day.
    partial = tmp_path / "parcial.txt"
    partial.write_bytes(text.replace(period, b"|01012020|30012020|"))
    issues = [issue for issue in validate(partial) if issue.rule == "SPED-PERIODO-001"]
    assert len(issues) == 1
    assert "último dia" in issues[0].message


def test_ecd_still_merges_across_months(tmp_path: Path) -> None:
    options = SyntheticOptions(obrigacao="ecd", cod_ver="009")
    first = write_synthetic(tmp_path / "ecd-1.txt", options)
    second = write_synthetic(tmp_path / "ecd-2.txt", options)
    merged = merge_files([first, second], tmp_path / "ecd.txt")
    assert validate(merged) == []
