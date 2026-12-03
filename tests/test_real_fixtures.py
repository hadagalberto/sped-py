"""Hand-written files in the real format, one per obligation (plan item P2-9).

Nothing in ``tests/fixtures/real`` comes from :mod:`sped.factories`: the
lines were written from the official layout tables, and every x990, 9900,
9990 and 9999 count was worked out by hand (``test_hand_counts`` recounts
them with plain text processing). The ECF file is the exception in how it
was typed: its repetitive block openings and 9900 lines were assembled by a
short script, not by the library. The data is synthetic (CNPJ
11.222.333/0001-81 and CPFs 111.444.777-35 and 123.456.789-09 are the
check-digit examples, not real taxpayers). A wrong layout therefore makes
these tests fail instead of producing a matching wrong fixture.

``ecf_012_presumido_estrutura.txt`` is structural only: it carries the
header registers of Leiaute 12 (0000, 0010, 0020, 0030, 0930) and opens
every other block without data. The content blocks of a real ECF depend on
the dynamic tables of the PVA, so it is not a complete lucro presumido
return.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from sped import validate
from sped.core.reader import read
from sped.core.types import FieldDef
from sped.core.validators import validate_field
from sped.core.writer import write
from sped.layouts import _is_required, available_versions, load_layout

REAL = Path(__file__).parent / "fixtures" / "real"
FILES = sorted(REAL.glob("*.txt"))


def test_one_file_per_obligation() -> None:
    names = {path.name for path in FILES}
    assert len(names) >= 5
    for prefix in ("efd_icmsipi_019", "efd_icmsipi_020", "efd_contribuicoes_006", "ecd_009"):
        assert any(name.startswith(prefix) for name in names), prefix
    assert any(name.startswith("ecf_012") for name in names)


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_fixture_validates_without_issues(path: Path) -> None:
    issues = validate(path)
    assert [(i.rule, i.line_no, i.message) for i in issues] == []


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_fixture_uses_crlf_and_latin1(path: Path) -> None:
    data = path.read_bytes()
    assert data.endswith(b"\r\n")
    assert data.count(b"\n") == data.count(b"\r\n")
    data.decode("latin-1")


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_write_read_is_byte_identical(path: Path, tmp_path: Path) -> None:
    with read(path) as reader:
        records = list(reader)
        layout = reader.layout
    kept = tmp_path / "kept.txt"
    write(records, kept, recompute=False)
    assert kept.read_bytes() == path.read_bytes()
    # Recomputing the closings and totals gives the counts worked out by
    # hand, with the 9900 lines in file order.
    recomputed = tmp_path / "recomputed.txt"
    write(records, recomputed, layout=layout)
    assert recomputed.read_bytes() == path.read_bytes()


def _last_line(path: Path, code: str) -> list[str]:
    lines = path.read_text(encoding="latin-1").splitlines()
    return next(line for line in reversed(lines) if line.startswith(f"|{code}|")).split("|")


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_hand_counts(path: Path) -> None:
    """Recount every total with plain text processing, without the library."""
    lines = path.read_text(encoding="latin-1").splitlines()
    codes = [line.split("|")[1] for line in lines]
    assert int(_last_line(path, "9999")[2]) == len(lines)
    assert int(_last_line(path, "9990")[2]) == sum(code[0] == "9" for code in codes)
    # x990: lines of the block, opening and closing included.
    for line in lines:
        code, count = line.split("|")[1:3]
        if code.endswith("990") and code != "9990":
            assert int(count) == sum(c[0] == code[0] for c in codes), code
    # 9900: one line per register code, with its number of lines.
    listed = {
        fields[2]: int(fields[3])
        for fields in (line.split("|") for line in lines)
        if fields[1] == "9900"
    }
    assert listed == {code: codes.count(code) for code in dict.fromkeys(codes)}


def test_old_020_layout_fails_on_c001(tmp_path: Path) -> None:
    """The acceptance check of P2-9: the layout of commit 525550c listed C001
    with REG only (IND_MOV was lost in extraction). The factories built
    their files from that layout, so the suite stayed green; the
    hand-written file does not."""
    layout = load_layout("020")
    c001 = layout.register("C001")
    broken = dataclasses.replace(
        layout,
        registers={**layout.registers, "C001": dataclasses.replace(c001, fields=c001.fields[:1])},
    )
    reported: list[tuple[str, str]] = []
    path = REAL / "efd_icmsipi_020_minimal.txt"
    with read(
        path, layout=broken, strict=False, on_issue=lambda _n, c, m: reported.append((c, m))
    ) as reader:
        list(reader)
    assert ("C001", "C001: esperados 0 campos, encontrados 1") in reported


# Obligation column (Obrig / Obrigatório) of each guide.


@pytest.mark.parametrize(
    ("obrig", "required"),
    [
        ("O", True),  # EFD ICMS/IPI
        ("O*", True),
        ("O O", True),
        ("OC", False),
        ("OC OC", False),
        ("N", False),
        ("S", True),  # EFD-Contribuições, Guia 1.35 p. 66
        ("Sim", True),  # ECD and ECF
        ("S im", True),
        ("Não", False),
        ("OC Deve ser preenchido caso o campo POSSUI_CEBAS for igual a 'S - Sim'", False),
    ],
)
def test_obligation_column(obrig: str, required: bool) -> None:
    assert _is_required(obrig) is required


def test_contribuicoes_0000_obligations() -> None:
    # Guia Prático EFD-Contribuições 1.35, registro 0000 (p. 66): CNPJ is "S",
    # SUFRAMA is "N".
    register = load_layout("006", "efd_contribuicoes").register("0000")
    assert register.field("CNPJ").required
    assert not register.field("SUFRAMA").required


def test_ecf_0020_cebas_is_conditional() -> None:
    # Manual do Leiaute 12 da ECF, registro 0020: CEBAS is filled only when
    # POSSUI_CEBAS is "S".
    cebas = load_layout("0012", "ecf").register("0020").field("CEBAS")
    assert not cebas.required
    assert cebas.conditional


# Zero balances may carry either indicator.


def _with_i155(tmp_path: Path, old: bytes, new: bytes) -> Path:
    data = (REAL / "ecd_009_diario_geral.txt").read_bytes()
    assert data.count(old) == 1
    path = tmp_path / "ecd.txt"
    path.write_bytes(data.replace(old, new))
    return path


def test_zero_final_balance_accepts_d(tmp_path: Path) -> None:
    # ECD Leiaute 9 (maio 2026), I155 p. 135: a zero balance may be "D" or
    # "C". The fixture uses "C"; "D" is equally valid.
    path = _with_i155(tmp_path, b"|500,00|500,00|0,00|C|", b"|500,00|500,00|0,00|D|")
    assert [i.message for i in validate(path)] == []


def test_nonzero_balance_with_wrong_indicator_is_reported(tmp_path: Path) -> None:
    path = _with_i155(tmp_path, b"|0,00|1000,00|1000,00|C|", b"|0,00|1000,00|1000,00|D|")
    issues = validate(path)
    assert [(i.line_no, i.code) for i in issues] == [(19, "I155")]
    assert "IND_DC_FIN" in issues[0].message


# Fields made of one code per period (ECF 0010.FORMA_TRIB_PER, MES_BAL_RED).


def _ecf_0010(name: str) -> FieldDef:
    return load_layout("0012", "ecf").register("0010").field(name)


@pytest.mark.parametrize("cod_ver", available_versions("ecf"))
def test_per_position_fields_in_every_ecf_version(cod_ver: str) -> None:
    register = load_layout(cod_ver, "ecf").register("0010")
    assert register.field("FORMA_TRIB_PER").per_position
    assert register.field("MES_BAL_RED").per_position
    assert validate_field(register.field("FORMA_TRIB_PER"), "PPPP", code="0010") is None
    assert validate_field(register.field("MES_BAL_RED"), "000000000000", code="0010") is None


def test_forma_trib_per_is_one_code_per_quarter() -> None:
    # Manual do Leiaute 12 da ECF p. 72: "no formato XXXX onde X é igual a"
    # 0, R, P, A, E or S.
    field = _ecf_0010("FORMA_TRIB_PER")
    assert field.per_position
    assert field.size == 4
    for value in ("PPPP", "RRRR", "0PPP", "RPAS"):
        assert validate_field(field, value, code="0010") is None, value
    for value in ("P", "PPP", "PPPPP", "PPPX", "pppp"):
        assert validate_field(field, value, code="0010") is not None, value


def test_mes_bal_red_is_one_code_per_month() -> None:
    # Manual do Leiaute 12 da ECF p. 73: "formato XXXXXXXXXXXX", 0, E or B.
    field = _ecf_0010("MES_BAL_RED")
    assert field.per_position
    assert validate_field(field, "EEEBBB000000", code="0010") is None
    assert validate_field(field, "EEEBBB00000", code="0010") is not None
    assert validate_field(field, "EEEBBB00000R", code="0010") is not None


def test_single_code_fields_are_not_per_position() -> None:
    assert not _ecf_0010("FORMA_APUR").per_position
    assert not _ecf_0010("OPT_REFIS").per_position
    plain = FieldDef(1, "X", "C", 4, False, 0, "", valid_values=("0", "1"))
    assert not plain.per_position


# Domains copied from another field's note (EFD ICMS/IPI 013-019).


@pytest.mark.parametrize(
    ("cod_ver", "code", "name", "value"),
    [
        # Guia Prático 3.1.7, registro 1105, campo 05: a 44-digit key, no domain.
        ("019", "1105", "CHV_NFE", "35250111222333000181550010000000011876543213"),
        # Registro 0600, campo 04: the cost-centre name, free text.
        ("019", "0600", "CCUS", "CENTRO DE CUSTO"),
        # Registro K010, campo 02: "2 - Leiaute restrito aos saldos de estoque".
        ("019", "K010", "IND_TP_LEIAUTE", "2"),
        ("018", "G110", "DT_INI", "01012024"),
        ("016", "E510", "CFOP", "5102"),
        ("014", "D190", "CFOP", "5102"),
        ("013", "H005", "DT_INV", "31122023"),
    ],
)
def test_no_domain_borrowed_from_another_note(
    cod_ver: str, code: str, name: str, value: str
) -> None:
    field = load_layout(cod_ver).register(code).field(name)
    assert field.valid_values == ()
    assert validate_field(field, value, code=code) is None


def test_domains_have_plain_codes() -> None:
    """Every published domain is a list of plain codes that fit the field."""
    problems = []
    for obrigacao in ("efd_icmsipi", "efd_contribuicoes", "ecd", "ecf"):
        for cod_ver in available_versions(obrigacao):
            for register in load_layout(cod_ver, obrigacao).registers.values():
                for field in register.fields:
                    for value in field.valid_values:
                        fits = not field.size or (
                            len(value) == field.size if field.exact else len(value) <= field.size
                        )
                        if not value.replace(".", "").isalnum() or not fits or field.is_date:
                            problems.append((obrigacao, cod_ver, register.code, field.name, value))
    assert problems == []


@pytest.mark.parametrize(
    ("obrigacao", "cod_ver", "code", "name", "value"),
    [
        # Guia 3.0.1, 1500.COD_CONS: [“01”, “02”, “03 with a closing single quote, ...].
        ("efd_icmsipi", "013", "1500", "COD_CONS", "03"),
        # Guia 3.0.7, 1900.IND_APUR_ICMS: [“3”, “4”, “5”. “6”, “7”, “8”].
        ("efd_icmsipi", "016", "1900", "IND_APUR_ICMS", "5"),
        ("efd_icmsipi", "016", "1900", "IND_APUR_ICMS", "6"),
        # D100.COD_MOD: [07, 08, 8B, 09, 10, 11, 26, 27, 57, 63 e 67].
        ("efd_icmsipi", "013", "D100", "COD_MOD", "67"),
        # 1975.ALIQ_IMP_BASE is a decimal: "3,50" is one of its rates.
        ("efd_icmsipi", "014", "1975", "ALIQ_IMP_BASE", "3,50"),
        # ECF 010, X485: the dates were printed with the format "DDMMAAAA".
        ("ecf", "0010", "X485", "DT_INI_PORT_CEBAS", "01012024"),
    ],
)
def test_guide_typography_is_not_part_of_the_domain(
    obrigacao: str, cod_ver: str, code: str, name: str, value: str
) -> None:
    field = load_layout(cod_ver, obrigacao).register(code).field(name)
    assert validate_field(field, value, code=code) is None
