"""Streaming, typed reader for pipe-delimited SPED files."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TypeAlias

from sped.core.encoding import iter_lines, read_signature, split_line
from sped.core.types import Layout, Record
from sped.core.validators import RegisterPlan, plan_of, validate_field
from sped.layouts import detect_layout

__all__ = ["SpedParseError", "SpedReader", "parse_record", "read", "validate_field"]


def _issue(
    line_no: int,
    code: str,
    message: str,
    *,
    strict: bool,
    on_issue: IssueHandler | None,
) -> None:
    """Report an issue through ``on_issue`` and/or raise in strict mode."""
    if on_issue is not None:
        on_issue(line_no, code, message)
    if strict:
        raise SpedParseError(line_no, message)


def parse_record(
    line_no: int,
    code: str,
    values: tuple[str, ...],
    raw: str,
    layout: Layout,
    *,
    strict: bool = True,
    on_issue: IssueHandler | None = None,
    validate_fields: bool = True,
) -> Record | None:
    """Parse one already-split line against ``layout``.

    Shared by the streaming reader and the on-disk index so that random
    access returns exactly the same :class:`Record` objects as a full scan.
    ``REG`` is implicit in the line (``|C100|...`` does not repeat the code
    as a value), but the official tables list it as field 01, so the record
    includes it and the field count leaves it out.
    """
    plan = plan_of(layout, code)
    if plan is None:
        _issue(
            line_no,
            code,
            f"registro {code!r} não existe no leiaute {layout.cod_ver}",
            strict=strict,
            on_issue=on_issue,
        )
        return None

    def report(line: int, register: str, message: str) -> None:
        _issue(line, register, message, strict=strict, on_issue=on_issue)

    return plan.parse(line_no, code, values, raw, report, validate=validate_fields)


IssueHandler: TypeAlias = Callable[[int, str, str], None]


class SpedParseError(ValueError):
    """Raised in strict mode when a line violates the layout."""

    def __init__(self, line_no: int, message: str) -> None:
        super().__init__(f"linha {line_no}: {message}")
        self.line_no = line_no
        self.message = message


class SpedReader:
    """Iterate records of a SPED file with constant memory.

    Example::

        with SpedReader("efd.txt") as reader:
            for record in reader:
                print(record.code, record.values)
    """

    def __init__(
        self,
        path: str | Path,
        layout: Layout | None = None,
        *,
        encoding: str | None = None,
        strict: bool = True,
        on_issue: IssueHandler | None = None,
        validate_fields: bool = True,
    ) -> None:
        self.path = Path(path)
        self.encoding = encoding
        self.strict = strict
        self.on_issue = on_issue
        #: ``False`` skips the per-field size/type checks (pure streaming).
        #: Unknown registers and wrong field counts are still reported.
        self.validate_fields = validate_fields
        self.layout = layout or detect_layout(self.path)
        self.line_no = 0
        self._signature: bytes | None = None
        self._signature_read = False

    @property
    def signature(self) -> bytes | None:
        """Raw bytes appended after the ``9999`` line (digital signature).

        ``None`` for unsigned files. The bytes are returned exactly as stored;
        they are never parsed as records. Any change to the records
        invalidates the signature, so :func:`sped.write` drops it unless it is
        passed back explicitly.
        """
        if not self._signature_read:
            self._signature = read_signature(self.path)
            self._signature_read = True
        return self._signature

    def __enter__(self) -> SpedReader:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def _issue(self, line_no: int, code: str, message: str) -> None:
        _issue(
            line_no,
            code,
            message,
            strict=self.strict,
            on_issue=self.on_issue,
        )

    def iter_records(self) -> Iterator[Record]:
        """Yield parsed records one at a time."""
        layout = self.layout
        plans: dict[str, RegisterPlan | None] = {}
        report = self._issue
        validate = self.validate_fields
        for raw in iter_lines(self.path, self.encoding):
            self.line_no += 1
            try:
                split = split_line(raw)
            except ValueError as exc:
                self._issue(self.line_no, "", str(exc))
                continue
            if split is None:
                continue
            code, values = split
            try:
                plan = plans[code]
            except KeyError:
                plan = plans[code] = plan_of(layout, code)
            if plan is None:
                self._issue(
                    self.line_no, code, f"registro {code!r} não existe no leiaute {layout.cod_ver}"
                )
                continue
            yield plan.parse(self.line_no, code, values, raw, report, validate=validate)

    def __iter__(self) -> Iterator[Record]:
        return self.iter_records()

    def by_type(self, code: str) -> Iterator[Record]:
        """Yield only records of the given register type (single pass)."""
        return (record for record in self.iter_records() if record.code == code)


def read(path: str | Path, **kwargs: object) -> SpedReader:
    """Return a streaming :class:`SpedReader` for ``path``."""
    return SpedReader(path, **kwargs)  # type: ignore[arg-type]
