# sped-py

Pure-Python streaming reader, validator and writer for Brazilian SPED digital
bookkeeping files (EFD ICMS/IPI, EFD-Contribuições, ECD and ECF).

- Python ≥ 3.10, **zero required dependencies**.
- Versioned layouts generated from official Portal SPED / CONFAZ tables for
  every obligation and version from 2019 on: EFD ICMS/IPI (013–021),
  EFD-Contribuições (005–006), ECD (008–009) and ECF (006–012).
- Lazy record hierarchy with published levels and an optional on-disk index
  for random access by register.
- `Decimal` for monetary values, `DDMMAAAA` dates converted to `date`;
  identifier/code fields (CNPJ, CEP, CST, CFOP, `COD_*`…) stay `str` with their
  leading zeros, and the alphanumeric CNPJ is accepted.
- Full CLI `sped`: `info`, `validate`, `export`, `diff`, `fix-totals`,
  `summarize`, `apuracao`, `recompute-apuracao`, `merge` and `split` — all with
  `--json` and stable exit codes.
- Analysis helpers: CFOP/CST/participant summaries, apuração recomputation
  (ICMS/IPI, PIS/COFINS and accounting balances), amended-file diff and
  merge/split by period.
- Exports: CSV (dependency-free), pandas, Polars, Parquet and Excel.

> Totals (`x990`, `9900`, `9999`) are recomputed by the writer. Never trust
> totals from an incoming file without validating it.

## Install

```bash
pip install -e .
pip install -e '.[pandas]'  # DataFrame + Parquet (pyarrow)
pip install -e '.[polars]'  # DataFrame + Parquet (Polars)
pip install -e '.[excel]'   # Excel (openpyxl)
pip install -e '.[test]'    # all extras, for the test suite
```

## Quick start

```python
from sped import read, write, load_layout

with read("efd.txt") as f:
    for record in f:
        print(record.line_no, record.code, record.values)

layout = load_layout("020")
print(layout.versao, layout.source_url)

with read("efd.txt") as source:
    write(source, "fixed.txt")

# Obligation and COD_VER are auto-detected (ECD uses I010.COD_VER_LC).
from sped.layouts import detect_layout

print(detect_layout("efd.txt").obrigacao)
```

Records are lazy: a field is converted when it is read. To only stream the
file, `validate_fields=False` skips the per-field checks (unknown registers and
wrong field counts are still reported). Measured numbers are in
[docs/PERFORMANCE.md](docs/PERFORMANCE.md).

```python
with read("efd.txt", validate_fields=False) as f:
    total = sum(1 for record in f if record.code == "C100")
```

### Building registers by field name

`sped.build.Register` fills a register by the official field names, formats
`Decimal` values with the published number of decimals and dates as
`DDMMAAAA`, and checks the size, type and domain of every value (a
`ValueError` lists every problem). The result is a `(code, values)` pair that
`write` accepts:

```python
from decimal import Decimal
from sped.build import Register

c190 = Register(
    "C190",
    layout="019",
    CST_ICMS="000",
    CFOP="5102",
    ALIQ_ICMS=18,
    VL_OPR=Decimal("1000"),
    VL_BC_ICMS=Decimal("1000"),
    VL_ICMS=Decimal("180"),
    VL_BC_ICMS_ST=0,
    VL_ICMS_ST=0,
    VL_RED_BC=0,
    VL_IPI=0,
)
print(c190.line())  # |C190|000|5102|18,00|1000,00|1000,00|180,00|0,00|0,00|0,00|0,00||
```

## PVA-like validation

```python
from sped.validation import RULES, validate

for issue in validate("efd.txt"):
    print(issue.rule, issue.severity.value, issue.message)
```

Every rule has a stable id, severity (`error`/`warning`), a pt-BR message and a
cited official source. Checks cover structure, required records per EFD
ICMS/IPI profile (A/B/C), totalizations for all four obligations, official
CFOP/CST/NCM tables and 0150/0200/0190 cross-references. Bundled tables are
refreshed with `python scripts/update_tables.py`; provenance is recorded in
each JSON file.

