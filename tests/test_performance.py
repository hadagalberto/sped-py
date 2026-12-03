from __future__ import annotations

import sys
import time
import tracemalloc
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from sped import validate
from sped.core.encoding import iter_lines, split_line
from sped.core.reader import read, validate_field
from sped.core.types import FieldDef, Layout
from sped.core.writer import OutputRecord, write
from sped.factories.synthetic import SyntheticOptions, build_records
from sped.layouts import load_layout

#: Limite generoso: qualquer máquina moderna supera isso em streaming sequencial.
#: Serve para detectar regressões graves (ex.: carregar o arquivo inteiro na RAM).
MIN_THROUGHPUT_MB_S = 1.0
_TRACER_SLOWDOWN = 5


def _write_template(path: Path, repetitions: int) -> int:
    template: OutputRecord = next(record for record in build_records() if record[0] == "C170")
    line = ("|" + "|".join(("C170", *template[1])) + "|\r\n").encode("latin-1")
    with path.open("wb") as handle:
        for _ in range(repetitions):
            handle.write(line)
    return repetitions * len(line)


def _traced_peak(path: Path, stop_after: int | None = None) -> tuple[int, int]:
    """Conta registros e mede pico de memória com tracemalloc."""
    peak = 0
    count = 0
    tracemalloc.start()
    try:
        with read(path, layout=load_layout("020"), strict=False) as reader:
            for _record in reader:
                count += 1
                if stop_after is not None and count == stop_after:
                    _, peak = tracemalloc.get_traced_memory()
                    tracemalloc.stop()
                    stop_after = None
        if tracemalloc.is_tracing():
            _, peak = tracemalloc.get_traced_memory()
    finally:
        if tracemalloc.is_tracing():
            tracemalloc.stop()
    return count, peak


def _throughput(path: Path, size: int) -> tuple[int, float]:
    """Segunda passada sem tracemalloc: tempo de leitura representativo."""
    started = time.perf_counter()
    with read(path, layout=load_layout("020"), strict=False) as reader:
        count = sum(1 for _ in reader)
    elapsed = time.perf_counter() - started
    return count, size / elapsed / 1024 / 1024


def test_flat_memory_small_stream(tmp_path: Path) -> None:
    """Constant-memory guarantee at a scale that runs on every CI job."""
    template: OutputRecord = next(record for record in build_records() if record[0] == "C170")
    path = tmp_path / "large.txt"
    with path.open("ab") as handle:
        write([template] * 20_000, handle, recompute=False)

    count, peak = _traced_peak(path)
    assert count == 20_000
    assert peak < 32 * 1024 * 1024


def test_throughput_bound(tmp_path: Path) -> None:
    """Throughput generoso em volume que cabe na suíte padrão (~9 MB)."""
    path = tmp_path / "throughput.txt"
    size = _write_template(path, 50_000)
    count, throughput = _throughput(path, size)
    assert count == 50_000
    minimum = MIN_THROUGHPUT_MB_S
    # The default suite runs under pytest-cov, whose line tracer slows pure
    # Python several-fold (0.6 MB/s seen on a shared CI runner). Scale the
    # bound when a tracer is active so this catches regressions, not noise.
    if sys.gettrace() is not None:
        minimum /= _TRACER_SLOWDOWN
    assert throughput > minimum, f"throughput {throughput:.1f} MB/s (min {minimum})"


@pytest.mark.slow
def test_one_gigabyte_stream(tmp_path: Path) -> None:
    """Opt-in 1 GB: memória plana sob tracemalloc e vazão generosa (`-m slow`)."""
    path = tmp_path / "one_gb.txt"
    target_bytes = 1_000_000_000
    template: OutputRecord = next(record for record in build_records() if record[0] == "C170")
    line = "|" + "|".join(("C170", *template[1])) + "|\r\n"
    repetitions = target_bytes // len(line.encode("latin-1")) + 1
    with path.open("wb") as handle:
        for _ in range(repetitions):
            handle.write(line.encode("latin-1"))
            if handle.tell() >= target_bytes:
                break
    size = path.stat().st_size

    # tracemalloc torna a leitura uma ordem de grandeza mais lenta; mede o pico
    # numa amostra representativa e a vazão numa passada íntegra sem tracing.
    traced_count, peak = _traced_peak(path, stop_after=200_000)
    assert traced_count > 100_000
    assert peak < 64 * 1024 * 1024
    count, throughput = _throughput(path, size)
    assert count > 100_000
    assert throughput > MIN_THROUGHPUT_MB_S, f"throughput {throughput:.1f} MB/s"


