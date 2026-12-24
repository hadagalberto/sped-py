"""Mandatory fields of a document depend on its situation (COD_SIT).

Oracle: Guia Prático EFD ICMS/IPI v3.2.4, exceptions of C100 (pp. 63-64),
C500, C800, D100, D400 and D500, and the "Entr."/"Saída" columns of the field
tables. The base file is the hand-written 019 fixture; every key is synthetic.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest

from sped import load_layout, read, validate, write
from sped.core.reader import parse_record

BASE = Path(__file__).parent / "fixtures" / "real" / "efd_icmsipi_019_perfil_a.txt"
LAYOUT = load_layout("019")
KEY = "35250111222333000181550010000000021876543210"


def _values(code: str, given: Mapping[str, str]) -> tuple[str, ...]:
    names = [name for name in LAYOUT.register(code).field_names if name != "REG"]
    assert set(given) <= set(names)
    return tuple(given.get(name, "") for name in names)


def _messages(code: str, given: Mapping[str, str]) -> list[str]:
    found: list[str] = []
    parse_record(
        1,
        code,
        _values(code, given),
        "",
        LAYOUT,
        strict=False,
        on_issue=lambda _line, _code, message: found.append(message),
    )
    return found


ISSUED = {"IND_OPER": "1", "IND_EMIT": "0", "NUM_DOC": "2"}


@pytest.mark.parametrize(
    ("code", "given"),
    [
        *(
            ("C100", {**ISSUED, "COD_MOD": "55", "COD_SIT": situation})
            for situation in ("02", "03", "04", "05")
        ),
        *(
            ("D100", {**ISSUED, "COD_MOD": "57", "COD_SIT": situation})
            for situation in ("02", "03", "04", "05")
        ),
        ("C500", {**ISSUED, "COD_MOD": "66", "COD_SIT": "02", "DT_DOC": "10012025"}),
        ("D500", {**ISSUED, "COD_MOD": "22", "COD_SIT": "03", "DT_DOC": "10012025"}),
        ("D400", {"COD_MOD": "18", "COD_SIT": "02", "NUM_DOC": "2"}),
        *(
            (
                "C100",
                {
                    **ISSUED,
                    "COD_PART": "C001",
                    "COD_MOD": "55",
                    "COD_SIT": situation,
                    "DT_DOC": "10012025",
                },
            )
            for situation in ("06", "07", "08")
        ),
    ],
)
def test_reduced_documents_only_need_the_fields_of_their_exception(
    code: str, given: dict[str, str]
) -> None:
    assert _messages(code, given) == []
    # A field that the exception keeps is still mandatory.
    without_number = {name: value for name, value in given.items() if name != "NUM_DOC"}
    assert [message for message in _messages(code, without_number) if "NUM_DOC" in message]


def test_regular_document_still_needs_every_mandatory_field() -> None:
    messages = _messages("C100", {**ISSUED, "COD_MOD": "55", "COD_SIT": "00"})
    for name in ("COD_PART", "DT_DOC", "VL_DOC", "IND_PGTO", "IND_FRT"):
        assert any(f"({name})" in message for message in messages), name


def test_nfcom_under_special_regime_still_needs_its_series() -> None:
    """D700 exception 1 (p. 215) keeps SER, which the D700 table marks "O"."""
    given = {**ISSUED, "COD_MOD": "62", "COD_SIT": "08", "DT_DOC": "10012025"}
    assert _messages("D700", {**given, "SER": "1"}) == []
    assert any("(SER)" in message for message in _messages("D700", given))


def test_date_of_exit_is_mandatory_only_for_entries() -> None:
    given = {**ISSUED, "COD_MOD": "55", "COD_SIT": "00"}
    assert not any("DT_E_S" in message for message in _messages("C100", given))
    assert any("DT_E_S" in message for message in _messages("C100", {**given, "IND_OPER": "0"}))


def test_nfce_has_no_participant() -> None:
    given = {**ISSUED, "COD_MOD": "65", "COD_SIT": "00"}
    assert not any("COD_PART" in message for message in _messages("C100", given))


def test_file_with_a_cancelled_nfe_is_valid_and_readable(tmp_path: Path) -> None:
    lines: list[str | tuple[str, tuple[str, ...]]] = []
    for line in BASE.read_bytes().decode("latin-1").split("\r\n"):
        if line.startswith("|C990|"):
            cancelled = {**ISSUED, "COD_MOD": "55", "COD_SIT": "02", "SER": "001", "CHV_NFE": KEY}
            lines.append(("C100", _values("C100", cancelled)))
        if line:
            lines.append(line)
    path = tmp_path / "cancelled.txt"
    write(lines, path, layout=LAYOUT)
    assert validate(path) == []
    with read(path) as reader:
        assert sum(1 for _ in reader.by_type("C100")) == 3
