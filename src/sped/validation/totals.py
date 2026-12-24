"""Regras de totalização por obrigação, segundo os manuais oficiais.

Cada fórmula aplicada aqui está documentada no campo correspondente do leiaute
oficial (ver ``src/sped/validation/rules.py`` para as fontes e seções). As
verificações consomem registros um a um e guardam apenas agregados, mantendo
memória constante mesmo em arquivos de vários GB.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final

from sped.core.types import Record
from sped.validation.context import ValidationContext, money, number

ZERO: Final = Decimal(0)

#: Códigos de registro que alimentam a apuração do ICMS (ver DEBIT_REGISTERS e
#: CREDIT_REGISTERS abaixo, extraídos do Guia Prático EFD ICMS/IPI v3.2.4).
DEBIT_REGISTERS: Final[tuple[str, ...]] = (
    "C190",
    "C320",
    "C390",
    "C490",
    "C590",
    "C690",
    "C790",
    "C850",
    "C890",
    "D190",
    "D300",
    "D390",
    "D410",
    "D590",
    "D690",
    "D696",
    "D730",
    "D760",
)
CREDIT_REGISTERS: Final[tuple[str, ...]] = ("C190", "C590", "D190", "D590", "D730")
EXCLUDED_COD_SIT: Final = frozenset({"01", "07", "10"})

#: Guia Prático EFD-Contribuições v1.35, M200/M600 campos 02 e 09.
COD_CONT_NC: Final = frozenset({"01", "02", "03", "04", "32", "71"})
COD_CONT_CUM: Final = frozenset({"31", "32", "51", "52", "53", "54", "72"})

#: C190 campos 06 a 09 e 11 ← soma dos campos correspondentes dos C170. O campo
#: 10 (VL_RED_BC) não entra: o Guia não o liga aos C170 (p. 108).
C190_SUMS: Final[tuple[tuple[str, str], ...]] = (
    ("VL_BC_ICMS", "VL_BC_ICMS"),
    ("VL_ICMS", "VL_ICMS"),
    ("VL_BC_ICMS_ST", "VL_BC_ICMS_ST"),
    ("VL_ICMS_ST", "VL_ICMS_ST"),
    ("VL_IPI", "VL_IPI"),
)
C190_COMPARE_FIELDS: Final[tuple[str, ...]] = (
    "VL_BC_ICMS",
    "VL_ICMS",
    "VL_BC_ICMS_ST",
    "VL_ICMS_ST",
    "VL_IPI",
)
E110_DEBIT_FIELDS: Final[tuple[str, ...]] = (
    "VL_TOT_DEBITOS",
    "VL_AJ_DEBITOS",
    "VL_TOT_AJ_DEBITOS",
    "VL_ESTORNOS_CRED",
)
E110_CREDIT_FIELDS: Final[tuple[str, ...]] = (
    "VL_TOT_CREDITOS",
    "VL_AJ_CREDITOS",
    "VL_TOT_AJ_CREDITOS",
    "VL_ESTORNOS_DEB",
)


@dataclass(frozen=True, slots=True)
class IcmsTotals:
    """Débitos e créditos de ICMS apurados dos registros de documento."""

    debitos: Decimal
    creditos: Decimal


#: Documento de cada registro de detalhe (COD_SIT, IND_OPER) e campos de data
#: que o situam no período do E100, em ordem de preferência (E110 campo 02).
_ICMS_DOCUMENTS: Final[dict[str, tuple[str, tuple[str, ...]]]] = {
    "C190": ("C100", ("DT_E_S", "DT_DOC")),
    "C320": ("C300", ("DT_DOC",)),
    "C390": ("C350", ("DT_DOC",)),
    "C490": ("C405", ("DT_DOC",)),
    "C590": ("C500", ("DT_E_S", "DT_DOC")),
    "C690": ("C600", ("DT_DOC",)),
    "C790": ("C700", ("DT_DOC_FIN",)),
    "C850": ("C800", ("DT_DOC",)),
    "C890": ("C860", ("DT_DOC",)),
    "D190": ("D100", ("DT_A_P", "DT_DOC")),
    "D300": ("D300", ("DT_DOC",)),
    "D390": ("D355", ("DT_DOC",)),
    "D410": ("D400", ("DT_DOC",)),
    "D590": ("D500", ("DT_A_P", "DT_DOC")),
    "D690": ("D600", ("DT_DOC",)),
    "D696": ("D695", ("DT_DOC_FIN",)),
    "D730": ("D700", ("DT_E_S", "DT_DOC")),
    "D760": ("D750", ("DT_DOC",)),
}
_ICMS_DOCUMENT_CODES: Final[frozenset[str]] = frozenset(
    code for code, _ in _ICMS_DOCUMENTS.values()
)


def _as_date(raw: str) -> date | None:
    try:
        return date(int(raw[4:8]), int(raw[2:4]), int(raw[0:2]))
    except ValueError:
        return None


class IcmsLedger:
    """Débitos e créditos de ICMS por data, em memória limitada.

    Fonte: Guia Prático EFD ICMS/IPI v3.2.4, E110 campos 02 e 06 (p. 227):

    * documentos extemporâneos (``COD_SIT`` 01, 07 e 10) não entram nos
      débitos; seus créditos entram no primeiro período de apuração;
    * CFOP 1605 (entrada) soma nos débitos e CFOP 5605 (saída) nos créditos.
    """

    def __init__(self) -> None:
        self._documents: dict[str, Record] = {}
        self._days: dict[date | None, tuple[Decimal, Decimal]] = {}
        self._late_credit = ZERO

    def feed(self, record: Record) -> None:
        """Contabiliza um registro (documentos devem preceder seus detalhes)."""
        code = record.code
        if code in _ICMS_DOCUMENT_CODES:
            self._documents[code] = record
        source = _ICMS_DOCUMENTS.get(code)
        if source is None:
            return
        document = self._documents.get(source[0])
        has_credit = code in CREDIT_REGISTERS
        operation = document.raw_get("IND_OPER") if document is not None and has_credit else ""
        is_debit = not has_credit or operation == "1"
        cfop = record.raw_get("CFOP")
        if (is_debit and cfop == "5605") or (not is_debit and cfop == "1605"):
            is_debit = not is_debit
            if not is_debit and not has_credit:
                return
        value = number(record, "VL_ICMS")
        if document is not None and document.raw_get("COD_SIT") in EXCLUDED_COD_SIT:
            if not is_debit:
                self._late_credit += value
            return
        day = None
        if document is not None:
            raw = next((raw for name in source[1] if (raw := document.raw_get(name))), "")
            day = _as_date(raw)
        debitos, creditos = self._days.get(day, (ZERO, ZERO))
        self._days[day] = (debitos + value, creditos) if is_debit else (debitos, creditos + value)

    def totals(self) -> IcmsTotals:
        """Totais do arquivo inteiro."""
        return IcmsTotals(
            sum((value[0] for value in self._days.values()), ZERO),
            sum((value[1] for value in self._days.values()), self._late_credit),
        )

    def by_period(self, periods: Sequence[Record | None]) -> list[IcmsTotals]:
        """Totais de cada E110, dado o E100 a que ele pertence.

        Com um único período, todo o arquivo pertence a ele. Documentos sem
        data ficam no primeiro período.
        """
        if len(periods) <= 1:
            return [self.totals() for _ in periods]
        bounds = [
            (_as_date(period.raw_get("DT_INI")), _as_date(period.raw_get("DT_FIN")))
            if period is not None
            else (None, None)
            for period in periods
        ]
        first = min(range(len(bounds)), key=lambda index: bounds[index][0] or date.max)
        result = []
        for index, (start, end) in enumerate(bounds):
            debitos, creditos = ZERO, self._late_credit if index == first else ZERO
            for day, (debito, credito) in self._days.items():
                inside = (
                    index == first
                    if day is None
                    else start is not None and end is not None and start <= day <= end
                )
                if inside:
                    debitos += debito
                    creditos += credito
            result.append(IcmsTotals(debitos, creditos))
        return result


def compute_icms_totals(records: Iterable[Record]) -> IcmsTotals:
    """Soma VL_ICMS dos registros de débito/crédito do arquivo inteiro.

    Aplica as regras de :class:`IcmsLedger`, as mesmas do validador.
    """
    ledger = IcmsLedger()
    for record in records:
        ledger.feed(record)
    return ledger.totals()


def compute_e110_totals(records: Iterable[Record]) -> dict[int, IcmsTotals]:
    """Débitos e créditos do período de cada E110, pela linha do E110."""
    ledger = IcmsLedger()
    lines: list[int] = []
    periods: list[Record | None] = []
    current: Record | None = None
    for record in records:
        if record.code == "E100":
            current = record
        elif record.code == "E110":
            lines.append(record.line_no)
            periods.append(current)
        else:
            ledger.feed(record)
    return dict(zip(lines, ledger.by_period(periods), strict=True))


def compute_e110_fields(record: Record, totals: IcmsTotals) -> dict[str, Decimal]:
    """Campos apuráveis do E110, segundo o Guia Prático EFD ICMS/IPI v3.2.4."""
    debitos = sum((number(record, name) for name in E110_DEBIT_FIELDS), ZERO)
    creditos = sum((number(record, name) for name in E110_CREDIT_FIELDS), ZERO)
    saldo = debitos - creditos - number(record, "VL_SLD_CREDOR_ANT")
    # Campos 13 e 14 (p. 228): dedução maior que o saldo devedor zera o ICMS a
    # recolher, e o excedente soma-se ao saldo credor a transportar.
    liquido = saldo - number(record, "VL_TOT_DED")
    return {
        "VL_TOT_DEBITOS": totals.debitos,
        "VL_TOT_CREDITOS": totals.creditos,
        "VL_SLD_APURADO": max(ZERO, saldo),
        "VL_ICMS_RECOLHER": max(ZERO, max(ZERO, saldo) - number(record, "VL_TOT_DED")),
        "VL_SLD_CREDOR_TRANSPORTAR": max(ZERO, -liquido),
    }


def compute_detail_fields(record: Record, acres_bc: str, reduc_bc: str) -> dict[str, Decimal]:
    """VL_BC_CONT_AJUS e VL_CONT_PER de M210/M610 (Guia EFD-Contribuições v1.35)."""
    return {
        "VL_BC_CONT_AJUS": (
            number(record, "VL_BC_CONT") + number(record, acres_bc) - number(record, reduc_bc)
        ),
        "VL_CONT_PER": (
            number(record, "VL_CONT_APUR")
            + number(record, "VL_AJUS_ACRES")
            - number(record, "VL_AJUS_REDUC")
            - number(record, "VL_CONT_DIFER")
            + number(record, "VL_CONT_DIFER_ANT")
        ),
    }


def compute_cont_summary(records: Iterable[Record], code: str, codes: frozenset[str]) -> Decimal:
    """Soma VL_CONT_PER de ``code`` filtrando COD_CONT (M200/M600)."""
    return sum(
        (
            number(record, "VL_CONT_PER")
            for record in records
            if record.code == code and record.raw_get("COD_CONT") in codes
        ),
        ZERO,
    )


def compute_consolidation(record: Record) -> dict[str, Decimal]:
    """Campos 05, 08, 12 e 13 de M200/M600 (Guia EFD-Contribuições v1.35)."""
    due = (
        number(record, "VL_TOT_CONT_NC_PER")
        - number(record, "VL_TOT_CRED_DESC")
        - number(record, "VL_TOT_CRED_DESC_ANT")
    )
    nc_rec = due - number(record, "VL_RET_NC") - number(record, "VL_OUT_DED_NC")
    cum_rec = (
        number(record, "VL_TOT_CONT_CUM_PER")
        - number(record, "VL_RET_CUM")
        - number(record, "VL_OUT_DED_CUM")
    )
    return {
        "VL_TOT_CONT_NC_DEV": due,
        "VL_CONT_NC_REC": nc_rec,
        "VL_CONT_CUM_REC": cum_rec,
        "VL_TOT_CONT_REC": nc_rec + cum_rec,
    }


def compute_saldo_final(
    record: Record, ini_field: str, ind_ini: str, fin_field: str, ind_fin: str
) -> tuple[Decimal, str]:
    """Saldo final contábil: valor absoluto e sinal (D devedor / C credor).

    Fonte: Manual de Orientação da ECD (I155) e da ECF (C155/E155/K155), URLs
    em ``validation.rules.MANUAL_ECD`` e ``validation.rules.MANUAL_ECF``.
    """
    initial = number(record, ini_field)
    if record.raw_get(ind_ini) == "C":
        initial = -initial
    result = initial + number(record, "VL_DEB") - number(record, "VL_CRED")
    return abs(result), ("C" if result < 0 else "D")


def _compare(
    ctx: ValidationContext,
    rule_id: str,
    stated: Decimal,
    computed: Decimal,
    *,
    line: int,
    code: str,
    **extra: object,
) -> None:
    if stated != computed:
        ctx.emit_id(
            rule_id,
            line=line,
            code=code,
            stated=money(stated),
            computed=money(computed),
            **extra,
        )


def _group_key_local(record: Record) -> tuple[str, str, Decimal]:
    # A alíquota é comparada como número: "18" e "18,00" são a mesma.
    return (record.raw_get("CST_ICMS"), record.raw_get("CFOP"), number(record, "ALIQ_ICMS"))


def c190_group_key(record: Record, parent_line: int) -> tuple[int, str, str, Decimal]:
    """Chave de :func:`compute_c190_groups` para um C170 ou C190."""
    return (parent_line, *_group_key_local(record))


def _empty_c190_bucket() -> dict[str, Decimal]:
    return {name: ZERO for name, _ in C190_SUMS}


def itemizes_every_item(document: Record) -> bool:
    """True quando os C170 do C100 trazem todos os itens da nota.

    A NF-e de emissão própria só leva C170 dos itens com C176, C177, C180 ou
    C181 (Guia Prático EFD ICMS/IPI v3.2.4, C100 exceções 2, 6 e 10, pp. 63-64);
    a soma desses itens não representa o documento.
    """
    return not (document.raw_get("COD_MOD") == "55" and document.raw_get("IND_EMIT") == "0")


def compute_c190_groups(
    records: Iterable[Record],
) -> dict[tuple[int, str, str, Decimal], dict[str, Decimal]]:
    """Agrupa C170 por C100/CST/CFOP/ALIQ e soma os campos do C190.

    Fonte: Guia Prático EFD ICMS/IPI v3.2.4, registro C190 campos 06 a 11
    (pp. 107-108). NF-e de emissão própria não entra: ver
    :func:`itemizes_every_item`.
    """
    groups: dict[tuple[int, str, str, Decimal], dict[str, Decimal]] = {}
    current: int | None = None
    for record in records:
        if record.code == "C100":
            current = record.line_no if itemizes_every_item(record) else None
        elif record.code == "C170" and current is not None:
            bucket = groups.setdefault(c190_group_key(record, current), _empty_c190_bucket())
            for c190_field, c170_field in C190_SUMS:
                bucket[c190_field] += number(record, c170_field)
    return groups


class TotalsChecks:
    """Verificações de totalização em uma única passada e memória limitada."""

    def __init__(self, obrigacao: str) -> None:
        self.obrigacao = obrigacao
        self.ledger = IcmsLedger()
        self.current_c100: Record | None = None
        self.c170_sum = ZERO
        self.c190_groups: dict[tuple[str, str, Decimal], dict[str, Decimal]] = {}
        self.c190_seen: set[tuple[str, str, Decimal]] = set()
        #: E110 resume documentos que podem vir depois dele (ex.: arquivos
        #: mesclados), por isso a comparação usa os totais finais.
        self.e110_records: list[Record] = []
        self.e100: Record | None = None
        self.e110_periods: list[Record | None] = []
        self.m210_by_cod: dict[str, Decimal] = {}
        self.m610_by_cod: dict[str, Decimal] = {}
        #: M200/M600 resumem registros que podem vir depois deles no arquivo;
        #: a comparação é feita ao final (um registro por período).
        self.summary_records: list[Record] = []
        self.period: Record | None = None
        self.period_debitos = ZERO
        self.period_creditos = ZERO

    def feed(self, record: Record, ctx: ValidationContext) -> None:
        if self.obrigacao == "efd_icmsipi":
            self._icms_ipi(record, ctx)
        elif self.obrigacao == "efd_contribuicoes":
            self._contribuicoes(record, ctx)
        elif self.obrigacao == "ecd":
            self._ecd(record, ctx)
        elif self.obrigacao == "ecf":
            self._ecf(record, ctx)

    def finish(self, ctx: ValidationContext) -> None:
        if self.obrigacao == "efd_icmsipi":
            self._close_c100(ctx)
            self._finish_e110(ctx)
        elif self.obrigacao == "efd_contribuicoes":
            self._finish_contribuicoes(ctx)
        elif self.obrigacao == "ecd":
            self._close_period(ctx)

    def _finish_contribuicoes(self, ctx: ValidationContext) -> None:
        for record in self.summary_records:
            code = record.code
            bucket = self.m210_by_cod if code == "M200" else self.m610_by_cod
            rule_id = "SPED-TOT-CONTRIB-M200-001" if code == "M200" else "SPED-TOT-CONTRIB-M600-001"
            for field_name, selected in (
                ("VL_TOT_CONT_NC_PER", COD_CONT_NC),
                ("VL_TOT_CONT_CUM_PER", COD_CONT_CUM),
            ):
                _compare(
                    ctx,
                    rule_id,
                    number(record, field_name),
                    sum((value for cod, value in bucket.items() if cod in selected), ZERO),
                    line=record.line_no,
                    code=code,
                    field=field_name,
                )

    # --- EFD ICMS/IPI -------------------------------------------------------

    def _icms_ipi(self, record: Record, ctx: ValidationContext) -> None:
        code = record.code
        if code == "C100":
            self._close_c100(ctx)
            self.current_c100 = record
            self.c170_sum = ZERO
            self.c190_groups = {}
            self.c190_seen = set()
        elif code == "C170":
            if self.current_c100 is not None and itemizes_every_item(self.current_c100):
                self.c170_sum += number(record, "VL_ITEM")
                bucket = self.c190_groups.setdefault(_group_key_local(record), _empty_c190_bucket())
                for c190_field, c170_field in C190_SUMS:
                    bucket[c190_field] += number(record, c170_field)
        elif code == "C190":
            self._check_c190(record, ctx)
        elif code == "E110":
            self.e110_records.append(record)
            self.e110_periods.append(self.e100)
        elif code == "E100":
            self.e100 = record
        self.ledger.feed(record)

    def _close_c100(self, ctx: ValidationContext) -> None:
        if self.current_c100 is None or not self.c170_sum:
            return
        # Só documentos regulares (campo 16, p. 68); nos demais VL_MERC é
        # facultativo. O mesmo campo dispensa todo modelo 55, mas o campo 07 do
        # C170 cobra a soma sempre: a NF-e de terceiros continua conferida.
        if self.current_c100.raw_get("COD_SIT") not in {"00", "01"}:
            return
        _compare(
            ctx,
            "SPED-TOT-ICMS-C170-001",
            number(self.current_c100, "VL_MERC"),
            self.c170_sum,
            line=self.current_c100.line_no,
            code="C100",
        )

    def _finish_e110(self, ctx: ValidationContext) -> None:
        totals = self.ledger.by_period(self.e110_periods)
        for record, period_totals in zip(self.e110_records, totals, strict=True):
            computed = compute_e110_fields(record, period_totals)
            for field_name in ("VL_TOT_DEBITOS", "VL_TOT_CREDITOS"):
                _compare(
                    ctx,
                    "SPED-TOT-ICMS-E110-001",
                    number(record, field_name),
                    computed[field_name],
                    line=record.line_no,
                    code="E110",
                    field=field_name,
                )
            for rule_id, field_name in (
                ("SPED-TOT-ICMS-E110-002", "VL_SLD_APURADO"),
                ("SPED-TOT-ICMS-E110-003", "VL_ICMS_RECOLHER"),
                ("SPED-TOT-ICMS-E110-004", "VL_SLD_CREDOR_TRANSPORTAR"),
            ):
                _compare(
                    ctx,
                    rule_id,
                    number(record, field_name),
                    computed[field_name],
                    line=record.line_no,
                    code="E110",
                )

    def _check_c190(self, record: Record, ctx: ValidationContext) -> None:
        parent = ctx.parent(record, "C100")
        if parent is None:
            return
        key = _group_key_local(record)
        if key in self.c190_seen:
            ctx.emit_id(
                "SPED-TOT-ICMS-C190-002",
                line=record.line_no,
                code="C190",
                value="/".join(record.raw_get(name) for name in ("CST_ICMS", "CFOP", "ALIQ_ICMS")),
            )
        self.c190_seen.add(key)
        matching = self.c190_groups.get(key)
        if matching is None:
            return
        for field_name in C190_COMPARE_FIELDS:
            _compare(
                ctx,
                "SPED-TOT-ICMS-C190-001",
                number(record, field_name),
                matching[field_name],
                line=record.line_no,
                code="C190",
                field=field_name,
            )

    # --- EFD-Contribuições --------------------------------------------------

    def _contribuicoes(self, record: Record, ctx: ValidationContext) -> None:
        code = record.code
        if code in {"M210", "M610"}:
            acres = "VL_AJUS_ACRES_BC_PIS" if code == "M210" else "VL_AJUS_ACRES_BC_COFINS"
            reduc = "VL_AJUS_REDUC_BC_PIS" if code == "M210" else "VL_AJUS_REDUC_BC_COFINS"
            step1 = "SPED-TOT-CONTRIB-M210-001" if code == "M210" else "SPED-TOT-CONTRIB-M610-001"
            step2 = "SPED-TOT-CONTRIB-M210-002" if code == "M210" else "SPED-TOT-CONTRIB-M610-002"
            expected = compute_detail_fields(record, acres, reduc)
            _compare(
                ctx,
                step1,
                number(record, "VL_BC_CONT_AJUS"),
                expected["VL_BC_CONT_AJUS"],
                line=record.line_no,
                code=code,
            )
            _compare(
                ctx,
                step2,
                number(record, "VL_CONT_PER"),
                expected["VL_CONT_PER"],
                line=record.line_no,
                code=code,
            )
            bucket = self.m210_by_cod if code == "M210" else self.m610_by_cod
            cod = record.raw_get("COD_CONT")
            bucket[cod] = bucket.get(cod, ZERO) + number(record, "VL_CONT_PER")
        elif code in {"M200", "M600"}:
            self.summary_records.append(record)
            consolidation_rule = (
                "SPED-TOT-CONTRIB-M200-002" if code == "M200" else "SPED-TOT-CONTRIB-M600-002"
            )
            for field_name, computed in compute_consolidation(record).items():
                _compare(
                    ctx,
                    consolidation_rule,
                    number(record, field_name),
                    computed,
                    line=record.line_no,
                    code=code,
                    field=field_name,
                )

    # --- ECD / ECF ----------------------------------------------------------

    def _ecd(self, record: Record, ctx: ValidationContext) -> None:
        code = record.code
        if code == "I150":
            self._close_period(ctx)
            self.period = record
            self.period_debitos = ZERO
            self.period_creditos = ZERO
        elif code == "I155":
            self.period_debitos += number(record, "VL_DEB")
            self.period_creditos += number(record, "VL_CRED")
            _check_saldo(
                ctx,
                record,
                "SPED-TOT-ECD-002",
                "VL_SLD_INI",
                "IND_DC_INI",
                "VL_SLD_FIN",
                "IND_DC_FIN",
            )

    def _close_period(self, ctx: ValidationContext) -> None:
        if self.period is None or self.period_debitos == self.period_creditos:
            return
        label = f"{self.period.raw_get('DT_INI')}-{self.period.raw_get('DT_FIN')}"
        ctx.emit_id(
            "SPED-TOT-ECD-001",
            line=self.period.line_no,
            code="I150",
            period=label,
            computed=money(self.period_debitos),
            stated=money(self.period_creditos),
        )

    def _ecf(self, record: Record, ctx: ValidationContext) -> None:
        if record.code in {"C155", "E155", "K155"}:
            _check_saldo(
                ctx,
                record,
                "SPED-TOT-ECF-001",
                "VL_SLD_INI",
                "IND_VL_SLD_INI",
                "VL_SLD_FIN",
                "IND_VL_SLD_FIN",
            )


def _check_saldo(  # noqa: PLR0917
    ctx: ValidationContext,
    record: Record,
    rule_id: str,
    ini_field: str,
    ind_ini: str,
    fin_field: str,
    ind_fin: str,
) -> None:
    """saldo final = saldo inicial (com sinal) + débitos - créditos.

    A zero balance may carry either indicator: "quando o saldo for zero, deve
    ser preenchido 'D' ou 'C'" (Manual da ECD, leiaute 9, I155, p. 135;
    Manual da ECF, leiaute 12, K155, p. 146).
    """
    expected_abs, expected_signal = compute_saldo_final(
        record, ini_field, ind_ini, fin_field, ind_fin
    )
    stated = f"{money(number(record, fin_field))}/{record.raw_get(ind_fin) or '-'}"
    computed = f"{money(expected_abs)}/{expected_signal}"
    indicator = record.raw_get(ind_fin)
    if number(record, fin_field) != expected_abs or (
        indicator and expected_abs and indicator != expected_signal
    ):
        ctx.emit_id(
            rule_id,
            line=record.line_no,
            code=record.code,
            stated=stated,
            computed=computed,
        )
