"""Lazy records and compiled validators (plan item P2-7).

The oracle is the reference implementation, :func:`validate_field` plus
:meth:`FieldDef.coerce`, applied field by field as the reader did before
P2-7. The compiled line patterns may only skip that work for lines it would
accept, so every check below compares the fast reader with the reference on
the same input: same messages in the same order, same converted values.
"""

from __future__ import annotations

import pickle
from dataclasses import FrozenInstanceError
from decimal import Decimal
from pathlib import Path

import pytest

from sped.core.reader import SpedParseError, parse_record, read, validate_field
from sped.core.types import Field, FieldDef, Layout, Record, RegisterDef
from sped.core.validators import RegisterPlan
from sped.layouts import available_versions, load_layout

REAL = Path(__file__).parent / "fixtures" / "real"


def _candidates(field: FieldDef) -> list[str]:
    size = max(field.size, 1)
    values = [
        "",
        "0",
        "00",
        "1",
        "-1",
        "-1,5",
        "1,5",
        "1,55",
        "1,555",
        "1.5",
        "1,",
        ",5",
        "1,2,3",
        "²",
        "١٢",
        "a",
        "A1",
        "01012024",
        "31022024",
        "29022024",
        "29022023",
        "00000000",
        "0101202",
        "010120245",
        "1" * size,
        "1" * (size + 1),
        "9" * (size - 1),
        "X" * size,
        "X" * (size + 1),
        "1" * max(size - field.dec - 1, 1) + "," + "1" * max(field.dec, 1),
        "1" * max(size - field.dec, 1) + "," + "1" * max(field.dec, 1),
    ]
    values.extend(field.valid_values[:4])
    values.extend(value + "0" for value in field.valid_values[:2])
    # Fields with one code per position (ECF 0010.FORMA_TRIB_PER).
    values.extend(value * size for value in field.valid_values[:2])
    values.append("".join(field.valid_values)[:size])
    return list(dict.fromkeys(values))


def _distinct_fields() -> list[FieldDef]:
    """One field of each distinct rule shape found in every bundled layout."""
    seen: dict[tuple[object, ...], FieldDef] = {}
    layouts = [
        load_layout(cod_ver, obrigacao)
        for obrigacao in ("efd_icmsipi", "efd_contribuicoes", "ecd", "ecf")
        for cod_ver in available_versions(obrigacao)
    ]
    for layout in layouts:
        for register in layout.registers.values():
            for field in register.fields[1:]:
                key = (
                    field.ftype,
                    field.size,
                    field.exact,
                    field.dec,
                    field.required,
                    field.valid_values,
                    field.is_date,
                    field.is_code,
                )
                seen.setdefault(key, field)
    return list(seen.values())


FIELDS = _distinct_fields()
REG = FieldDef(num=1, name="REG", ftype="C", size=4, exact=True, dec=0, required=True)


def _single(field: FieldDef) -> RegisterPlan:
    return RegisterPlan(RegisterDef("X999", "teste", 2, "1:N", (REG, field)))


def test_every_field_shape_is_covered() -> None:
    kinds = {(f.ftype, f.is_date, f.dec > 0, bool(f.valid_values)) for f in FIELDS}
    assert ("N", True, False, False) in kinds  # dates
    assert ("N", False, True, False) in kinds  # decimals
    assert ("N", False, False, True) in kinds  # numeric codes with a domain
    assert ("C", False, False, True) in kinds  # text with a domain
    assert len(FIELDS) > 100


@pytest.mark.parametrize("field", FIELDS, ids=lambda f: f"{f.name}-{f.ftype}{f.size}")
def test_compiled_field_matches_reference(field: FieldDef) -> None:
    plan = _single(field)
    for value in _candidates(field):
        reported: list[str] = []

        def report(_line: int, _code: str, message: str, sink: list[str] = reported) -> None:
            sink.append(message)

        record = plan.parse(7, "X999", (value,), "", report)
        expected = validate_field(field, value, line_no=7, code="X999")
        assert reported == ([] if expected is None else [expected]), value
        assert record.errors == tuple(reported), value
        assert record.get(field.name) == field.coerce(value), value
        assert record.values == ("X999", field.coerce(value)), value


def _reference_errors(layout: Layout, code: str, values: tuple[str, ...]) -> list[str]:
    register = layout.register(code)
    defs = register.fields[1:] if register.fields[0].name == "REG" else register.fields
    messages = []
    if len(values) != len(defs):
        messages.append(f"{code}: esperados {len(defs)} campos, encontrados {len(values)}")
    for definition, value in zip(defs, values, strict=False):
        message = validate_field(definition, value, code=code)
        if message is not None:
            messages.append(message)
    return messages


