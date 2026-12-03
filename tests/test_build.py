"""Register builder by field name (plan item P3-10).

The oracle is the hand-written fixture: the C100 typed by hand in
``efd_icmsipi_019_perfil_a.txt`` must come out of the builder unchanged.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from sped import read, write
from sped.build import Register
from sped.layouts import load_layout

FIXTURE = Path(__file__).parent / "fixtures" / "real" / "efd_icmsipi_019_perfil_a.txt"


def _line(prefix: str) -> str:
    lines = FIXTURE.read_text(encoding="latin-1").splitlines()
    return next(line for line in lines if line.startswith(prefix))


def test_builds_the_hand_written_c100() -> None:
    register = Register(
        "C100",
        layout="019",
        IND_OPER="0",
        IND_EMIT="1",
        COD_PART="F001",
        COD_MOD="55",
        COD_SIT="00",
        SER="001",
        NUM_DOC="1234",
        CHV_NFE="35250144555666000181550010000012341123456786",
        DT_DOC=date(2025, 1, 15),
        DT_E_S=date(2025, 1, 20),
        VL_DOC=Decimal(1000),
        IND_PGTO="1",
        VL_DESC=0,
        VL_ABAT_NT=0,
        VL_MERC=Decimal("1000.00"),
        IND_FRT="0",
        VL_FRT=0,
        VL_SEG=0,
        VL_OUT_DA=0,
        VL_BC_ICMS=1000,
        VL_ICMS=180,
        VL_BC_ICMS_ST=0,
        VL_ICMS_ST=0,
        VL_IPI=0,
        VL_PIS=Decimal("16.5"),
        VL_COFINS=76,
        VL_PIS_ST=0,
        VL_COFINS_ST=0,
    )
    assert register.line() == _line("|C100|0|1|F001|")
    assert str(register) == register.line()
    assert register.code == "C100"
    assert len(register.values) == len(load_layout("019").register("C100").fields) - 1


def test_missing_fields_are_empty_and_names_are_normalised() -> None:
    expected = _line("|C190|000|5102|")
    register = Register(
        "C190",
        layout=load_layout("019"),
        cst_icms="000",
        CFOP="5102",
        ALIQ_ICMS=18,
        VL_OPR=2000,
        VL_BC_ICMS=2000,
        VL_ICMS=360,
        VL_BC_ICMS_ST=0,
        VL_ICMS_ST=0,
        VL_RED_BC=0,
        VL_IPI=0,
    )
    assert register.line() == expected
    assert register.values[-1] == ""  # COD_OBS not given


def test_writer_accepts_registers(tmp_path: Path) -> None:
    with read(FIXTURE) as reader:
        records = list(reader)
    rebuilt = [
        Register("0190", layout="019", UNID="UN", DESCR="UNIDADE")
        if record.code == "0190" and record.raw_get("UNID") == "UN"
        else record
        for record in records
    ]
    out = tmp_path / "out.txt"
    write(rebuilt, out, recompute=False)
    assert out.read_bytes() == FIXTURE.read_bytes()


def test_layout_rules_are_checked() -> None:
    # Guia Prático 3.1.7, registro 0000, campo 03 (COD_FIN): [0, 1].
    with pytest.raises(ValueError, match=r"0000\.03 \(COD_FIN\): valor '7' fora do domínio"):
        Register("0000", layout="019", COD_FIN="7")
    with pytest.raises(ValueError, match=r"C100\.10 \(DT_DOC\): data inválida '31022025'"):
        Register("C100", layout="019", DT_DOC="31022025")
    # check=False skips value checks.
    assert Register("0000", layout="019", check=False, COD_FIN="7").values[1] == "7"


def test_unknown_field_and_bad_types() -> None:
    with pytest.raises(KeyError, match="NAO_EXISTE"):
        Register("C190", layout="019", NAO_EXISTE="1")
    with pytest.raises(TypeError, match="float"):
        Register("C190", layout="019", check=False, VL_OPR=1.5)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="bool"):
        Register("C190", layout="019", check=False, VL_OPR=True)
    with pytest.raises(ValueError, match="sem casas decimais"):
        Register("C100", layout="019", check=False, NUM_DOC=Decimal("1.5"))
    with pytest.raises(ValueError, match=r"'\|'"):
        Register("0190", layout="019", check=False, UNID="A|B")


def test_repeated_mnemonic_is_refused() -> None:
    # EFD ICMS/IPI 020 C170 lists ALIQ_PIS twice (percent and quantity rates).
    with pytest.raises(KeyError, match="mais de uma vez"):
        Register("C170", layout="020", ALIQ_PIS=1)
