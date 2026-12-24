"""Regras de documentos fiscais e cadastros (plano P2-5).

* C100 x C190 (VL_BC_ICMS, VL_ICMS, VL_BC_ICMS_ST, VL_ICMS_ST, VL_IPI);
* chave de acesso da NF-e/NFC-e (dígito verificador, CNPJ, ano/mês, UF,
  série e número);
* datas do documento dentro do período do registro 0000;
* C100 duplicado pela chave do registro;
* Inscrição Estadual (dígito verificador por UF) e código de município IBGE.

Fonte: Guia Prático EFD ICMS/IPI v3.1.7 (registros 0000, 0150 e C100). As
regras de documento só se aplicam à EFD ICMS/IPI; IE e COD_MUN valem para
qualquer obrigação que traga esses campos. O estado guardado é limitado a
um documento C100 por vez, ao cadastro 0150 (COD_PART -> CNPJ/CPF) e a um
inteiro de 64 bits por C100 para a detecção de duplicados.
"""

from __future__ import annotations

import hashlib
from datetime import date, timedelta
from decimal import Decimal
from typing import Final

from sped.core.types import Record
from sped.validation.context import ValidationContext, money, number
from sped.validation.ie import SUPPORTED_UFS, valid_ie
from sped.validation.tables import ibge_code_of_uf, municipios, uf_by_ibge_prefix

#: Totais do C100 que devem igualar a soma dos C190 (Guia 3.1.7, p. 67).
C100_C190_FIELDS: Final[tuple[str, ...]] = (
    "VL_BC_ICMS",
    "VL_ICMS",
    "VL_BC_ICMS_ST",
    "VL_ICMS_ST",
    "VL_IPI",
)

#: Situações sem registro analítico: cancelado (02, 03), denegado (04) e
#: numeração inutilizada (05) (Guia Prático, subseção 1.3).
_NO_ANALYTIC: Final[frozenset[str]] = frozenset({"02", "03", "04", "05"})

#: COD_MUN aceito para participante no exterior (Guia 3.1.7, 0150 campo 08).
_EXTERIOR: Final = "9999999"

_ONE_DAY: Final = timedelta(days=1)

_KEY_WEIGHTS: Final[tuple[int, ...]] = tuple(2 + i % 8 for i in range(43))


def nfe_key_check_digit(first43: str) -> int:
    """Check digit of an NF-e/NFC-e access key (módulo 11, pesos 2 a 9).

    The 43 digits are weighted 2, 3, ..., 9, 2, 3, ... from right to left;
    the digit is ``0`` when the remainder of the sum by 11 is 0 or 1, and
    ``11 - remainder`` otherwise (Manual de Orientação do Contribuinte da
    NF-e, "cálculo do dígito verificador da chave de acesso").
    """
    if len(first43) != 43 or not first43.isdigit():
        raise ValueError("a chave sem DV deve ter 43 dígitos")
    total = sum(
        int(digit) * weight for digit, weight in zip(reversed(first43), _KEY_WEIGHTS, strict=True)
    )
    remainder = total % 11
    return 0 if remainder < 2 else 11 - remainder


def key_problem(key: str) -> str | None:
    """Return why ``key`` is not a well-formed access key, or ``None``.

    Keys whose CNPJ part has letters (alphanumeric CNPJ) are only checked
    for length: the check-digit rule for them is not verified here.
    """
    if len(key) != 44:
        return f"tem {len(key)} posições (esperado 44)"
    if not key.isdigit():
        if key[:6].isdigit() and key[20:].isdigit() and key[6:20].isalnum():
            return None
        return "contém caracteres inválidos"
    if nfe_key_check_digit(key[:43]) != int(key[43]):
        return (
            f"dígito verificador {key[43]} não confere (esperado {nfe_key_check_digit(key[:43])})"
        )
    return None


def _as_date(record: Record, name: str) -> date | None:
    value = record.get(name)
    return value if isinstance(value, date) else None


