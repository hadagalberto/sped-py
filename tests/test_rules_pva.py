"""PVA-level rules of plan item P2-5, against hand-written vectors.

Oracles (none of the expected values comes from this library):

- The base file is ``tests/fixtures/real/efd_icmsipi_019_perfil_a.txt``,
  written by hand: its access keys, IEs and municipality codes are valid,
  and each C100 total equals its single C190 (180,00 and 360,00 of ICMS).
- The seven mutations are the evidence listed in the plan: each one turned
  a valid file into one that ``sped validate`` still accepted.
- IE examples are the ones published on the SINTEGRA "Conferência de
  Inscrições Estaduais" pages (http://www.sintegra.gov.br/insc_est.html),
  one per UF; changing the last check digit must make them invalid.
- Access-key check digits are worked by hand in the comments below.
- 3550308 is São Paulo and 5300108 is Brasília in the IBGE table; 3550309
  is not an IBGE code; 9999999 is the code the Guia Prático (0150, campo 08)
  allows for a participant abroad.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sped import validate
from sped.validation.documents import key_problem, nfe_key_check_digit
from sped.validation.ie import SUPPORTED_UFS, valid_ie
from sped.validation.tables import ibge_code_of_uf, municipios, uf_by_ibge_prefix

BASE = Path(__file__).parent / "fixtures" / "real" / "efd_icmsipi_019_perfil_a.txt"

# Line 13 of the base file: C100 of a purchase from participant F001
# (CNPJ 44555666000181), key 3525 01 44555666000181 55 001 000001234 1 12345678 6.
C100_IN = (
    b"|C100|0|1|F001|55|00|001|1234|35250144555666000181550010000012341123456786|"
    b"15012025|20012025|1000,00|1|0,00|0,00|1000,00|0|0,00|0,00|0,00|1000,00|180,00|"
)


def _mutate(tmp_path: Path, old: bytes, new: bytes, *, count: int = 1) -> Path:
    data = BASE.read_bytes()
    assert data.count(old) == count, old
    path = tmp_path / "mutated.txt"
    path.write_bytes(data.replace(old, new))
    return path


def _rules(path: Path) -> set[str]:
    return {issue.rule for issue in validate(path)}


def test_base_fixture_is_valid() -> None:
    assert validate(BASE) == []


# --- the seven mutations of the plan ----------------------------------------


def test_c100_icms_differs_from_c190_sum(tmp_path: Path) -> None:
    # C100.VL_ICMS 190,00 while its only C190 has 180,00.
    path = _mutate(tmp_path, C100_IN, C100_IN.replace(b"1000,00|180,00|", b"1000,00|190,00|"))
    issues = [i for i in validate(path) if i.rule == "SPED-TOT-ICMS-C100-001"]
    assert len(issues) == 1
    assert "VL_ICMS" in issues[0].message
    assert issues[0].line_no == 13


def test_access_key_with_wrong_check_digit(tmp_path: Path) -> None:
    path = _mutate(tmp_path, b"1123456786|", b"1123456787|")
    assert "SPED-CHV-001" in _rules(path)


def test_access_key_cnpj_differs_from_participant(tmp_path: Path) -> None:
    # Positions 7-20 of the key replaced by C001's CNPJ; F001 is the emitter.
    path = _mutate(
        tmp_path,
        b"35250144555666000181550010000012341123456786",
        b"35250177888999000181550010000012341123456786",
    )
    rules = _rules(path)
    assert "SPED-CHV-002" in rules
    # The plan allows SPED-CHV-001 here too, but this change keeps the DV:
    # every one of the first 8 CNPJ digits grows by 3, and their weights
    # (positions 7-14 from the left) are 6, 5, 4, 3, 2, 9, 8, 7, which add to
    # 44, so the sum grows by 132 = 12 * 11 and the remainder is unchanged.
    assert "SPED-CHV-001" not in rules


def test_entry_date_after_period_end(tmp_path: Path) -> None:
    # DT_E_S 12/02/2025 after 0000.DT_FIN 31/01/2025.
    path = _mutate(tmp_path, b"|15012025|20012025|", b"|15012025|12022025|")
    issues = [i for i in validate(path) if i.rule == "SPED-DT-001"]
    assert [i.line_no for i in issues] == [13]
    assert "DT_E_S" in issues[0].message


def test_duplicate_document(tmp_path: Path) -> None:
    line = next(raw for raw in BASE.read_bytes().split(b"\r\n") if raw.startswith(b"|C100|0|1|"))
    path = _mutate(tmp_path, line + b"\r\n", line + b"\r\n" + line + b"\r\n")
    issues = [i for i in validate(path) if i.rule == "SPED-DUP-C100-001"]
    assert [i.line_no for i in issues] == [14]
    assert "linha 13" in issues[0].message


def test_sp_ie_with_wrong_check_digit(tmp_path: Path) -> None:
    path = _mutate(tmp_path, b"|SP|110042490114|", b"|SP|110042490115|")
    issues = [i for i in validate(path) if i.rule == "SPED-TAB-IE-001"]
    assert [i.code for i in issues] == ["0000"]


def test_municipality_not_in_ibge_table(tmp_path: Path) -> None:
    path = _mutate(tmp_path, b"|223344551011|3550308|", b"|223344551011|3550309|")
    issues = [i for i in validate(path) if i.rule == "SPED-TAB-MUN-001"]
    assert [(i.code, i.line_no) for i in issues] == [("0150", 5)]


# --- further key, date and registration vectors -----------------------------


def test_key_month_after_document_month(tmp_path: Path) -> None:
    # Key generated in 01/2025 for a document dated 31/12/2024.
    path = _mutate(tmp_path, b"|15012025|20012025|", b"|31122024|20012025|")
    assert "SPED-CHV-003" in _rules(path)


def test_own_key_uf_must_match_0000(tmp_path: Path) -> None:
    # Own-issue key (second C100, CNPJ 11222333000181) moved from SP (35) to
    # RJ (33). The DV is redone by hand: over 43 digits the weights cycle
    # 2..9 from the right, so the second digit from the left has weight
    # 2 + 41 % 8 = 3. Changing it from 5 to 3 lowers the sum by 2 * 3 = 6.
    # The original DV 3 means remainder 8; the new remainder is 2 and the
    # new DV is 11 - 2 = 9.
    path = _mutate(
        tmp_path,
        b"35250111222333000181550010000000011876543213",
        b"33250111222333000181550010000000011876543219",
    )
    rules = _rules(path)
    assert "SPED-CHV-004" in rules
    assert "SPED-CHV-001" not in rules


def test_key_number_must_match_num_doc(tmp_path: Path) -> None:
    path = _mutate(tmp_path, b"|C100|0|1|F001|55|00|001|1234|", b"|C100|0|1|F001|55|00|001|1235|")
    issues = [i for i in validate(path) if i.rule == "SPED-CHV-005"]
    assert len(issues) == 1
    assert "NUM_DOC 1235" in issues[0].message


def test_entry_before_issue(tmp_path: Path) -> None:
    path = _mutate(tmp_path, b"|15012025|20012025|", b"|15012025|14012025|")
    assert "SPED-DT-002" in _rules(path)


def test_participant_abroad_may_use_9999999(tmp_path: Path) -> None:
    path = _mutate(tmp_path, b"|223344551011|3550308|", b"||9999999|")
    assert "SPED-TAB-MUN-001" not in _rules(path)


def test_cancelled_document_is_not_totalled(tmp_path: Path) -> None:
    # COD_SIT 02 (cancelado): the C100 totals are not compared with C190.
    changed = C100_IN.replace(b"|55|00|001|", b"|55|02|001|").replace(b"|180,00|", b"|190,00|")
    path = _mutate(tmp_path, C100_IN, changed)
    assert "SPED-TOT-ICMS-C100-001" not in _rules(path)


# --- hand-written vectors for the building blocks ---------------------------


def test_access_key_check_digit_by_hand() -> None:
    # Weights run 2, 3, ..., 9, 2, ... from the right, so a lone digit in the
    # last position has weight 2. Sum 2 -> remainder 2 -> DV 11 - 2 = 9.
    assert nfe_key_check_digit("0" * 42 + "1") == 9
    # Sum 10 -> remainder 10 -> DV 1.
    assert nfe_key_check_digit("0" * 42 + "5") == 1
    # Sum 0 -> remainder 0 -> DV 0; a remainder of 1 also gives 0: the digit
    # in the 10th position from the right has weight 2 + 9 % 8 = 3, and
    # 4 * 3 = 12 -> remainder 1 -> DV 0.
    assert nfe_key_check_digit("0" * 43) == 0
    assert nfe_key_check_digit("0" * 33 + "4" + "0" * 9) == 0
    assert key_problem("0" * 42 + "19") is None
    assert key_problem("0" * 42 + "18") is not None
    assert key_problem("0" * 43) is not None
    assert key_problem("0" * 42 + "1X") is not None


def test_access_key_with_alphanumeric_cnpj_is_only_length_checked() -> None:
    assert key_problem("3527" + "01" + "12ABC34501DE35" + "55001000000001100000001" + "0") is None


#: (UF, IE, position of a check digit). The SP rural IE (P + 8 digits + DV
#: + 3 digits) has its only check digit at position 9.
IE_EXAMPLES = [
    ("SP", "110042490114", -1),
    ("SP", "P011004243002", 9),
    ("MG", "0623079040081", -1),
    ("RJ", "99999993", -1),
    ("RS", "2243658792", -1),
    ("PR", "1234567850", -1),
    ("SC", "251040852", -1),
    ("BA", "12345663", -1),
    ("BA", "61234557", -1),
    ("BA", "100000306", -1),
]


@pytest.mark.parametrize(("uf", "ie", "dv"), IE_EXAMPLES)
def test_sintegra_examples_are_valid(uf: str, ie: str, dv: int) -> None:
    assert valid_ie(uf, ie) is True


@pytest.mark.parametrize(("uf", "ie", "dv"), IE_EXAMPLES)
def test_changed_check_digit_is_invalid(uf: str, ie: str, dv: int) -> None:
    chars = list(ie)
    chars[dv] = str((int(chars[dv]) + 1) % 10)
    assert valid_ie(uf, "".join(chars)) is False


def test_ie_shape_errors_and_unsupported_ufs() -> None:
    assert valid_ie("SP", "11004249011") is False  # 11 digits
    assert valid_ie("SP", "P01100424300") is False  # rural with 11 digits
    assert valid_ie("MG", "062307904008A") is False
    assert valid_ie("RJ", "9999999") is False
    assert valid_ie("RS", "224365879") is False
    assert valid_ie("PR", "123456785") is False
    assert valid_ie("SC", "25104085") is False
    assert valid_ie("BA", "1234566") is False
    assert valid_ie("sp", " 110042490114 ") is True
    assert valid_ie("MT", "130000019") is None
    assert {"SP", "MG", "RJ", "RS", "PR", "SC", "BA"} == SUPPORTED_UFS


def test_unsupported_uf_is_reported_once_as_warning(tmp_path: Path) -> None:
    # Both participants move to Cuiabá (MT, 5103403): their IEs are not
    # checked, and the warning names the UF once.
    path = _mutate(tmp_path, b"|3550308||RUA", b"|5103403||RUA", count=2)
    issues = [i for i in validate(path) if i.rule == "SPED-TAB-IE-002"]
    assert len(issues) == 1
    assert issues[0].severity.value == "warning"
    assert "MT" in issues[0].message


def test_ibge_tables() -> None:
    table = municipios()
    assert table["3550308"] == "SP"
    assert table["5300108"] == "DF"
    assert "3550309" not in table
    assert len(table) >= 5570
    assert uf_by_ibge_prefix()["35"] == "SP"
    assert ibge_code_of_uf()["RJ"] == "33"
