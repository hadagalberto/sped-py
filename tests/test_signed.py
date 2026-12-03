"""Signed SPED files (plan item P1-3).

The PVA/ReceitanetBX signer appends a binary block after the ``|9999|n|``
line. The marker that starts that block in real files is reported as
``SBRCAAEPDR``; it could not be confirmed against an official document or a
real signed file, so the reader does not depend on any marker: everything
after the 9999 line is treated as the signature. The tail used here is
deterministic pseudo-random bytes, which include LF bytes and invalid UTF-8,
like a real PKCS#7 blob.
"""

from __future__ import annotations

import random
from io import BytesIO
from pathlib import Path

import pytest

from sped import read, validate, write
from sped.cli import main
from sped.core.encoding import content_sample, detect_encoding, iter_lines, read_signature
from sped.core.index import IndexedReader

FIXTURES = Path(__file__).parent / "fixtures" / "real"
BASE = FIXTURES / "efd_icmsipi_019_perfil_a.txt"


def _tail(size: int = 3000) -> bytes:
    payload = random.Random(20261203).randbytes(size)
    # The random block must contain the bytes that break naive readers.
    assert b"\n" in payload
    return b"SBRCAAEPDR" + payload


@pytest.fixture
def signed(tmp_path: Path) -> Path:
    path = tmp_path / "assinado.txt"
    path.write_bytes(BASE.read_bytes() + _tail())
    return path


def test_signed_file_validates_without_issues(signed: Path) -> None:
    assert validate(BASE) == []
    assert validate(signed) == []


def test_signature_bytes_are_exposed(signed: Path) -> None:
    assert read(signed).signature == _tail()
    assert read(BASE).signature is None
    assert read_signature(signed) == _tail()


def test_records_identical_with_and_without_signature(signed: Path) -> None:
    plain = [record.raw for record in read(BASE)]
    assert [record.raw for record in read(signed)] == plain
    assert list(iter_lines(signed)) == list(iter_lines(BASE))


def test_blank_tail_is_not_a_signature(tmp_path: Path) -> None:
    path = tmp_path / "branco.txt"
    path.write_bytes(BASE.read_bytes() + b"\r\n  \r\n")
    assert read(path).signature is None


def test_write_drops_signature_unless_asked(signed: Path) -> None:
    reader = read(signed)
    records = list(reader)
    without = BytesIO()
    write(records, without, layout=reader.layout)
    assert without.getvalue() == BASE.read_bytes()
    kept = BytesIO()
    write(records, kept, layout=reader.layout, signature=reader.signature)
    assert kept.getvalue() == signed.read_bytes()


def test_utf8_detection_ignores_signature_tail(tmp_path: Path) -> None:
    """A small UTF-8 file has its binary tail inside the 8 KiB detection sample."""
    text = BASE.read_text(encoding="latin-1").replace(
        "EMPRESA EXEMPLO LTDA", "EMPRESA AÇÃO LTDA", 1
    )
    path = tmp_path / "utf8.txt"
    path.write_bytes(text.encode("utf-8") + _tail())
    assert path.stat().st_size < 8192
    assert detect_encoding(content_sample(path)) == "utf-8"
    first = next(iter(read(path)))
    assert first.get("NOME") == "EMPRESA AÇÃO LTDA"


def test_index_ignores_signature(signed: Path, tmp_path: Path) -> None:
    reader = IndexedReader(signed, index_path=tmp_path / "idx.spedidx")
    assert [record.raw for record in reader.by_type("9999")] == ["|9999|76|"]


def test_cli_info_reports_signature(signed: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["info", str(signed)]) == 0
    assert "Assinado:    sim" in capsys.readouterr().out
    assert main(["info", str(BASE)]) == 0
    assert "Assinado:    não" in capsys.readouterr().out