def _stable_hash(parts: tuple[str, ...]) -> int:
    digest = hashlib.blake2b("\x1f".join(parts).encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big")


def check_periodo(ctx: ValidationContext) -> None:
    """EFD ICMS/IPI and EFD-Contribuições cover a single calendar month.

    Both guides validate that DT_INI and DT_FIN of 0000 are in the same
    month/year. The EFD-Contribuições guide also requires the first and last
    day of the month unless IND_SIT_ESP (situação especial: abertura,
    encerramento, fusão, cisão, incorporação) is filled. The EFD ICMS/IPI
    guide allows other days for events it does not encode in a field, so
    only the month is checked there.
    """
    if ctx.layout.obrigacao not in {"efd_icmsipi", "efd_contribuicoes"}:
        return
    opening = ctx.first("0000")
    if opening is None:
        return
    start, end = _as_date(opening, "DT_INI"), _as_date(opening, "DT_FIN")
    if start is None or end is None:
        return
    detail = ""
    if end < start:
        detail = "DT_FIN anterior a DT_INI"
    elif (start.year, start.month) != (end.year, end.month):
        detail = "DT_INI e DT_FIN devem estar no mesmo mês/ano (escrituração mensal)"
    elif ctx.layout.obrigacao == "efd_contribuicoes" and not opening.raw_get("IND_SIT_ESP"):
        last_day = (date(end.year + end.month // 12, end.month % 12 + 1, 1) - _ONE_DAY).day
        if start.day != 1 or end.day != last_day:
            detail = "sem situação especial, o período vai do primeiro ao último dia do mês"
    if detail:
        ctx.emit_id(
            "SPED-PERIODO-001",
            line=opening.line_no,
            code="0000",
            start=start.strftime("%d%m%Y"),
            end=end.strftime("%d%m%Y"),
            detail=detail,
        )


def check_vigencia(ctx: ValidationContext) -> None:
    """EFD ICMS/IPI: COD_VER must be the layout in force on 0000.DT_FIN.

    Guia Prático EFD ICMS/IPI v3.2.4, registro 0000 campo 02 (p. 29).
    """
    opening = ctx.first("0000")
    if ctx.layout.obrigacao != "efd_icmsipi" or opening is None:
        return
    end = _as_date(opening, "DT_FIN")
    if end is None:
        return
    first, last = ctx.layout.valid_from, ctx.layout.valid_to
    if not first <= end.isoformat() <= last:
        ctx.emit_id(
            "SPED-VERSAO-001",
            line=opening.line_no,
            code="0000",
            value=ctx.layout.cod_ver,
            first=first,
            last=last,
            end=end.isoformat(),
        )


class RegistrationChecks:
    """IE e COD_MUN em qualquer registro que os traga."""

    def __init__(self) -> None:
        self.municipios = municipios()
        self.prefixes = uf_by_ibge_prefix()
        self.unchecked_ufs: set[str] = set()
        self.layout_fields: dict[str, tuple[tuple[str, ...], bool]] = {}

    def _fields_of(self, record: Record) -> tuple[tuple[str, ...], bool]:
        cached = self.layout_fields.get(record.code)
        if cached is None:
            names = [field.definition.name for field in record.fields]
            municipal = tuple(n for n in names if n == "COD_MUN" or n.startswith("COD_MUN_"))
            cached = (municipal, "IE" in names)
            self.layout_fields[record.code] = cached
        return cached

    def feed(self, record: Record, ctx: ValidationContext) -> None:
        municipal, has_ie = self._fields_of(record)
        for name in municipal:
            self._check_municipio(record, name, ctx)
        if has_ie:
            self._check_ie(record, ctx)

    def _check_municipio(self, record: Record, name: str, ctx: ValidationContext) -> None:
        value = record.raw_get(name)
        if not value or value == _EXTERIOR or value in self.municipios:
            return
        ctx.emit_id(
            "SPED-TAB-MUN-001",
            line=record.line_no,
            code=record.code,
            register=record.code,
            field=name,
            value=value,
        )

    def _check_ie(self, record: Record, ctx: ValidationContext) -> None:
        ie = record.raw_get("IE")
        if not ie:
            return
        uf = record.raw_get("UF")
        if not uf:
            uf = self.prefixes.get(record.raw_get("COD_MUN")[:2], "")
        if not uf:
            return
        result = valid_ie(uf, ie)
        if result is None:
            if uf not in self.unchecked_ufs:
                self.unchecked_ufs.add(uf)
                ctx.emit_id(
                    "SPED-TAB-IE-002",
                    line=record.line_no,
                    code=record.code,
                    uf=uf,
                    supported=", ".join(sorted(SUPPORTED_UFS)),
                )
            return
        if not result:
            ctx.emit_id(
                "SPED-TAB-IE-001",
                line=record.line_no,
                code=record.code,
                register=record.code,
                value=ie,
                uf=uf,
            )


class DocumentChecks:
    """C100: totais x C190, chave de acesso, datas e duplicidade."""

    def __init__(self, obrigacao: str) -> None:
        self.enabled = obrigacao == "efd_icmsipi"
        self.dt_fin: date | None = None
        self.cnpj = ""
        self.uf = ""
        self.participants: dict[str, str] = {}
        self.seen: dict[int, int] = {}
        self.document: Record | None = None
        self.sums: dict[str, Decimal] = {}
        self.analytic = 0

    def feed(self, record: Record, ctx: ValidationContext) -> None:
        if not self.enabled:
            return
        code = record.code
        if self.document is not None and not (code.startswith("C1") and code != "C100"):
            self._close(ctx)
        if code == "0000":
            self.dt_fin = _as_date(record, "DT_FIN")
            self.cnpj = record.raw_get("CNPJ")
            self.uf = record.raw_get("UF")
        elif code == "0150":
            cnpj = record.raw_get("CNPJ")
            cpf = record.raw_get("CPF")
            # The key carries the emitter's CNPJ, or "000" + CPF for a person.
            self.participants[record.raw_get("COD_PART")] = cnpj or (f"000{cpf}" if cpf else "")
        elif code == "C100":
            self._open(record, ctx)
        elif code == "C190" and self.document is not None:
            self.analytic += 1
            for name in C100_C190_FIELDS:
                self.sums[name] += number(record, name)

    def finish(self, ctx: ValidationContext) -> None:
        if self.document is not None:
            self._close(ctx)

    def _open(self, record: Record, ctx: ValidationContext) -> None:
        self.document = record
        self.sums = dict.fromkeys(C100_C190_FIELDS, Decimal(0))
        self.analytic = 0
        self._check_duplicate(record, ctx)
        self._check_dates(record, ctx)
        key = record.raw_get("CHV_NFE")
        if key and record.raw_get("COD_MOD") in {"55", "65"}:
            self._check_key(record, key, ctx)

    def _close(self, ctx: ValidationContext) -> None:
        document = self.document
        self.document = None
        if document is None or not self.analytic:
            return
        if document.raw_get("COD_SIT") in _NO_ANALYTIC:
            return
        for name in C100_C190_FIELDS:
            stated = number(document, name)
            computed = self.sums[name]
            if stated != computed:
                ctx.emit_id(
                    "SPED-TOT-ICMS-C100-001",
                    line=document.line_no,
                    code="C100",
                    field=name,
                    stated=money(stated),
                    computed=money(computed),
                )

    def _check_duplicate(self, record: Record, ctx: ValidationContext) -> None:
        # Chave do registro (Guia 3.1.7, p. 64): COD_PART só entra para
        # documentos de terceiros (IND_EMIT = 1).
        emit = record.raw_get("IND_EMIT")
        names = ["IND_OPER", "IND_EMIT", "COD_MOD", "COD_SIT", "SER", "NUM_DOC", "CHV_NFE"]
        if emit == "1":
            names.insert(2, "COD_PART")
        parts = tuple(record.raw_get(name) for name in names)
        digest = _stable_hash(parts)
        first = self.seen.setdefault(digest, record.line_no)
        if first != record.line_no:
            ctx.emit_id(
                "SPED-DUP-C100-001",
                line=record.line_no,
                code="C100",
                first=first,
                value="|".join(parts),
            )

    def _check_dates(self, record: Record, ctx: ValidationContext) -> None:
        dt_doc = _as_date(record, "DT_DOC")
        dt_e_s = _as_date(record, "DT_E_S")
        if self.dt_fin is not None:
            for name, value in (("DT_DOC", dt_doc), ("DT_E_S", dt_e_s)):
                if value is not None and value > self.dt_fin:
                    ctx.emit_id(
                        "SPED-DT-001",
                        line=record.line_no,
                        code="C100",
                        field=name,
                        value=value.strftime("%d%m%Y"),
                        expected=self.dt_fin.strftime("%d%m%Y"),
                    )
        if dt_doc is not None and dt_e_s is not None and dt_e_s < dt_doc:
            ctx.emit_id(
                "SPED-DT-002",
                line=record.line_no,
                code="C100",
                value=dt_e_s.strftime("%d%m%Y"),
                expected=dt_doc.strftime("%d%m%Y"),
            )

    def _check_key(self, record: Record, key: str, ctx: ValidationContext) -> None:
        line = record.line_no
        problem = key_problem(key)
        if problem is not None:
            ctx.emit_id("SPED-CHV-001", line=line, code="C100", value=key, detail=problem)
            if len(key) != 44:
                return
        own = record.raw_get("IND_EMIT") == "0"
        self._check_key_cnpj(record, key, own=own, ctx=ctx)
        dt_doc = _as_date(record, "DT_DOC")
        year_month = key[2:6]
        if dt_doc is not None and year_month.isdigit():
            key_month = (2000 + int(year_month[:2])) * 100 + int(year_month[2:])
            if key_month > dt_doc.year * 100 + dt_doc.month:
                ctx.emit_id(
                    "SPED-CHV-003",
                    line=line,
                    code="C100",
                    value=f"{year_month[2:]}/20{year_month[:2]}",
                    expected=dt_doc.strftime("%m/%Y"),
                )
        expected_uf = ibge_code_of_uf().get(self.uf)
        if own and expected_uf is not None and key[:2] != expected_uf:
            ctx.emit_id("SPED-CHV-004", line=line, code="C100", value=key[:2], expected=expected_uf)
        for name, start, end in (("SER", 22, 25), ("NUM_DOC", 25, 34)):
            value = record.raw_get(name)
            part = key[start:end]
            if value.isdigit() and part.isdigit() and int(value) != int(part):
                ctx.emit_id(
                    "SPED-CHV-005", line=line, code="C100", field=name, value=value, expected=part
                )

    def _check_key_cnpj(
        self, record: Record, key: str, *, own: bool, ctx: ValidationContext
    ) -> None:
        key_cnpj = key[6:20]
        if own:
            # Emissão própria: CNPJ base da chave = CNPJ base do 0000 (p. 66).
            if self.cnpj and key_cnpj[:8] != self.cnpj[:8]:
                ctx.emit_id(
                    "SPED-CHV-002",
                    line=record.line_no,
                    code="C100",
                    value=key_cnpj,
                    expected=self.cnpj,
                    origin="CNPJ base do registro 0000",
                )
            return
        # Terceiros: o emitente é o participante. Séries 890-899 são da NF-e
        # avulsa, cuja chave traz o CNPJ do fisco emissor; não se compara.
        if 890 <= int(key[22:25] if key[22:25].isdigit() else 0) <= 899:
            return
        participant = self.participants.get(record.raw_get("COD_PART"), "")
        if participant and key_cnpj != participant:
            ctx.emit_id(
                "SPED-CHV-002",
                line=record.line_no,
                code="C100",
                value=key_cnpj,
                expected=participant,
                origin=f"0150 do participante {record.raw_get('COD_PART')}",
            )