```bash
sped validate efd.txt --format sarif > sped.sarif   # SARIF 2.1.0 for code scanning
```

## Analysis

```python
from sped import (
    compute_apuracao,
    diff_files,
    merge_files,
    recompute_apuracao,
    split_file,
    summarize_file,
)
from sped.core.reader import read
from sped.layouts import detect_layout

for summary in summarize_file("efd.txt"):  # CFOP, CST, COD_PART
    print(summary.dimension, summary.as_dict())

with read("efd.txt", strict=False) as source:
    ap = compute_apuracao(source.iter_records(), layout=detect_layout("efd.txt"))
print(ap.ok, [field.as_dict() for field in ap.divergences])
fixed = recompute_apuracao("efd.txt")  # writes efd-apurado.txt

result = diff_files("original.txt", "amended.txt")
print(result.added, result.removed, result.changed)
# EFD ICMS/IPI and EFD-Contribuições are monthly: merge parts of one month
# (different months raise PeriodError, CLI exit 2); ECD accepts longer periods.
merge_files(["jan-part1.txt", "jan-part2.txt"], "jan.txt")
parts = split_file("year.txt", "parts/", by="month")
```

Apuração formulas are not reimplemented: analysis calls the same pure functions
used by the validator (`sped.validation.totals`), which cite the official
manuals. `merge_files`/`split_file` recompute structural totals and apuração, so
their output passes `sped validate`. An unknown register or a line with extra
fields stops merge, split and recompute with `SpedParseError`, so no data is lost
silently. For the EFD ICMS/IPI, `SPED-VERSAO-001` reports a `COD_VER` that is not
in force on `DT_FIN`.

## Exports

```python
from sped import SpedExport, get_dataframe

exporter = SpedExport("efd.txt")
exporter.csv("out/")
exporter.frames(library="pandas")
exporter.frames(library="polars")
exporter.parquet("out/")
exporter.excel("out/sped.xlsx")
c170 = get_dataframe("efd.txt", "C170")
```

CSV and Excel keep the published field names. Typed tabular formats append
`_2`, `_3`… to duplicated mnemonics from the official layout (e.g. `ALIQ_PIS`
in C170) so columns are unique; field positions never change.

SPED files come from third parties, and a `NOME` or `TXT_COMPL` starting with
`=` would become a spreadsheet formula. Excel export writes every cell as text
with the exact file value. CSV keeps raw values; with
`exporter.csv("out/", safe=True)` (or `sped export --to csv --csv-safe`) values
starting with `=`, `+`, `-`, `@`, tab or CR get a leading `'` — negative
numbers such as `-1,00` included.

## CLI

```bash
sped info efd.txt
sped validate efd.txt --json
sped validate efd.txt --format sarif
sped export efd.txt --to csv out/
sped export efd.txt --to parquet out/
sped export efd.txt --to excel out/sped.xlsx
sped diff original.txt amended.txt --json
sped fix-totals efd.txt -o fixed.txt
sped summarize efd.txt --dimension CFOP --json
sped apuracao efd.txt --json
sped recompute-apuracao efd.txt -o fixed.txt
sped merge jan-part1.txt jan-part2.txt -o jan.txt   # same month
sped split year.txt -o parts/ --by month
```

Every command accepts `--json`. Exit codes: `0` success (validation warnings do
not fail the command); `1` command found errors (validation, diff or apuração);
`2` invalid usage or missing optional dependency; `3` read/I/O failure.

## Hierarchy and index

```python
from sped.core.hierarchy import RecordTree
from sped.core.index import IndexedReader, build_index
from sped.core.reader import read

with read("arquivo.txt") as source:
    for entry in RecordTree(source, source.layout).iter_entries():
        print(entry.line_no, entry.code, entry.level, entry.parent)

build_index("arquivo.txt")  # writes arquivo.txt.spedidx
for record in IndexedReader("arquivo.txt").by_type("C170"):
    print(record.get("VL_ITEM"))
```

## Layouts

