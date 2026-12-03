"""Immutable data model for SPED layouts and records.

All sizes and rules stored here come from the official layout tables; nothing
is guessed.  See ``scripts/generate_layouts.py`` for provenance.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import FrozenInstanceError, dataclass
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Final, TypeAlias

if TYPE_CHECKING:
    from sped.core.validators import RegisterPlan

#: Official field types (section 2.7.1 of the EFD ICMS/IPI layout manual).
FIELD_TYPES: Final[frozenset[str]] = frozenset({"C", "N"})

#: Runs of anything but letters and digits, underscores included, so that a
#: broken ``NUM_DOC__IMP`` collapses to ``NUM_DOC_IMP``.
_NON_IDENTIFIER: Final = re.compile(r"[^A-Z0-9]+")


def normalize_field_name(name: str) -> str:
    """Return the ASCII identifier used for a field mnemonic.

    The official tables print a few mnemonics with accents, lowercase
    letters, hyphens or footnote marks (``MES_REF*``, ``CHV_DOCe``,
    ``TP_CT-e``, ``VL_DEDUÇÕES_ST``, ``NIF/CNPJ``). Field names are the keys
    of :meth:`Record.get`, so they are normalised to ``[A-Z0-9_]``: accents
    are removed, letters upper-cased, other characters become ``_`` and
    trailing marks are dropped. ``Record.get`` normalises its argument too,
    so the printed spelling keeps working.
    """
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    return _NON_IDENTIFIER.sub("_", ascii_name.upper()).strip("_")


#: Numeric fields whose value is an identifier or code (see FieldDef.is_code).
_CODE_PREFIXES: Final[tuple[str, ...]] = ("CNPJ", "CPF", "CST", "COD_", "NUM_DOC", "CHV_")
_CODE_NAMES: Final[frozenset[str]] = frozenset(
    {"CEP", "CFOP", "IE", "NCM", "TIPO_ITEM", "SER", "MES_REF"}
)

#: "formato XXXX onde X ...": a field made of one domain code per position.
_PER_POSITION: Final = re.compile(r"formato\s+X{2,}\s+onde\s+X\b")

#: Obrigatoriedade codes found in the official tables.
OBRIG_CODES: Final[frozenset[str]] = frozenset({"O", "OC", "O*", "N", "NA", "NI"})


@dataclass(frozen=True, slots=True)
class FieldDef:
    """One field of a register, as published in the official table."""

    num: int
    name: str
    ftype: str
    size: int
    exact: bool
    dec: int
    description: str = ""
    required: bool = False
    conditional: bool = False
    valid_values: tuple[str, ...] = ()

    @property
    def is_code(self) -> bool:
        """True for numeric fields that hold identifiers or codes, not quantities.

        CNPJ/CPF, CEP, CST, CFOP, ``COD_*``, ``NUM_DOC*``, ``CHV_*``, IE, NCM,
        TIPO_ITEM, SER, MES_REF, ``IND_*`` of two or more digits and every
        other fixed-size (``NNN*``) integer field of two or more digits carry
        meaningful leading zeros (CNPJ ``00360305000104``, CST ``000``, CEP
        ``01310100``), so :meth:`coerce` keeps them as ``str``.
        """
        if self.ftype != "N" or self.dec != 0 or self.is_date:
            return False
        name = self.name
        if name.startswith(_CODE_PREFIXES) or name in _CODE_NAMES:
            return True
        if name.startswith("IND_") and self.size >= 2:
            return True
        return self.exact and self.size >= 2

    @property
    def per_position(self) -> bool:
        """True when the published domain applies to each character.

        A few ECF fields hold one code per period: 0010.FORMA_TRIB_PER is
        "no formato XXXX onde X é igual a" ``0``/``R``/``P``/``A``/``E``/``S``,
        one per quarter, and 0010.MES_BAL_RED is ``XXXXXXXXXXXX``, one per
        month (Manual de Orientação do Leiaute 12 da ECF, pp. 72-73). The
        value is then ``size`` characters, each taken from the domain.
        """
        return (
            self.size > 1
            and bool(self.valid_values)
            and all(len(value) == 1 for value in self.valid_values)
            and _PER_POSITION.search(self.description) is not None
        )

    @property
    def is_date(self) -> bool:
        """True for the N(008) date fields named ``DT_*`` in the official layout."""
        return (
            self.ftype == "N" and self.size == 8 and self.dec == 0 and self.name.startswith("DT_")
        )

    def coercer(self) -> Coercer:
        """Return the function that converts this field's raw text.

        The reader resolves it once per field definition, so the type tests
        of :meth:`coerce` do not run again for every line.
        """
        if self.ftype == "C" or self.is_code:
            return _text_value
        if self.is_date:
            return _date_value
        return _int_value if self.dec == 0 else _decimal_value

    def coerce(self, raw: str) -> Value:
        """Convert a raw field value to its Python type.

        Numeric fields with decimals are returned as :class:`~decimal.Decimal`
        (never ``float``), identifier/code numerics (:attr:`is_code`) as
        ``str`` with their leading zeros, other integer numerics as ``int``,
        dates as
        :class:`~datetime.date`, and alphanumeric fields as ``str``.  Empty
        optional values become ``None``.
        """
        return self.coercer()(raw)


#: A converted field value.
Value: TypeAlias = str | Decimal | int | date | None
Coercer: TypeAlias = Callable[[str], Value]


def is_ascii_digits(text: str) -> bool:
    """True for a non-empty run of ``0``-``9`` (``str.isdigit`` also accepts ``²``)."""
    return text.isdigit() and text.isascii()


def _text_value(raw: str) -> Value:
    return raw or None


def _date_value(raw: str) -> Value:
    if raw == "":
        return None
    if len(raw) != 8 or not is_ascii_digits(raw):
        return raw
    try:
        return date(int(raw[4:8]), int(raw[2:4]), int(raw[0:2]))
    except ValueError:
        return raw


def _number_value(raw: str, *, integer: bool) -> Value:
    if raw == "":
        return None
    negative = raw.startswith("-")
    body = raw[1:] if negative else raw
    # SPED has no implied decimals: the decimal separator is a comma and
    # ``10000`` means ten thousand, never ``100,00``. A dot is not a
    # separator in the official format and is left raw so the reader flags
    # it (Guia Prático EFD ICMS/IPI, campo 2.7.1).
    if "," in body:
        try:
            value = Decimal(body.replace(",", "."))
        except Exception:
            return raw
        return -value if negative else value
    if not is_ascii_digits(body):
        return raw
    if integer:
        return int(body) * (-1 if negative else 1)
    number = Decimal(int(body))
    return -number if negative else number


def _int_value(raw: str) -> Value:
    if raw.isdigit() and raw.isascii():  # the usual case, without the checks below
        return int(raw)
    return _number_value(raw, integer=True)


def _decimal_value(raw: str) -> Value:
    if raw.isdigit() and raw.isascii():
        return Decimal(raw)  # same value and exponent as Decimal(int(raw))
    return _number_value(raw, integer=False)


@dataclass(frozen=True, slots=True)
class RegisterDef:
    """Definition of one register (``REGISTRO ...``) of a layout."""

    code: str
    title: str
    level: int | None
    occurrence: str | None
    fields: tuple[FieldDef, ...]

    @property
    def field_names(self) -> tuple[str, ...]:
        return tuple(field.name for field in self.fields)

    def field(self, name_or_num: str | int) -> FieldDef:
        """Look up a field by mnemonic (printed or normalised) or 1-based number."""
        for field in self.fields:
            if name_or_num in (field.name, field.num):
                return field
        if isinstance(name_or_num, str):
            wanted = normalize_field_name(name_or_num)
            for field in self.fields:
                if field.name == wanted:
                    return field
        raise KeyError(f"campo {name_or_num!r} não existe no registro {self.code}")


@dataclass(frozen=True, slots=True)
class Layout:
    """A versioned SPED layout and its official provenance."""

    obrigacao: str
    cod_ver: str
    versao: str
    valid_from: str
    valid_to: str
    source_url: str
    source_date: str
    registers: Mapping[str, RegisterDef]
    gap_filled_fields: int = 0

    def register(self, code: str) -> RegisterDef:
        try:
            return self.registers[code]
        except KeyError:
            raise KeyError(f"registro {code!r} não existe no leiaute {self.cod_ver}") from None


#: Marks a :class:`Field` whose value has not been converted yet.
_UNSET: Final[Any] = object()
_set = object.__setattr__


def _frozen(self: object, name: str, *_args: object) -> None:
    raise FrozenInstanceError(f"cannot assign to field {name!r}")


class Field:
    """A field of a record: its definition, raw text, value and any error.

    ``value`` is converted from ``raw`` on first access unless it is given.
    Instances are immutable, compare by ``(definition, raw, value, error)``
    and are hashable, like the frozen dataclass they replace.
    """

    __slots__ = ("_value", "definition", "error", "raw")

    definition: FieldDef
    raw: str
    error: str | None
    _value: Value

    def __init__(
        self,
        definition: FieldDef,
        raw: str,
        value: Value = _UNSET,
        error: str | None = None,
    ) -> None:
        _set(self, "definition", definition)
        _set(self, "raw", raw)
        _set(self, "_value", value)
        _set(self, "error", error)

    __setattr__ = _frozen
    __delattr__ = _frozen

    @property
    def value(self) -> Value:
        value = self._value
        if value is _UNSET:
            value = self.definition.coerce(self.raw)
            _set(self, "_value", value)
        return value

    def _key(self) -> tuple[FieldDef, str, Value, str | None]:
        return (self.definition, self.raw, self.value, self.error)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Field) or other.__class__ is not Field:
            return NotImplemented
        return self._key() == other._key()

    def __hash__(self) -> int:
        return hash(self._key())

    def __repr__(self) -> str:
        return (
            f"Field(definition={self.definition!r}, raw={self.raw!r}, "
            f"value={self.value!r}, error={self.error!r})"
        )

    def __reduce__(self) -> tuple[type[Field], tuple[FieldDef, str, Value, str | None]]:
        return (Field, self._key())


class Record:
    """One ``|REG|...|`` line, parsed and validated against a layout.

    Records built by the reader are lazy: they keep the raw values of the
    line and convert a field only when it is read (:meth:`get`,
    :attr:`values`, :attr:`fields`). ``Record(line_no, code, fields, raw)``
    still builds a record from ready :class:`Field` objects. Instances are
    immutable, compare by ``(line_no, code, fields, raw)`` and are hashable.
    """

    __slots__ = ("_errors", "_fields", "_plan", "_raws", "code", "line_no", "raw")

    line_no: int
    code: str
    raw: str
    #: Lazy records (built by the reader) have a plan; the others have fields.
    _plan: RegisterPlan | None
    _raws: tuple[str, ...]
    _errors: dict[int, str] | None
    _fields: tuple[Field, ...] | None

    def __init__(
        self,
        line_no: int,
        code: str,
        fields: tuple[Field, ...] = (),
        raw: str = "",
    ) -> None:
        _set(self, "line_no", line_no)
        _set(self, "code", code)
        _set(self, "raw", raw)
        _set(self, "_fields", tuple(fields))
        _set(self, "_plan", None)
        _set(self, "_raws", ())
        _set(self, "_errors", None)

    @classmethod
    def _parsed(  # noqa: PLR0917 - positional on purpose: called once per line
        cls,
        line_no: int,
        code: str,
        raw: str,
        plan: RegisterPlan,
        raws: tuple[str, ...],
        errors: dict[int, str] | None,
    ) -> Record:
        """Build a lazy record; ``raws[i]`` is the text of ``plan.defs[i]``."""
        record = object.__new__(cls)
        _set(record, "line_no", line_no)
        _set(record, "code", code)
        _set(record, "raw", raw)
        _set(record, "_fields", None)
        _set(record, "_plan", plan)
        _set(record, "_raws", raws)
        _set(record, "_errors", errors)
        return record

    __setattr__ = _frozen
    __delattr__ = _frozen

    @property
    def fields(self) -> tuple[Field, ...]:
        fields = self._fields
        if fields is None:
            plan = self._plan
            assert plan is not None  # only lazy records have no fields yet
            errors = self._errors or {}
            fields = tuple(
                Field(definition, raw, _UNSET, errors.get(position))
                for position, (definition, raw) in enumerate(
                    zip(plan.defs, self._raws, strict=False)
                )
            )
            _set(self, "_fields", fields)
        return fields

    @property
    def errors(self) -> tuple[str, ...]:
        if self._plan is not None:
            return tuple(self._errors.values()) if self._errors else ()
        return tuple(field.error for field in self.fields if field.error is not None)

    @property
    def values(self) -> tuple[Value, ...]:
        plan = self._plan
        if plan is not None:
            return tuple(
                convert(raw) for convert, raw in zip(plan.coercers, self._raws, strict=False)
            )
        return tuple(field.value for field in self.fields)

    @property
    def raw_values(self) -> tuple[str, ...]:
        if self._plan is not None:
            return self._raws
        return tuple(field.raw for field in self.fields)

    def _find(self, name: str) -> Field | None:
        for field in self.fields:
            if field.definition.name == name:
                return field
        wanted = normalize_field_name(name)
        if wanted != name:
            for field in self.fields:
                if field.definition.name == wanted:
                    return field
        return None

    def get(self, name: str, default: object = None) -> object:
        """Return the converted value of a field by mnemonic."""
        plan = self._plan
        if plan is not None:
            position = plan.index.get(name)
            if position is None:
                position = plan.position(name)
            raws = self._raws
            if position is None or position >= len(raws):
                return default
            return plan.coercers[position](raws[position])
        field = self._find(name)
        return default if field is None else field.value

    def raw_get(self, name: str, default: str = "") -> str:
        """Return the raw value of a field by mnemonic."""
        plan = self._plan
        if plan is not None:
            position = plan.index.get(name)
            if position is None:
                position = plan.position(name)
            raws = self._raws
            if position is None or position >= len(raws):
                return default
            return raws[position]
        field = self._find(name)
        return default if field is None else field.raw

    def _key(self) -> tuple[int, str, tuple[Field, ...], str]:
        return (self.line_no, self.code, self.fields, self.raw)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Record) or other.__class__ is not Record:
            return NotImplemented
        return self._key() == other._key()

    def __hash__(self) -> int:
        return hash(self._key())

    def __repr__(self) -> str:
        return (
            f"Record(line_no={self.line_no!r}, code={self.code!r}, "
            f"fields={self.fields!r}, raw={self.raw!r})"
        )

    def __reduce__(self) -> tuple[type[Record], tuple[int, str, tuple[Field, ...], str]]:
        return (Record, self._key())
