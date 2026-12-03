"""docs/LAYOUTS.md lists every bundled layout with its provenance (plan item P3-12)."""

from __future__ import annotations

from pathlib import Path

import pytest

from sped.layouts import OBRIGACOES, available_versions, load_layout

DOC = Path(__file__).resolve().parent.parent / "docs" / "LAYOUTS.md"
NAMES = {
    "efd_icmsipi": "EFD ICMS/IPI",
    "efd_contribuicoes": "EFD-Contribuições",
    "ecd": "ECD",
    "ecf": "ECF",
}


def _rows() -> dict[tuple[str, str], list[str]]:
    rows = {}
    for line in DOC.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 9 and cells[1].isdigit():
            rows[(cells[0], cells[1])] = cells
    return rows


@pytest.mark.parametrize(
    ("obrigacao", "cod_ver"),
    [(o, v) for o in OBRIGACOES for v in available_versions(o)],
)
def test_layout_row_matches_metadata(obrigacao: str, cod_ver: str) -> None:
    layout = load_layout(cod_ver, obrigacao)
    row = _rows()[(NAMES[obrigacao], cod_ver)]
    domains = sum(
        1
        for register in layout.registers.values()
        for field in register.fields
        if field.valid_values and field.name != "REG"
    )
    assert row[2] == layout.versao
    assert row[3] == f"{layout.valid_from} a {layout.valid_to}"
    assert row[4] == f"[{layout.source_date}]({layout.source_url})"
    assert row[5] == str(len(layout.registers))
    assert row[6] == str(sum(len(register.fields) for register in layout.registers.values()))
    assert row[7] == str(layout.gap_filled_fields)
    assert row[8] == str(domains)


def test_no_extra_rows() -> None:
    expected = {(NAMES[o], v) for o in OBRIGACOES for v in available_versions(o)}
    assert set(_rows()) == expected
