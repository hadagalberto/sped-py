"""Divide um arquivo SPED em arquivos válidos por período.

Cada parte recebe um ``0000`` com ``DT_INI``/``DT_FIN`` do recorte, os registros
de cadastro (bloco 0) e os demais que não possuem data, replicados em todas as
partes, os documentos cuja data pertence ao recorte e os registros de apuração
(blocos E e M), que são replicados e recalculados para que cada parte seja
autoconsistente.
Um registro sem data própria segue a do pai mais próximo que a tenha: a partida
(I250) segue o lançamento (I200), e o I155, o seu I150.
Os totais estruturais são recalculados pelo escritor.

Fonte dos campos de data: tabelas oficiais de leiaute (``sped.layouts``);
a convenção ``DDMMAAAA`` está documentada em ``sped.core.types.FieldDef``.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from pathlib import Path

from sped.analysis._records import (
    CONTROL_CODES,
    get_field,
    is_closing,
    is_opener,
    lossless_records,
    raw_without_register,
    record_date,
    set_field,
    tree_level,
)
from sped.analysis.apuracao import recompute_apuracao
from sped.analysis.periods import (
    MONTHLY_OBLIGATIONS,
    Period,
    PeriodError,
    format_date,
    split_periods,
)
from sped.core.reader import SpedReader
from sped.core.types import Layout, Record
from sped.core.writer import OutputRecord, write
from sped.layouts import detect_layout

#: Blocos cujos registros resumem a apuração inteira; replicados nas partes.
_APPRAISAL_BLOCKS: dict[str, str] = {
    "efd_icmsipi": "E",
    "efd_contribuicoes": "M",
}


def _header(layout: Layout, source: Path) -> OutputRecord:
    with SpedReader(source, layout=layout, strict=False) as reader:
        record = next(iter(reader.iter_records()), None)
    if record is None or record.code != "0000":
        raise ValueError(f"{source}: arquivo sem registro 0000")
    return record.code, tuple(raw_without_register(record))


def _period_index(periods: tuple[Period, ...], value: date) -> int:
    for index, period in enumerate(periods):
        if period.contains(value):
            return index
    return 0 if value < periods[0].start else len(periods) - 1


class _DateStack:
    """Data efetiva de cada registro: a própria ou a do ancestral mais próximo."""

    def __init__(self, layout: Layout) -> None:
        self.layout = layout
        self.stack: list[tuple[int, date | None]] = []

    def feed(self, record: Record) -> date | None:
        level = tree_level(record, self.layout)
        while self.stack and self.stack[-1][0] >= level:
            self.stack.pop()
        inherited = self.stack[-1][1] if self.stack else None
        effective = record_date(record, self.layout) or inherited
        self.stack.append((level, effective))
        return effective


def _as_empty(opener: OutputRecord) -> OutputRecord:
    """Abertura de um bloco que ficou sem dados (indicador de movimento 1)."""
    code, values = opener
    return code, ("1", *values[1:]) if values[:1] == ("0",) else values


def _part_records(
    source: Path,
    chosen: Layout,
    part_header: OutputRecord,
    periods: tuple[Period, ...],
    index: int,
) -> Iterable[OutputRecord]:
    """Registros de uma parte, em streaming, com aberturas de bloco reconstruídas."""
    yield part_header
    replicated = {"0", _APPRAISAL_BLOCKS.get(chosen.obrigacao, "0")}
    dates = _DateStack(chosen)
    seen_openers: set[str] = set()
    #: Abertura lida cujo bloco ainda não teve registro nesta parte.
    pending: OutputRecord | None = None
    for record in lossless_records(source, chosen):
        code = record.code
        if code in CONTROL_CODES or is_closing(code):
            continue
        output: OutputRecord = (code, tuple(raw_without_register(record)))
        if is_opener(code):
            if pending is not None:
                yield _as_empty(pending)
                pending = None
            if code == "9001":
                # Preserva campos obrigatórios que o escritor não pode inferir.
                yield output
            elif code not in seen_openers:
                seen_openers.add(code)
                pending = output
            dates.feed(record)
            continue
        effective = dates.feed(record)
        if (
            code[0] not in replicated
            and effective is not None
            and _period_index(periods, effective) != index
        ):
            continue
        if pending is not None:
            yield pending
            pending = None
        yield output
    if pending is not None:
        yield _as_empty(pending)


def split_file(
    path: str | Path,
    destination_dir: str | Path,
    *,
    by: str = "month",
    layout: Layout | None = None,
    refresh: bool = True,
) -> tuple[Path, ...]:
    """Divide ``path`` em um arquivo por período e devolve os caminhos gravados."""
    source = Path(path)
    chosen = layout or detect_layout(source)
    header = _header(chosen, source)
    if chosen.obrigacao in MONTHLY_OBLIGATIONS and by in {"quarter", "year"}:
        raise PeriodError(
            f"{chosen.obrigacao} é mensal: divida por mês (by='month'), não por {by!r}"
        )
    periods = split_periods(
        get_field(header, chosen, "DT_INI"), get_field(header, chosen, "DT_FIN"), by
    )
    if not periods:
        raise ValueError("nenhum período resultante da divisão")
    # Uma passada completa antes de gravar: uma linha que não cabe no leiaute
    # interrompe a divisão sem deixar arquivos pela metade.
    for _ in lossless_records(source, chosen):
        pass
    output_dir = Path(destination_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    for index, period in enumerate(periods):
        target = output_dir / f"{source.stem}_{period.code}.txt"
        part_header = set_field(
            set_field(header, chosen, "DT_INI", format_date(period.start)),
            chosen,
            "DT_FIN",
            format_date(period.end),
        )
        write(
            _part_records(source, chosen, part_header, periods, index),
            target,
            layout=chosen,
        )
        if refresh and chosen.obrigacao in {"efd_icmsipi", "efd_contribuicoes"}:
            recompute_apuracao(target, target, layout=chosen)
        written.append(target)
    return tuple(written)
