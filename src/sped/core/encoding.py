"""Byte-level handling: encoding detection, line endings and signature stripping.

SPED files are normally ``latin-1`` with CRLF line endings; UTF-8 (with or
without BOM) and bare LF are accepted as required by the SPEC.

Signed files carry the signer's binary block after the ``|9999|n|`` line.
Every reader in the library goes through :func:`iter_byte_lines`, which stops
right after that line, so the signature is never parsed as records whatever
marker it starts with.
"""

from __future__ import annotations

import codecs
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

#: The marker that starts the appended digital-signature block (SPEC).
SIGNATURE_MARKER: str = "SBMDSIG"

#: Additional markers emitted by some SPED signers. They are only consulted
#: for files that have no ``9999`` line (truncated or malformed files): for a
#: well-formed file the ``9999`` line already ends the record data.
SIGNATURE_MARKERS: tuple[str, ...] = (
    SIGNATURE_MARKER,
    "-----BEGIN PKCS7-----",
    "-----BEGIN SIGNATURE-----",
    "-----BEGIN CERTIFICATE-----",
)

#: The register that closes every SPED file (EFD ICMS/IPI, EFD-Contribuições,
#: ECD and ECF all end with ``9999 - ENCERRAMENTO DO ARQUIVO DIGITAL``).
#: Anything after its line is the appended digital-signature block.
TERMINATOR: bytes = b"|9999|"

_BOM: bytes = b"\xef\xbb\xbf"
_CHUNK: int = 1 << 16


def detect_encoding(sample: bytes) -> str:
    """Detect the encoding of a SPED file from an initial byte sample.

    UTF-8 BOM wins; otherwise strict UTF-8 is attempted and ``latin-1`` is
    used as the fallback (latin-1 maps every byte, so it never fails).
    """
    if sample.startswith(_BOM):
        return "utf-8-sig"
    # An incremental decoder buffers an incomplete trailing multi-byte sequence
    # instead of rejecting it. A plain ``sample.decode("utf-8")`` misdetects a
    # UTF-8 file as latin-1 whenever the 8192-byte sample happens to cut a
    # character in half (see tests/test_hardening.py).
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        decoder.decode(sample)
    except UnicodeDecodeError:
        return "latin-1"
    return "utf-8"


def is_signature_line(line: str) -> bool:
    """True if ``line`` belongs to the appended signature block."""
    if line[:1] == "|" and line[1:2] not in {"S", "s", "-"}:
        return False  # a record line: every marker starts with "S" or "-"
    stripped = line.strip().lstrip("﻿").upper()
    # Some signers frame the marker as ``|SBMDSIG|...|`` instead of writing it
    # bare. Both forms belong to the appended signature block and must be
    # stripped (a 7-character token is never a valid SPED register code).
    if stripped.startswith("|"):
        stripped = stripped[1:]
    return any(stripped.startswith(marker) for marker in SIGNATURE_MARKERS)


def is_terminator(line: bytes) -> bool:
    """True for the ``|9999|...|`` line (a UTF-8 BOM before it is tolerated)."""
    return line.startswith(TERMINATOR) or line.startswith(_BOM + TERMINATOR)


def iter_byte_lines(handle: BinaryIO) -> Iterator[tuple[int, bytes]]:
    """Yield ``(offset, line)`` for each physical line up to and including 9999.

    Lines are split on LF at the byte level, which is safe for latin-1 and
    UTF-8 (byte ``0x0A`` never occurs inside a UTF-8 multi-byte sequence). A
    trailing CR (CRLF files) is removed. Iteration stops right after the
    ``9999`` line, so the signature block appended after it (raw binary that
    may contain LF bytes and invalid UTF-8) is never yielded.
    """
    offset = handle.tell()
    pending = b""
    while chunk := handle.read(_CHUNK):
        pending += chunk
        start = 0
        while (newline := pending.find(b"\n", start)) >= 0:
            line = pending[start:newline]
            if line.endswith(b"\r"):
                line = line[:-1]
            yield offset + start, line
            if is_terminator(line):
                return
            start = newline + 1
        offset += start
        pending = pending[start:]
    if pending:
        yield offset, pending[:-1] if pending.endswith(b"\r") else pending


