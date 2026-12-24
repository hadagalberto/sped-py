"""Mescla arquivos SPED do mesmo leiaute em um único arquivo por período.

Os arquivos de entrada devem pertencer à mesma obrigação e ao mesmo ``COD_VER``.
O ``0000`` do resultado cobre o menor ``DT_INI`` e o maior ``DT_FIN``. A EFD
ICMS/IPI e a EFD-Contribuições são mensais: para elas só se mesclam arquivos
do mesmo mês (por exemplo, partes de um mesmo período), senão
:class:`~sped.analysis.periods.PeriodError` é levantado.

Cada bloco sai uma única vez, com os registros de todas as origens na ordem do
leiaute e os filhos sob o próprio pai. Cadastros (0150, 0200, I050...) são
juntados pela chave: vale o primeiro, e os filhos que só existem nos demais são
acrescentados. Registros únicos (0005, E110, M200...) também saem uma vez; os
documentos são todos mantidos. Uma linha que não cabe no leiaute interrompe a
mescla com ``SpedParseError``, em vez de sumir do resultado.

Por padrão os campos de apuração são recalculados a partir dos detalhes
mesclados (ver ``analysis.apuracao``).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Final, TypeAlias

from sped.analysis._records import (
    CONTROL_CODES,
    get_field,
    is_closing,
    is_opener,
    lossless_records,
    raw_without_register,
    set_field,
)
from sped.analysis.apuracao import recompute_apuracao
from sped.analysis.periods import MONTHLY_OBLIGATIONS, PeriodError, parse_date
from sped.core.hierarchy import level_of
from sped.core.reader import SpedParseError, SpedReader
from sped.core.types import Layout, Record
from sped.core.writer import OutputRecord, write
from sped.layouts import detect_layout

#: Registros que ocorrem uma vez no arquivo (ou no registro pai).
_UNIQUE: Final[dict[str, frozenset[str]]] = {
    "efd_icmsipi": frozenset({"0002", "0005", "0100", "1010", "E110"}),
    "efd_contribuicoes": frozenset({"0110", "M200", "M600"}),
    "ecd": frozenset({"I010", "I030", "J900"}),
    "ecf": frozenset({"0010", "0020", "0021", "0030"}),
}

#: Cadastros e a chave que os identifica dentro do registro pai (nomes
#: publicados no leiaute oficial).
_KEYS: Final[dict[str, dict[str, tuple[str, ...]]]] = {
    "efd_icmsipi": {
        "0150": ("COD_PART",),
        "0190": ("UNID",),
        "0200": ("COD_ITEM",),
        "0300": ("COD_IND_BEM",),
        "0400": ("COD_NAT",),
        "0450": ("COD_INF",),
        "0460": ("COD_OBS",),
        "0500": ("COD_CTA",),
        "0600": ("COD_CCUS",),
        "E100": ("DT_INI", "DT_FIN"),
    },
    "efd_contribuicoes": {
        "0140": ("CNPJ",),
        "0150": ("COD_PART",),
        "0190": ("UNID",),
        "0200": ("COD_ITEM",),
        "0400": ("COD_NAT",),
        "0450": ("COD_INF",),
        "0500": ("COD_CTA",),
        "0600": ("COD_CCUS",),
    },
    "ecd": {
        "0150": ("COD_PART",),
        "I050": ("COD_CTA",),
        "I075": ("COD_HIST",),
        "I100": ("COD_CCUS",),
    },
    "ecf": {"J050": ("COD_CTA",), "J100": ("COD_CCUS",)},
}

#: Registros que se repetem com conteúdos diferentes: só a cópia idêntica sai.
_DISTINCT: Final[dict[str, frozenset[str]]] = {
    "efd_icmsipi": frozenset({"0015"}),
    "efd_contribuicoes": frozenset({"0035", "0100", "0111", "0120"}),
    "ecd": frozenset({"0007", "0020", "0035", "I012", "I020", "J930", "J932", "J935"}),
    "ecf": frozenset({"0035", "0930"}),
}

#: O leiaute publicado da ECD não traz o nível do bloco C; estes são os do
#: bloco I, que tem a mesma estrutura (plano de contas, saldos, resultado).
_ECD_BLOCK_C_LEVELS: Final[dict[str, int]] = {
    "C040": 2,
    "C050": 3,
    "C051": 4,
    "C052": 4,
    "C150": 3,
    "C155": 4,
    "C600": 3,
    "C650": 4,
}

#: Pai obrigatório dos detalhes que não podem trocar de documento.
_PARENTS: Final[dict[str, str]] = {
    "C170": "C100",
    "C190": "C100",
    "D190": "D100",
    "E110": "E100",
    "I155": "I150",
    "I250": "I200",
}

_Identity: TypeAlias = tuple[object, ...]


class _Node:
    """Um registro e os registros filhos, na ordem do arquivo."""

    __slots__ = ("children", "code", "values")

    def __init__(self, code: str, values: tuple[str, ...]) -> None:
        self.code = code
        self.values = values
        self.children: list[_Node] = []

    def signature(self) -> _Identity:
        return (self.code, self.values, *(child.signature() for child in self.children))


def _level(record: Record, layout: Layout) -> int:
    if layout.obrigacao == "ecd" and record.code in _ECD_BLOCK_C_LEVELS:
        return _ECD_BLOCK_C_LEVELS[record.code]
    return level_of(record, layout)


def _load(source: Path, layout: Layout, root: _Node, closing: list[OutputRecord]) -> None:
    """Acrescenta os blocos de ``source`` a ``root``; 9001 vai para ``closing``."""
    stack: list[tuple[int, _Node]] = [(0, root)]
    for record in lossless_records(source, layout):
        code = record.code
        if code in CONTROL_CODES or is_closing(code):
            continue
        node = _Node(code, tuple(raw_without_register(record)))
        if code == "9001":
            closing.append((code, node.values))
            continue
        level = max(1, _level(record, layout))
        while stack[-1][0] >= level:
            stack.pop()
        parent = _PARENTS.get(code)
        if parent in layout.registers and all(item.code != parent for _, item in stack):
            raise SpedParseError(record.line_no, f"{source}: {code} sem o registro pai {parent}")
        stack[-1][1].children.append(node)
        stack.append((level, node))


def _identity(node: _Node, layout: Layout) -> _Identity | None:
    """Identidade do registro entre os irmãos, ou ``None`` se todos ficam."""
    code, obrigacao = node.code, layout.obrigacao
    if is_opener(code) or code in _UNIQUE.get(obrigacao, ()):
        return (code,)
    keys = _KEYS.get(obrigacao, {}).get(code)
    if keys is not None:
        return (code, *(get_field((code, node.values), layout, name) for name in keys))
    if code in _DISTINCT.get(obrigacao, ()):
        return (code, node.values)
    return None


def _order(code: str) -> tuple[int, str]:
    """Ordem dos blocos: 0, letras, 1 e 9; dentro deles, a do código."""
    block = {"0": 0, "1": 2, "9": 3}.get(code[0], 1)
    return block, code


def _fold(kept: _Node, other: _Node, layout: Layout) -> None:
    """Junta ``other`` a ``kept``, que têm a mesma identidade."""
    if is_opener(kept.code) and other.values[:1] == ("0",):
        # Indicador de movimento: o bloco tem dados se alguma origem tiver.
        kept.values = other.values
    elif kept.code == "1010":
        # Um "S" (registro obrigatório) de qualquer origem prevalece.
        pairs = zip(kept.values, other.values, strict=False)
        kept.values = tuple("S" if "S" in pair else pair[0] for pair in pairs)
    registration = kept.code in _KEYS.get(layout.obrigacao, {}) and kept.code != "E100"
    repeated = Counter(child.signature() for child in kept.children) if registration else Counter()
    for child in other.children:
        signature = child.signature() if registration else ()
        if repeated[signature]:
            repeated[signature] -= 1
        else:
            kept.children.append(child)


def _emit(siblings: list[_Node], layout: Layout) -> Iterator[OutputRecord]:
    """Registros de uma lista de irmãos, juntados e na ordem do leiaute."""
    kept: list[_Node] = []
    known: dict[_Identity, _Node] = {}
    for node in siblings:
        identity = _identity(node, layout)
        first = None if identity is None else known.setdefault(identity, node)
        if first is None or first is node:
            kept.append(node)
        else:
            _fold(first, node, layout)
    kept.sort(key=lambda node: _order(node.code))
    for node in kept:
        yield node.code, node.values
        yield from _emit(node.children, layout)


def _header(path: Path, layout: Layout) -> OutputRecord:
    with SpedReader(path, layout=layout, strict=False) as reader:
        record = next(iter(reader.iter_records()), None)
    if record is None or record.code != "0000":
        raise ValueError(f"{path}: arquivo sem registro 0000")
    return record.code, tuple(raw_without_register(record))


def merge_files(
    paths: Sequence[str | Path],
    destination: str | Path,
    *,
    layout: Layout | None = None,
    refresh: bool = True,
) -> Path:
    """Mescla ``paths`` em ``destination`` e devolve o caminho gravado."""
    sources = [Path(path) for path in paths]
    if not sources:
        raise ValueError("ao menos um arquivo deve ser informado")
    chosen = layout or detect_layout(sources[0])
    for source in sources[1:]:
        other = detect_layout(source)
        if (other.obrigacao, other.cod_ver) != (chosen.obrigacao, chosen.cod_ver):
            raise ValueError(
                f"leiautes incompatíveis: {source} é {other.obrigacao}/{other.cod_ver}"
            )

    headers = [_header(source, chosen) for source in sources]
    starts = [get_field(header, chosen, "DT_INI") for header in headers]
    ends = [get_field(header, chosen, "DT_FIN") for header in headers]
    if not all(starts) or not all(ends):
        raise ValueError("todo arquivo deve informar DT_INI e DT_FIN no registro 0000")
    if chosen.obrigacao in MONTHLY_OBLIGATIONS:
        months = sorted({(day.year, day.month) for day in map(parse_date, starts + ends)})
        if len(months) > 1:
            first, last = months[0], months[-1]
            raise PeriodError(
                f"{chosen.obrigacao} é mensal: os arquivos vão de {first[1]:02d}/{first[0]} "
                f"a {last[1]:02d}/{last[0]}; mescle apenas arquivos do mesmo mês"
            )
    first_header = headers[0]
    start = min(starts, key=parse_date)
    end = max(ends, key=parse_date)
    header = set_field(set_field(first_header, chosen, "DT_INI", start), chosen, "DT_FIN", end)

    # Lê tudo antes de abrir o destino: um erro na leitura não o trunca.
    root = _Node(*header)
    closing: list[OutputRecord] = []
    for source in sources:
        _load(source, chosen, root, closing)

    def records() -> Iterable[OutputRecord]:
        yield header
        yield from _emit(root.children, chosen)
        yield from closing[:1]

    target = Path(destination)
    write(records(), target, layout=chosen)
    if refresh and chosen.obrigacao in {"efd_icmsipi", "efd_contribuicoes"}:
        recompute_apuracao(target, target, layout=chosen)
    return target
