"""Build register lines by field name, checked against the official layout.

>>> from decimal import Decimal
>>> from sped.build import Register
>>> Register("C190", layout="019", CST_ICMS="000", CFOP="5102", ALIQ_ICMS=Decimal(18),
...          VL_OPR=Decimal("1000"), VL_BC_ICMS=Decimal("1000"), VL_ICMS=Decimal("180"),
...          VL_BC_ICMS_ST=0, VL_ICMS_ST=0, VL_RED_BC=0, VL_IPI=0).line()
'|C190|000|5102|18,00|1000,00|1000,00|180,00|0,00|0,00|0,00|0,00||'

A :class:`Register` is a ``(code, values)`` pair, so :func:`sped.write`
accepts it directly.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TypeAlias

from sped.core.types import FieldDef, Layout, normalize_field_name
from sped.core.validators import validate_field
from sped.core.writer import format_line
from sped.layouts import load_layout

#: Python values accepted for a field.
FieldValue: TypeAlias = "str | int | Decimal | date | None"


def _text(definition: FieldDef, value: FieldValue) -> str:
    """Write ``value`` the way the SPED layouts print it."""
    if value is None:
        return ""
    if isinstance(value, (bool, float)):
        # bool is an int and float is binary: both would print the wrong text.
        raise TypeError(
            f"{definition.name}: use str, int, Decimal ou date, não {type(value).__name__}"
        )
    if isinstance(value, str):
        return value
    if isinstance(value, date):
        return value.strftime("%d%m%Y")
    if definition.dec:
        quantized = Decimal(value).quantize(Decimal(1).scaleb(-definition.dec))
        return f"{quantized:f}".replace(".", ",")
    number = Decimal(value)
    if number != number.to_integral_value():
        raise ValueError(f"{definition.name}: campo sem casas decimais recebeu {value}")
    return str(int(number))


class Register(tuple[str, tuple[str, ...]]):
    """One register line, filled by field name.

    ``layout`` is a :class:`~sped.core.types.Layout` or the ``COD_VER`` of an
    EFD ICMS/IPI layout. Fields that are not given are left empty. Decimal
    fields get the published number of decimals and a comma (``Decimal("16.5")``
    in a field with two decimals is ``16,50``), dates are ``DDMMAAAA``.

    Every value is checked with the official size, type and domain rules;
    a :class:`ValueError` lists all problems. ``check=False`` skips the
    checks (names are still checked).
    """

    __slots__ = ()

    def __new__(
        cls,
        code: str,
        /,
        *,
        layout: Layout | str,
        check: bool = True,
        **values: FieldValue,
    ) -> Register:
        chosen = load_layout(layout) if isinstance(layout, str) else layout
        definitions = chosen.register(code).fields
        if definitions and definitions[0].name == "REG":
            definitions = definitions[1:]
        by_name: dict[str, FieldDef] = {}
        repeated: set[str] = set()
        for definition in definitions:
            name = normalize_field_name(definition.name)
            if name in by_name:
                repeated.add(name)
            by_name[name] = definition
        given: dict[str, FieldValue] = {}
        for name, value in values.items():
            key = normalize_field_name(name)
            if key not in by_name:
                raise KeyError(f"{code} não tem o campo {name!r} no leiaute {chosen.cod_ver}")
            if key in repeated:
                raise KeyError(f"{code}.{key} aparece mais de uma vez no leiaute; use sped.write")
            given[key] = value
        raw = tuple(
            _text(definition, given.get(normalize_field_name(definition.name)))
            for definition in definitions
        )
        if check:
            problems = [
                message
                for definition, value in zip(definitions, raw, strict=True)
                if (message := validate_field(definition, value, code=code)) is not None
            ]
            if problems:
                raise ValueError("; ".join(problems))
        format_line(code, raw)  # rejects "|" inside a value
        return super().__new__(cls, (code, raw))

    @property
    def code(self) -> str:
        """The register code (``C100``)."""
        return self[0]

    @property
    def values(self) -> tuple[str, ...]:
        """The field values after ``REG``, as written to the file."""
        return self[1]

    def line(self) -> str:
        """The register as a SPED line, ``|C100|...|``."""
        return format_line(self[0], self[1])

    def __str__(self) -> str:
        return self.line()

    def __repr__(self) -> str:
        return f"Register({self.line()!r})"


__all__ = ["FieldValue", "Register"]