@pytest.mark.parametrize("path", sorted(REAL.glob("*.txt")), ids=lambda p: p.name)
def test_whole_files_match_reference(path: Path) -> None:
    reported: list[tuple[int, str]] = []
    with read(path, strict=False, on_issue=lambda n, _c, m: reported.append((n, m))) as reader:
        records = list(reader)
        layout = reader.layout
    expected: list[tuple[int, str]] = []
    for record in records:
        values = record.raw_values[1:]
        expected.extend(
            (record.line_no, message) for message in _reference_errors(layout, record.code, values)
        )
        first: dict[str, Field] = {}
        for field in record.fields:
            assert field.value == field.definition.coerce(field.raw)
            first.setdefault(field.definition.name, field)
        # A few registers repeat a mnemonic (C170 lists ALIQ_PIS twice):
        # get() returns the first one, as it always did.
        for name, field in first.items():
            assert record.get(name) == field.value
            assert record.raw_get(name) == field.raw
    assert reported == expected


def _broken_line(tmp_path: Path) -> Path:
    base = (REAL / "efd_icmsipi_019_perfil_a.txt").read_bytes()
    old = b"|15012025|20012025|1000,00|"
    assert base.count(old) == 1
    path = tmp_path / "broken.txt"
    # DT_E_S 31/02 (no such day) and VL_DOC with a dot.
    path.write_bytes(base.replace(old, b"|15012025|31022025|1000.00|"))
    return path


def test_broken_fields_keep_reference_messages(tmp_path: Path) -> None:
    path = _broken_line(tmp_path)
    reported: list[str] = []
    with read(path, strict=False, on_issue=lambda _n, _c, m: reported.append(m)) as reader:
        record = next(r for r in reader if r.code == "C100" and r.raw_get("NUM_DOC") == "1234")
    assert reported == [
        "C100.11 (DT_E_S): data inválida '31022025'",
        "C100.12 (VL_DOC): número inválido '1000.00'",
    ]
    assert record.errors == tuple(reported)
    assert [f.error for f in record.fields if f.error] == reported
    assert record.get("DT_E_S") == "31022025"  # left raw, as before


def test_strict_mode_raises_the_first_reference_message(tmp_path: Path) -> None:
    with pytest.raises(SpedParseError, match=r"DT_E_S\): data inválida"):
        list(read(_broken_line(tmp_path)))


def test_validate_fields_false_streams_without_field_checks(tmp_path: Path) -> None:
    path = _broken_line(tmp_path)
    reported: list[str] = []
    with read(path, validate_fields=False, on_issue=lambda _n, _c, m: reported.append(m)) as reader:
        records = list(reader)
    assert reported == []
    assert all(record.errors == () for record in records)
    checked = list(read(path, strict=False))
    assert [r.raw_values for r in records] == [r.raw_values for r in checked]
    assert [r.values for r in records] == [r.values for r in checked]


def test_wrong_field_count_is_reported_even_without_field_checks(tmp_path: Path) -> None:
    base = (REAL / "efd_icmsipi_019_perfil_a.txt").read_bytes()
    path = tmp_path / "short.txt"
    path.write_bytes(base.replace(b"|0001|0|", b"|0001|0|9|"))
    reported: list[str] = []
    handler = lambda _n, _c, m: reported.append(m)  # noqa: E731
    list(read(path, strict=False, validate_fields=False, on_issue=handler))
    assert reported == ["0001: esperados 1 campos, encontrados 2"]


def test_superscript_digit_is_not_a_number() -> None:
    # str.isdigit() accepts "²"; int("²") raises. Before P2-7 the reader
    # accepted the field and then crashed converting it.
    field = FieldDef(num=2, name="QTD", ftype="N", size=5, exact=False, dec=0)
    assert validate_field(field, "²", code="X999") == "X999.02 (QTD): valor numérico inválido '²'"
    assert field.coerce("²") == "²"


def test_lazy_and_eager_records_are_equal_and_immutable() -> None:
    layout = load_layout("019")
    values = ("0", "1", "F001", "55", "00", "001", "1234")
    lazy = parse_record(3, "C100", values + ("",) * 22, "", layout, strict=False)
    assert lazy is not None
    eager = Record(lazy.line_no, lazy.code, tuple(lazy.fields), lazy.raw)
    assert lazy == eager
    assert hash(lazy) == hash(eager)
    assert repr(lazy) == repr(eager)
    assert pickle.loads(pickle.dumps(lazy)) == lazy
    field = lazy.fields[1]
    assert field == Field(field.definition, field.raw, field.value, field.error)
    assert pickle.loads(pickle.dumps(field)) == field
    with pytest.raises(FrozenInstanceError):
        lazy.code = "C170"
    with pytest.raises(FrozenInstanceError):
        field.raw = "9"
    assert lazy.get("NUM_DOC") == "1234"
    assert lazy.get("num_doc") == "1234"  # normalised name, as Record.get documents
    assert lazy.get("NAO_EXISTE", "x") == "x"
    assert lazy.raw_get("VL_DOC", "-") == ""


def test_short_line_has_fewer_fields_like_before() -> None:
    layout = load_layout("019")
    record = parse_record(3, "C190", ("000", "5102"), "", layout, strict=False)
    assert record is not None
    assert [f.definition.name for f in record.fields] == ["REG", "CST_ICMS", "CFOP"]
    assert record.get("VL_OPR", Decimal(1)) == Decimal(1)
