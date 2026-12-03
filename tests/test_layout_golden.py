"""Field lists and levels against the official Guia Prático tables (plan item P1-2).

``tests/fixtures/guia_pratico_fields.yaml`` was taken from the text of the
official PDFs (see the header of that file), not from this library. Every
listed version of every register must match exactly, including the
hierarchical level. Before the fix this failed, for instance, for E116 and
E111 in 019 (NUM_PROC missing, IND_BENEFICIO leaked from 2027), K280 in 019
(truncated to 3 fields) and the level of C100 in 019-021 (1 instead of 2).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from sped.layouts import load_layout

GOLDEN = Path(__file__).parent / "fixtures" / "guia_pratico_fields.yaml"


def _cases() -> list[tuple[str, str, str, tuple[str, ...], int, str]]:
    document: dict[str, dict[str, list[dict[str, Any]]]] = yaml.safe_load(
        GOLDEN.read_text(encoding="utf-8")
    )
    cases = []
    for obrigacao, registers in document.items():
        for code, entries in registers.items():
            for entry in entries:
                for version in entry["versions"]:
                    cases.append(
                        (
                            obrigacao,
                            version,
                            code,
                            tuple(entry["fields"]),
                            int(entry["level"]),
                            entry["sources"][version],
                        )
                    )
    return cases


CASES = _cases()


def test_golden_covers_the_most_used_registers() -> None:
    icms = {code for ob, _v, code, *_ in CASES if ob == "efd_icmsipi"}
    contribuicoes = {code for ob, _v, code, *_ in CASES if ob == "efd_contribuicoes"}
    assert len(icms) >= 40
    assert len(contribuicoes) >= 15
    assert {"C100", "C170", "C190", "E110", "E111", "E116", "K200", "K280"} <= icms
    assert {"0110", "C100", "C170", "C175", "F100", "M100", "M210", "M610"} <= contribuicoes


@pytest.mark.parametrize(
    ("obrigacao", "cod_ver", "code", "fields", "level", "source"),
    CASES,
    ids=[f"{ob}-{ver}-{code}" for ob, ver, code, *_ in CASES],
)
def test_register_matches_guia_pratico(
    *,
    obrigacao: str,
    cod_ver: str,
    code: str,
    fields: tuple[str, ...],
    level: int,
    source: str,
) -> None:
    register = load_layout(cod_ver, obrigacao).register(code)
    assert register.field_names == fields, source
    assert register.level == level, source