Regeneration needs `pip install -e '.[tools]'` (`pdfplumber`). When an old
version's extraction loses table rows, the generator fills each gap only with
the same-numbered field from the official v3.2.4 complete table and records the
count in `metadata.gap_filled_fields` / `layout.gap_filled_fields` (also shown
by `sped info`). That gap-filling once leaked 2027 fields such as
`IND_BENEFICIO` into older versions, so every EFD ICMS/IPI register that differs
between versions is replaced by a list checked by hand against that version's
Guia Prático or Nota Técnica (document and page in `scripts/layout_overrides/`).
`tests/test_layout_golden.py` and `tests/test_layout_invariants.py` keep the
layouts pinned to the official tables; ECD and ECF cross-version differences are
listed in `tests/layout_changes.yaml` but are not yet checked against the
manuals field by field.

EFD ICMS/IPI value domains ("Valores válidos") are read only from the
"Campo NN (NAME) - Valores válidos: [...]" notes that name the field; many
fields have no extracted domain (none in EFD ICMS/IPI 020 and 021,
EFD-Contribuições and ECD), so validation does not flag an out-of-list code in
them. [docs/LAYOUTS.md](docs/LAYOUTS.md) lists every
obligation and version with its source document and gap-filled field count.

Versioned JSON layouts live in `src/sped/layouts/<obrigacao>/` and record the
official source URL, publication date and validity period. The official
sources are the Portal SPED manuals: EFD ICMS/IPI
([item 1573](http://sped.rfb.gov.br/item/show/1573)), EFD-Contribuições guides
v1.32/v1.35 ([items 4175](http://sped.rfb.gov.br/item/show/4175) and
[5837](http://sped.rfb.gov.br/item/show/5837)), ECD manuals
([items 4217](http://sped.rfb.gov.br/item/show/4217) and
[7989](http://sped.rfb.gov.br/item/show/7989)) and ECF manuals
[leiautes 6–12 (item 1644)](http://sped.rfb.gov.br/item/show/1644). Regenerate
with `python scripts/generate_layouts.py` and
`python scripts/generate_layouts_accounting.py` (network required, or
`--offline` to use `tmp/pdf`).

## Comparison

| | sped-py | [python-sped](https://github.com/Trust-Code/python-sped) | Receita's PVA |
|---|---|---|---|
| Read files | yes, streaming | yes (`readfile`, whole file in memory) | yes |
| Validate | part of the PVA rules (catalogue in `RULES`) | field format | complete, the reference |
| Write / recompute totals | yes | yes (generation) | no |
| Sign and transmit | no | no | yes |
| External tables | CFOP, NCM, CST, IBGE municipalities, IE for 7 states | no | all, maintained by the Receita |
| Obligations | EFD ICMS/IPI, EFD-Contribuições, ECD, ECF (layouts from 2019 on) | EFD ICMS/IPI, EFD-Contribuições, ECD, ECF (2016–2017 layouts), FCI | all |
| Python | ≥ 3.10 | 3.6 (last release 1.1.4, 2021) | Java desktop application |

sped-py does not replace the PVA: a file with no issues here still has to pass
the PVA before transmission. Missing rules include table 5.1.1 (adjustment
codes per state) and most cross-block checks.

**Import name:** python-sped also installs a top-level package named `sped`.
With both installed in one environment, one overwrites the other; keep them in
separate environments.

## Development

```bash
python -m pip install -e '.[test]' pytest pytest-cov hypothesis ruff mypy build
python -m ruff check . && python -m ruff format --check .
python -m mypy
python -m build                  # wheel + sdist (hatchling)
python -m pytest -m "not slow"   # default suite, coverage >= 95%
python -m pytest -m slow --no-cov # opt-in 1 GB streaming test (no coverage gate)
```

Constant memory applies to `read()`/`write()`/`IndexedReader`. Offline
operations that need records from several blocks at once — `validate`, `diff`,
`merge`, `split` and the apuração helpers — materialize records in memory; use
`sped split` by period before running them on multi-GB files.

## License

MIT — Hadagalberto Junior. See [LICENSE](LICENSE).