# --- plan item P2-7: lazy records and compiled validators -------------------
#
# Speed-ups are measured against a copy of the eager reader of 0.4/0.5.0
# (``parse_record`` before P2-7) run in the same process on the same file, so
# the assertions compare ratios and hold on slow or busy CI machines.
# Numbers measured on one machine are in docs/PERFORMANCE.md.


@dataclass(frozen=True, slots=True)
class _EagerField:
    definition: FieldDef
    raw: str
    value: object
    error: str | None = None


@dataclass(frozen=True, slots=True)
class _EagerRecord:
    line_no: int
    code: str
    fields: tuple[_EagerField, ...]
    raw: str = ""


def _eager_records(path: Path, layout: Layout, limit: int) -> Iterator[_EagerRecord]:
    """The pre-P2-7 reader: validate and convert every field of every line."""
    for line_no, raw in enumerate(iter_lines(path), start=1):
        if line_no > limit:
            return
        split = split_line(raw)
        if split is None:
            continue
        code, values = split
        definition = layout.register(code)
        fields: list[_EagerField] = []
        value_defs = definition.fields
        if value_defs and value_defs[0].name == "REG":
            fields.append(_EagerField(value_defs[0], code, code))
            value_defs = value_defs[1:]
        for field_def, raw_value in zip(value_defs, values, strict=False):
            error = validate_field(field_def, raw_value, line_no=line_no, code=code)
            value = field_def.coerce(raw_value)
            numeric = field_def.ftype == "N" and not field_def.is_code
            if numeric and raw_value and isinstance(value, str) and error is None:
                error = "conversão numérica falhou"
            fields.append(_EagerField(field_def, raw_value, value, error))
        yield _EagerRecord(line_no, code, tuple(fields), raw)


def _groups_file(path: Path, groups: int) -> int:
    """The file of the plan: the synthetic 019 EFD with its C100 group x N."""
    records = build_records(SyntheticOptions(cod_ver="019"))
    start = next(i for i, record in enumerate(records) if record[0] == "C100")
    group = records[start : start + 3]
    assert [record[0] for record in group] == ["C100", "C170", "C190"]

    def lines() -> Iterator[OutputRecord]:
        yield from records[:start]
        for _ in range(groups):
            yield from group
        yield from records[start + 3 :]

    return write(lines(), path, layout=load_layout("019"))


def _best_of(runs: int, action: Callable[[], object]) -> float:
    best = float("inf")
    for _ in range(runs):
        started = time.perf_counter()
        action()
        best = min(best, time.perf_counter() - started)
    return best


def _traced() -> bool:
    """True under a line tracer (coverage.py with ctrace or sys.monitoring)."""
    if sys.gettrace() is not None:
        return True
    monitoring = getattr(sys, "monitoring", None)  # Python 3.12+
    return monitoring is not None and monitoring.get_tool(monitoring.COVERAGE_ID) is not None


def test_lazy_reader_and_validate_speedup(tmp_path: Path) -> None:
    if _traced():
        # Coverage instruments every line and changes the ratios; CI runs
        # this file again without coverage (see .github/workflows/ci.yml).
        pytest.skip("timing ratios are only meaningful without a coverage tracer")
    path = tmp_path / "groups.txt"
    lines = _groups_file(path, 50_000)
    assert lines == 150_064
    layout = load_layout("019")
    sample = 30_000

    def eager() -> None:
        assert sum(1 for _ in _eager_records(path, layout, sample)) == sample

    def stream() -> None:
        with read(path, layout=layout, validate_fields=False) as reader:
            assert sum(1 for _ in reader) == lines

    def checked() -> None:
        with read(path, layout=layout, strict=False) as reader:
            assert sum(1 for _ in reader) == lines

    eager_per_line = _best_of(2, eager) / sample
    stream_per_line = _best_of(2, stream) / lines
    checked_per_line = _best_of(2, checked) / lines
    validate_per_line = _best_of(2, lambda: validate(path)) / lines

    assert eager_per_line / stream_per_line >= 5, (eager_per_line, stream_per_line)
    # validate() = reading + rules. The old validate() read eagerly and ran
    # rules that were no faster than today's, so its time per line was at
    # least eager + (validate - checked reading) of the current code.
    rules_per_line = max(validate_per_line - checked_per_line, 0.0)
    old_validate_per_line = eager_per_line + rules_per_line
    assert old_validate_per_line / validate_per_line >= 2, (
        old_validate_per_line,
        validate_per_line,
    )
