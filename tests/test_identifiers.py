"""Identifiers keep their leading zeros; the alphanumeric CNPJ is accepted (P1-4).

Oracles:
- CNPJ ``00360305000104`` (Caixa Econômica Federal, a public registration),
  CEP ``01310100`` and CST ``000`` are identifiers whose leading zeros are part
  of the value; the official tables type them ``N`` only because they are
  digit strings.
- ``12ABC34501DE35`` is the valid alphanumeric CNPJ published by the Receita
  Federal as the example of the new format (IN RFB 2.229/2024). Worked by hand
  with value = ord(c) - 48 and the usual weights: the first check digit is
  r = 459 mod 11 = 8, DV = 11 - 8 = 3; the second is r = 424 mod 11 = 6,
  DV = 11 - 6 = 5. ``...DE36`` changes the second digit and must fail.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sped import read, validate
from sped.layouts import load_layout
from sped.validation.tables import valid_cnpj, valid_cpf

FIXTURES = Path(__file__).parent / "fixtures" / "real"
BASE = FIXTURES / "efd_icmsipi_019_perfil_a.txt"
CNPJ_021 = FIXTURES / "efd_icmsipi_021_cnpj_alfanumerico.txt"


@pytest.fixture
def leading_zeros(tmp_path: Path) -> Path:
    # Participant C001 only appears in an IND_EMIT=0 document, whose access
    # key carries the informant's own CNPJ, so changing it keeps the file valid.
    text = BASE.read_bytes().replace(b"77888999000181", b"00360305000104")
    path = tmp_path / "zeros.txt"
    path.write_bytes(text)
    return path


def test_identifier_fields_keep_leading_zeros(leading_zeros: Path) -> None:
    records = list(read(leading_zeros))
    participant = next(r for r in records if r.code == "0150" and r.get("COD_PART") == "C001")
    assert participant.get("CNPJ") == "00360305000104"
    assert participant.get("COD_PAIS") == "01058"
    assert participant.get("COD_MUN") == "3550308"
    company = next(r for r in records if r.code == "0005")
    assert company.get("CEP") == "01310100"
    analytic = next(r for r in records if r.code == "C190")
    assert analytic.get("CST_ICMS") == "000"
    assert analytic.get("CFOP") == "1102"
    item = next(r for r in records if r.code == "0200")
    assert item.get("TIPO_ITEM") == "00"
    assert validate(leading_zeros) == []


def test_quantities_and_values_stay_numeric() -> None:
    records = list(read(BASE))
    item = next(r for r in records if r.code == "C170")
    assert item.get("NUM_ITEM") == 1
    assert str(item.get("VL_ITEM")) == "1000.00"
    closing = next(r for r in records if r.code == "9999")
    assert closing.get("QTD_LIN") == 76


def test_is_code_classification() -> None:
    layout = load_layout("019")
    assert layout.register("0150").field("COD_PAIS").is_code
    assert layout.register("C190").field("CFOP").is_code
    assert layout.register("E116").field("MES_REF").is_code
    assert not layout.register("C170").field("NUM_ITEM").is_code
    assert not layout.register("C100").field("DT_DOC").is_code
    assert not layout.register("C100").field("VL_DOC").is_code


def test_alphanumeric_cnpj_check_digits() -> None:
    assert valid_cnpj("12ABC34501DE35") is True
    assert valid_cnpj("12ABC34501DE36") is False
    # Lowercase letters and letters in the check digits are not valid.
    assert valid_cnpj("12abc34501de35") is False
    assert valid_cnpj("12ABC34501DEA5") is False


def test_numeric_check_digit_vectors_still_pass() -> None:
    # 11.222.333/0001-81 and 111.444.777-35 are the textbook mod-11 examples.
    assert valid_cnpj("11222333000181") is True
    assert valid_cnpj("11222333000182") is False
    assert valid_cnpj("00360305000104") is True
    assert valid_cnpj("11111111111111") is False
    assert valid_cpf("11144477735") is True
    assert valid_cpf("11144477736") is False


def test_021_file_with_alphanumeric_cnpj_validates() -> None:
    record = next(iter(read(CNPJ_021)))
    assert record.get("CNPJ") == "12ABC34501DE35"
    assert validate(CNPJ_021) == []
