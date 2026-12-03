"""Exportação streaming para CSV, um arquivo por registro."""

from __future__ import annotations

import csv
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from typing import Any

from sped.core.types import Layout
from sped.exports._common import Source, columns, resolve_source

#: Leading characters that make a spreadsheet read a cell as a formula
#: (OWASP, "CSV Injection").
FORMULA_PREFIXES: tuple[str, ...] = ("=", "+", "-", "@", "\t", "\r")


def neutralize(value: str) -> str:
    """Prefix ``'`` to a value a spreadsheet would run as a formula."""
    return "'" + value if value.startswith(FORMULA_PREFIXES) else value


def export_csv(
    source: Source,
    destination: str | Path,
    *,
    layout: Layout | None = None,
    safe: bool = False,
) -> dict[str, int]:
    """Grava ``<REG>.csv`` para cada registro encontrado e devolve as contagens.

    O cabeçalho usa os nomes de campo publicados no leiaute oficial; os valores
    são exatamente os do arquivo de entrada (sem conversão de tipos).

    Arquivos SPED vêm de terceiros: um ``NOME`` ou ``TXT_COMPL`` que começa
    com ``=`` vira fórmula quando o CSV é aberto numa planilha. Com
    ``safe=True`` (``sped export --csv-safe``) esses valores recebem um
    ``'`` na frente (:func:`neutralize`); valores negativos como ``-1,00``
    também, por começarem com ``-``. Sem ``safe`` o CSV guarda os valores
    exatamente como estão no arquivo.
    """
    chosen, records = resolve_source(source, layout)
    target = Path(destination)
    target.mkdir(parents=True, exist_ok=True)
    counts: Counter[str] = Counter()
    with ExitStack() as stack:
        writers: dict[str, Any] = {}
        for record in records:
            code = record.code
            if code not in writers:
                handle = stack.enter_context(
                    (target / f"{code}.csv").open("w", encoding="utf-8", newline="")
                )
                writer = csv.writer(handle)
                writer.writerow(columns(chosen, code))
                writers[code] = writer
            values = record.raw_values
            writers[code].writerow(map(neutralize, values) if safe else values)
            counts[code] += 1
    return dict(counts)
