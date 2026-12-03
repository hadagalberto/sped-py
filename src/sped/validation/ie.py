"""Check digits of the Inscrição Estadual (IE) for the largest UFs.

Each UF publishes its own algorithm; the rules below follow the SINTEGRA
"Conferência de Inscrições Estaduais" pages (http://www.sintegra.gov.br/insc_est.html),
and the examples in ``tests/test_rules_pva.py`` are the ones published there.
Only SP, MG, RJ, RS, PR, SC and BA are implemented: :func:`valid_ie` returns
``None`` for any other UF, meaning "not checked", never "valid".
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Final


def _weighted(digits: str, weights: Sequence[int]) -> int:
    return sum(int(d) * w for d, w in zip(digits, weights, strict=True))


def _mod11(digits: str, weights: Sequence[int]) -> int:
    """``0`` when the remainder is 0 or 1, otherwise ``11 - remainder``."""
    remainder = _weighted(digits, weights) % 11
    return 0 if remainder < 2 else 11 - remainder


def _sp(ie: str) -> bool:
    if ie.startswith("P"):  # produtor rural: P + 8 dígitos + DV + 3 dígitos
        body = ie[1:]
        if len(body) != 12 or not body.isdigit():
            return False
        return _weighted(body[:8], (1, 3, 4, 5, 6, 7, 8, 10)) % 11 % 10 == int(body[8])
    if len(ie) != 12 or not ie.isdigit():
        return False
    first = _weighted(ie[:8], (1, 3, 4, 5, 6, 7, 8, 10)) % 11 % 10
    second = _weighted(ie[:11], (3, 2, 10, 9, 8, 7, 6, 5, 4, 3, 2)) % 11 % 10
    return first == int(ie[8]) and second == int(ie[11])


def _mg(ie: str) -> bool:
    if len(ie) != 13 or not ie.isdigit():
        return False
    # Primeiro DV: insere "0" após o código do município (3 dígitos), pesos
    # 1,2,1,2... e soma dos algarismos dos produtos; DV = dezena seguinte - soma.
    padded = ie[:3] + "0" + ie[3:11]
    total = sum(sum(divmod(int(d) * (1 if i % 2 == 0 else 2), 10)) for i, d in enumerate(padded))
    first = (10 - total % 10) % 10
    second = _mod11(ie[:11] + str(first), (3, 2, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2))
    return first == int(ie[11]) and second == int(ie[12])


def _rj(ie: str) -> bool:
    if len(ie) != 8 or not ie.isdigit():
        return False
    return _mod11(ie[:7], (2, 7, 6, 5, 4, 3, 2)) == int(ie[7])


def _rs(ie: str) -> bool:
    if len(ie) != 10 or not ie.isdigit():
        return False
    digit = 11 - _weighted(ie[:9], (2, 9, 8, 7, 6, 5, 4, 3, 2)) % 11
    return (0 if digit >= 10 else digit) == int(ie[9])


def _pr(ie: str) -> bool:
    if len(ie) != 10 or not ie.isdigit():
        return False
    first = _mod11(ie[:8], (3, 2, 7, 6, 5, 4, 3, 2))
    second = _mod11(ie[:8] + str(first), (4, 3, 2, 7, 6, 5, 4, 3, 2))
    return first == int(ie[8]) and second == int(ie[9])


def _sc(ie: str) -> bool:
    if len(ie) != 9 or not ie.isdigit():
        return False
    return _mod11(ie[:8], (9, 8, 7, 6, 5, 4, 3, 2)) == int(ie[8])


def _ba(ie: str) -> bool:
    if len(ie) not in (8, 9) or not ie.isdigit():
        return False
    # The module depends on the first digit (8-digit IE) or the second digit
    # (9-digit IE): 6, 7 or 9 -> módulo 11, otherwise módulo 10.
    selector = ie[0] if len(ie) == 8 else ie[1]
    modulus = 11 if selector in "679" else 10
    base = ie[:-2]
    size = len(base)

    def digit(value: str, weights: Sequence[int]) -> int:
        remainder = _weighted(value, weights) % modulus
        if modulus == 10:
            return 0 if remainder == 0 else 10 - remainder
        return 0 if remainder < 2 else 11 - remainder

    # The second DV (last position) is computed first, then the first DV uses it.
    second = digit(base, range(size + 1, 1, -1))
    first = digit(base + str(second), range(size + 2, 1, -1))
    return first == int(ie[-2]) and second == int(ie[-1])


_ALGORITHMS: Final[dict[str, Callable[[str], bool]]] = {
    "SP": _sp,
    "MG": _mg,
    "RJ": _rj,
    "RS": _rs,
    "PR": _pr,
    "SC": _sc,
    "BA": _ba,
}

#: UFs whose IE check digit is verified.
SUPPORTED_UFS: Final[frozenset[str]] = frozenset(_ALGORITHMS)


def valid_ie(uf: str, ie: str) -> bool | None:
    """Return whether ``ie`` has valid check digits for ``uf``.

    ``None`` means the UF's algorithm is not implemented (the IE is not
    checked). Separators are not accepted: SPED fields carry digits only.
    """
    algorithm = _ALGORITHMS.get(uf.upper())
    if algorithm is None:
        return None
    return algorithm(ie.strip().upper())