def content_sample(path: str | Path, size: int = 8192) -> bytes:
    """Return the first ``size`` bytes of ``path``, cut after the 9999 line.

    Encoding detection must look only at record data: in a small signed file
    the binary signature falls inside the first 8 KiB, and its bytes would
    make a UTF-8 file look like latin-1.
    """
    with Path(path).open("rb") as handle:
        sample = handle.read(size)
    if sample.startswith(TERMINATOR):
        start = 0
    else:
        found = sample.find(b"\n" + TERMINATOR)
        if found < 0:
            return sample
        start = found + 1
    end = sample.find(b"\n", start)
    return sample if end < 0 else sample[: end + 1]


def file_encoding(path: str | Path) -> str:
    """Detect the encoding of the record data of a whole SPED file.

    The first 8 KiB decide only when they contain a non-ASCII byte. ASCII is
    valid in both encodings, so for an ASCII-only start the file is scanned (in
    constant memory) up to its first non-ASCII line, which then decides. The
    signature after the ``9999`` line is never considered.
    """
    sample = content_sample(path)
    if not sample.isascii():
        return detect_encoding(sample)
    with Path(path).open("rb") as handle:
        carry = b"\n"  # lets a marker at the start of a chunk be found
        while chunk := handle.read(_CHUNK):
            block = carry + chunk
            terminator = block.find(b"\n" + TERMINATOR)
            data = block if terminator < 0 else block[:terminator]
            if not data.isascii():
                # Finish the current line so that no character is cut in half.
                return detect_encoding(data if terminator >= 0 else data + handle.readline())
            if terminator >= 0:
                break
            carry = block[-len(TERMINATOR) :]
    return "utf-8"


def read_signature(path: str | Path) -> bytes | None:
    """Return the bytes appended after the ``9999`` line, or ``None``.

    The scan streams the file in constant memory and does not parse records.
    A tail made only of whitespace (for instance a trailing blank line) is not
    a signature.
    """
    with Path(path).open("rb") as handle:
        end: int | None = None
        for offset, line in iter_byte_lines(handle):
            if is_terminator(line):
                handle.seek(offset)
                handle.readline()
                end = handle.tell()
        if end is None:
            return None
        handle.seek(end)
        tail = handle.read()
    return tail if tail.strip() else None


def iter_lines(path: str | Path, encoding: str | None = None) -> Iterator[str]:
    """Yield physical lines of a SPED file without signature or line endings.

    Handles CRLF and LF. Reading stops after the ``9999`` line, so the
    appended digital-signature block is never yielded. Files without a
    ``9999`` line also stop at the first line accepted by
    :func:`is_signature_line`.

    ``encoding`` must be ASCII-compatible (latin-1, cp1252 or UTF-8).
    """
    chosen = encoding or file_encoding(path)
    with Path(path).open("rb") as handle:
        first = True
        for _offset, raw in iter_byte_lines(handle):
            data = raw[len(_BOM) :] if first and raw.startswith(_BOM) else raw
            first = False
            line = data.decode(chosen)
            if is_signature_line(line):
                return
            yield line


def split_line(line: str) -> tuple[str, tuple[str, ...]] | None:
    """Split a ``|REG|v1|v2|`` line into its register code and raw values.

    Returns ``None`` for blank lines and raises :class:`ValueError` when the
    pipe framing is broken.
    """
    if not line.strip():
        return None
    if not line.startswith("|") or not line.endswith("|"):
        raise ValueError(f"linha sem delimitadores '|' nas extremidades: {line[:60]!r}")
    parts = line.split("|")
    code = parts[1]
    if len(code) != 4 or not code.isalnum():
        raise ValueError(f"código de registro inválido: {code!r}")
    return code, tuple(parts[2:-1])
