"""Field validation and the per-register plans used by the reader.

:func:`validate_field` is the reference implementation of the official size
and type rules: it returns the pt-BR message for an invalid field. Running it
on every field of every line made reading slow, so each register is compiled
once into a :class:`RegisterPlan`:

- one regular expression for the whole line, built from each field's rule.
  Every field pattern only accepts values that :func:`validate_field` also
  accepts, so a line that matches is valid without further checks;
- a line that does not match goes through :func:`validate_field` field by
  field, so the messages and their order are exactly the reference ones;
- the conversion function of each field (:meth:`FieldDef.coercer`), applied
  only when a value is read.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from functools import lru_cache
from typing import Final

from sped.core.types import (
    Coercer,
    FieldDef,
    Layout,
    Record,
    RegisterDef,
    is_ascii_digits,
    normalize_field_name,
)

IssueHandler = Callable[[int, str, str], None]


_ISSUED: Final = ("IND_OPER", "IND_EMIT", "COD_MOD", "COD_SIT", "NUM_DOC")
_DOCUMENT: Final = frozenset({"REG", *_ISSUED, "COD_PART", "DT_DOC"})
_CANCELLED: Final = frozenset({"REG", *_ISSUED})
_CANCELLED_DATED: Final = frozenset({"REG", *_ISSUED, "DT_DOC"})
_RMD: Final = frozenset({"REG", "COD_PART", "COD_MOD", "COD_SIT", "NUM_DOC", "DT_DOC"})
_RMD_CANCELLED: Final = frozenset({"REG", "COD_MOD", "COD_SIT", "NUM_DOC"})
_CFE_CANCELLED: Final = frozenset({"REG", "COD_MOD", "COD_SIT", "NUM_CFE", "NR_SAT", "CHV_CFE"})

#: EFD ICMS/IPI: the only fields still mandatory for each COD_SIT. The "O" of
#: the field tables is for regular documents; the exceptions of each register
#: reduce it for cancelled (02, 03), denied (04), unused numbers (05),
#: complementary (06, 07), special-regime (08) and value-reduction (09, 10)
#: documents. Source: Guia Prático EFD ICMS/IPI v3.2.4, C100 exceptions 1, 3,
#: 4 and 12 (pp. 63-64), C500 exceptions 1, 3 and 4, C800, D100 exceptions 1
#: to 3, D400 exceptions 1 to 3, D500 exceptions 1 to 3 and D700 exception 1.
_REQUIRED_BY_COD_SIT: Final[dict[str, dict[str, frozenset[str]]]] = {
    "C100": {
        **dict.fromkeys(("02", "03", "04", "05"), _CANCELLED),
        **dict.fromkeys(("06", "07", "08", "09", "10"), _DOCUMENT),
    },
    "C500": {
        **dict.fromkeys(("02", "03"), _CANCELLED_DATED),
        **dict.fromkeys(("06", "07", "08"), _DOCUMENT),
    },
    "C800": dict.fromkeys(("02", "03"), _CFE_CANCELLED),
    "D100": {
        **dict.fromkeys(("02", "03", "04", "05"), _CANCELLED),
        **dict.fromkeys(("06", "07", "08"), _DOCUMENT),
    },
    "D400": {
        **dict.fromkeys(("02", "03"), _RMD_CANCELLED),
        **dict.fromkeys(("06", "07", "08"), _RMD),
    },
    "D500": {
        **dict.fromkeys(("02", "03"), _CANCELLED_DATED),
        **dict.fromkeys(("06", "07", "08"), _DOCUMENT),
    },
    "D700": {"08": _DOCUMENT | {"SER"}},
}

#: EFD ICMS/IPI: fields that are "O" for entries and "OC" for exits in the
#: field tables of C100 (p. 65) and D100 of the same guide.
_OPTIONAL_ON_EXIT: Final[dict[str, frozenset[str]]] = {
    "C100": frozenset({"DT_E_S", "VL_MERC"}),
    "D100": frozenset({"DT_A_P", "IND_FRT"}),
}


def validate_field(  # noqa: PLR0911
    definition: FieldDef,
    raw: str,
    *,
    line_no: int = 0,
    code: str = "",
) -> str | None:
    """Return a pt-BR error message for an invalid field, or ``None``.

    Checks the official size/type rules: required, exact/max length, numeric
    grammar, date grammar and published value domains. Digits are ``0``-``9``
    only: ``str.isdigit`` also accepts characters such as ``²``, which no
    SPED numeric field may hold.
    """
    label = f"{code}.{definition.num:02d} ({definition.name})"
    if raw == "":
        return f"{label}: campo obrigatório vazio" if definition.required else None
    if definition.exact and len(raw) != definition.size:
        return f"{label}: tamanho {len(raw)} diferente de {definition.size}"
    if not definition.exact and definition.size and len(raw) > definition.size:
        return f"{label}: tamanho {len(raw)} excede {definition.size}"
    if definition.ftype == "N":
        body = raw[1:] if raw.startswith("-") else raw
        # The official separator is the comma. A dot is never valid in a
        # SPED numeric field, and an integer field cannot carry a comma.
        if "." in body or body.count(",") > 1 or (definition.dec == 0 and "," in body):
            return f"{label}: número inválido {raw!r}"
        if definition.dec > 0 and "," in body:
            integral, _, fractional = body.partition(",")
            valid = (
                is_ascii_digits(integral)
                and is_ascii_digits(fractional)
                and len(fractional) <= definition.dec
            )
        else:
            valid = is_ascii_digits(body)
        if not valid:
            return f"{label}: valor numérico inválido {raw!r}"
    if definition.is_date:
        if len(raw) != 8 or not is_ascii_digits(raw):
            return f"{label}: data deve estar no formato DDMMAAAA"
        if not valid_date(raw):
            return f"{label}: data inválida {raw!r}"
    if definition.valid_values and not _in_domain(definition, raw):
        return f"{label}: valor {raw!r} fora do domínio publicado"
    return None


def _in_domain(definition: FieldDef, raw: str) -> bool:
    """True when ``raw`` is in the published domain (per character, if so)."""
    if definition.per_position:
        return len(raw) == definition.size and all(char in definition.valid_values for char in raw)
    return raw in definition.valid_values


@lru_cache(maxsize=4096)
def valid_date(raw: str) -> bool:
    """True when the eight digits ``DDMMAAAA`` name a calendar day."""
    try:
        date(int(raw[4:8]), int(raw[2:4]), int(raw[0:2]))
    except ValueError:
        return False
    return True


def _field_pattern(definition: FieldDef) -> str:
    """A regular expression that accepts only values valid for ``definition``.

    It may reject valid values (they then go through :func:`validate_field`),
    but it must never accept an invalid one. Calendar dates are the only rule
    left out: the plan checks them with :func:`valid_date`.
    """
    if definition.per_position:
        chars = "".join(sorted(definition.valid_values))
        body = f"[{re.escape(chars)}]{{{definition.size}}}"
    elif definition.valid_values:
        accepted = sorted(
            (
                value
                for value in definition.valid_values
                if value and validate_field(definition, value) is None
            ),
            key=len,
            reverse=True,
        )
        body = "(?:" + "|".join(map(re.escape, accepted)) + ")" if accepted else "(?!)"
    elif definition.is_date:
        body = "[0-9]{8}"
    elif definition.ftype == "N" and definition.dec == 0:
        body = "[0-9]+"
    elif definition.ftype == "N":
        body = f"[0-9]+(?:,[0-9]{{1,{definition.dec}}})?"
    else:
        body = "[^|]+"
    if definition.exact:
        body = f"(?=[^|]{{{definition.size}}}(?:\\||\\Z)){body}"
    elif definition.size:
        body = f"(?=[^|]{{1,{definition.size}}}(?:\\||\\Z)){body}"
    return body if definition.required else f"(?:{body})?"


class RegisterPlan:
    """Everything the reader needs to parse the lines of one register.

    ``defs`` and ``coercers`` are aligned with :attr:`Record.raw_values`:
    position 0 is ``REG`` when the official table lists it as field 01.
    """

    __slots__ = (
        "_by_situation",
        "_dates",
        "_line",
        "_value_defs",
        "coercers",
        "defs",
        "has_reg",
        "index",
        "register",
    )

    def __init__(self, register: RegisterDef, obrigacao: str = "") -> None:
        self.register = register
        self.defs: tuple[FieldDef, ...] = register.fields
        self.has_reg = bool(self.defs) and self.defs[0].name == "REG"
        self._value_defs = self.defs[1:] if self.has_reg else self.defs
        self.coercers: tuple[Coercer, ...] = tuple(field.coercer() for field in self.defs)
        index: dict[str, int] = {}
        for position, field in enumerate(self.defs):
            index.setdefault(field.name, position)
        #: First position of each field name (``Record.get`` looks it up).
        self.index = index
        self._line: Callable[[str], re.Match[str] | None] = re.compile(
            r"\|".join(_field_pattern(field) for field in self._value_defs)
        ).fullmatch
        self._dates: tuple[int, ...] = tuple(
            position
            for position, field in enumerate(self._value_defs)
            if field.is_date and not field.valid_values
        )

        #: True when the mandatory fields depend on COD_SIT/IND_OPER/COD_MOD.
        self._by_situation = obrigacao == "efd_icmsipi" and register.code in _REQUIRED_BY_COD_SIT

    def _may_be_empty(self, values: tuple[str, ...], name: str) -> bool:
        """True when this document does not have to fill in the field ``name``."""

        def value(field: str) -> str:
            position = self.index.get(field)
            position = None if position is None else position - self.has_reg
            return values[position] if position is not None and position < len(values) else ""

        code = self.register.code
        required = _REQUIRED_BY_COD_SIT[code].get(value("COD_SIT"))
        if required is not None and name not in required:
            return True
        if value("IND_OPER") == "1" and name in _OPTIONAL_ON_EXIT.get(code, ()):
            return True
        # C100 exception 9 (p. 64): COD_PART must not be informed for NFC-e.
        return code == "C100" and name == "COD_PART" and value("COD_MOD") == "65"

    def position(self, name: str) -> int | None:
        """Position of a field by mnemonic (printed or normalised)."""
        position = self.index.get(name)
        if position is None:
            wanted = normalize_field_name(name)
            if wanted != name:
                position = self.index.get(wanted)
        return position

    def parse(
        self,
        line_no: int,
        code: str,
        values: tuple[str, ...],
        raw: str,
        report: IssueHandler,
        *,
        validate: bool = True,
    ) -> Record:
        """Build the record of one split line, reporting each problem found."""
        value_defs = self._value_defs
        expected = len(value_defs)
        complete = len(values) == expected
        if not complete:
            report(line_no, code, f"{code}: esperados {expected} campos, encontrados {len(values)}")
            values = values[:expected]
        errors: dict[int, str] | None = None
        if validate and not (complete and self._valid_line(values)):
            offset = 1 if self.has_reg else 0
            for position, (definition, value) in enumerate(zip(value_defs, values, strict=False)):
                if not value and self._by_situation and self._may_be_empty(values, definition.name):
                    continue
                message = validate_field(definition, value, line_no=line_no, code=code)
                if message is not None:
                    report(line_no, code, message)
                    if errors is None:
                        errors = {}
                    errors[position + offset] = message
        raws = (code, *values) if self.has_reg else values
        return Record._parsed(line_no, code, raw, self, raws, errors)

    def _valid_line(self, values: tuple[str, ...]) -> bool:
        if self._line("|".join(values)) is None:
            return False
        for position in self._dates:
            value = values[position]
            if value and not valid_date(value):
                return False
        return True


#: Plans by layout (``id`` with a strong reference, so ids are never reused).
_PLANS: dict[int, tuple[Layout, dict[str, RegisterPlan]]] = {}
_MAX_LAYOUTS: Final = 64


def plans_for(layout: Layout) -> dict[str, RegisterPlan]:
    """Return the (lazily filled) register plans of ``layout``."""
    entry = _PLANS.get(id(layout))
    if entry is None or entry[0] is not layout:
        if len(_PLANS) >= _MAX_LAYOUTS:
            _PLANS.clear()
        entry = (layout, {})
        _PLANS[id(layout)] = entry
    return entry[1]


def plan_of(layout: Layout, code: str) -> RegisterPlan | None:
    """The plan for ``code`` in ``layout``, or ``None`` if it is not in the layout."""
    plans = plans_for(layout)
    plan = plans.get(code)
    if plan is None:
        register = layout.registers.get(code)
        if register is None:
            return None
        plan = plans[code] = RegisterPlan(register, layout.obrigacao)
    return plan
