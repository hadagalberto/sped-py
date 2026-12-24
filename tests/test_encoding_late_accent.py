"""Encoding detection when the first accent comes after the initial sample.

ASCII bytes are valid in latin-1 and in UTF-8, so an ASCII-only first 8 KiB
says nothing about the encoding of the rest of the file.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sped import read, validate, write
from sped.cli import main
from sped.core.encoding import file_encoding, iter_lines
from sped.core.index import IndexedReader
from sped.factories.synthetic import build_records, write_synthetic
from sped.layouts import detect_layout


def _late_accent(path: Path, encoding: str, items: int = 400) -> Path:
    """Valid EFD whose only accented description is after ``items`` ASCII ones."""
    records = []
    for code, values in build_records():
        records.append((code, values))
        if code == "0200":
            for number in range(items):
                records.append((code, (f"X{number:05d}", "ITEM SEM ACENTO", *values[2:])))
            records.append((code, ("ACENTO", "PEÇA DE REPOSIÇÃO", *values[2:])))
    write(records, path, encoding=encoding, layout=detect_layout(write_synthetic(path)))
    assert path.read_bytes()[:8192].isascii()
    return path


@pytest.mark.parametrize("encoding", ["latin-1", "utf-8"])
def test_late_accent_is_read_validated_and_indexed(tmp_path: Path, encoding: str) -> None:
    path = _late_accent(tmp_path / "efd.txt", encoding)
    assert file_encoding(path) == encoding
    assert validate(path) == []
    with read(path) as reader:
        names = [record.raw_get("DESCR_ITEM") for record in reader.by_type("0200")]
    assert names[-1] == "PEÇA DE REPOSIÇÃO"
    indexed = [record.raw_get("DESCR_ITEM") for record in IndexedReader(path).by_type("0200")]
    assert indexed == names


def test_fix_totals_keeps_latin1_for_a_late_accent(tmp_path: Path) -> None:
    path = _late_accent(tmp_path / "efd.txt", "latin-1")
    target = tmp_path / "out.txt"
    assert main(["fix-totals", str(path), "-o", str(target)]) == 0
    assert target.read_bytes() == path.read_bytes()


@pytest.mark.parametrize("padding", range(65528, 65548))
def test_accent_and_terminator_around_a_chunk_boundary(tmp_path: Path, padding: int) -> None:
    path = tmp_path / "efd.txt"
    head = b"|0000|" + b"A" * (padding - 8) + b"|\n"
    path.write_bytes(head + "|0200|ÇÃO|\n|9999|3|\n".encode())
    assert file_encoding(path) == "utf-8"
    path.write_bytes(head + "|0200|ÇÃO|\n|9999|3|\n".encode("latin-1"))
    assert file_encoding(path) == "latin-1"
    # Binary signature after 9999: not record data, so it does not count.
    path.write_bytes(head + b"|9999|2|\n\xff\xfe\x00")
    assert file_encoding(path) == "utf-8"
    assert len(list(iter_lines(path))) == 2


def test_layout_detection_with_bom_and_character_cut_by_the_sample(tmp_path: Path) -> None:
    path = tmp_path / "efd.txt"
    start = write_synthetic(path).read_bytes().splitlines(keepends=True)[0]
    prefix = b"\xef\xbb\xbf" + start + b"|0460|"
    path.write_bytes(prefix + b"A" * (131071 - len(prefix)) + "Ç|\r\n".encode())
    assert detect_layout(path).cod_ver == "020"
