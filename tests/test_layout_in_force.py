"""SPED-VERSAO-001: COD_VER must be in force on 0000.DT_FIN.

Oracle: Guia Prático EFD ICMS/IPI v3.2.4, registro 0000 field 02 (p. 29).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sped import validate
from sped.factories import SyntheticOptions, write_synthetic


@pytest.mark.parametrize(
    ("cod_ver", "start", "end", "ok"),
    [
        ("019", "01012025", "31012025", True),
        ("019", "01122025", "31122025", True),
        ("019", "01012026", "31012026", False),  # last year's layout in January
        ("020", "01122025", "31122025", False),  # next year's layout in December
    ],
)
def test_layout_must_be_in_force(
    tmp_path: Path, cod_ver: str, start: str, end: str, ok: bool
) -> None:
    options = SyntheticOptions(cod_ver=cod_ver, dt_ini=start, dt_fin=end)
    issues = validate(write_synthetic(tmp_path / "efd.txt", options))
    assert [issue.rule for issue in issues] == ([] if ok else ["SPED-VERSAO-001"])


@pytest.mark.parametrize("cod_ver", [f"{number:03d}" for number in range(13, 22)])
def test_default_synthetic_file_is_in_force(tmp_path: Path, cod_ver: str) -> None:
    path = write_synthetic(tmp_path / "efd.txt", SyntheticOptions(cod_ver=cod_ver))
    assert validate(path) == []
