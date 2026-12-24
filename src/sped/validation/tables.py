"""Leitura das tabelas oficiais agrupadas em :mod:`sped.tables`.

O módulo expõe conjuntos imutáveis (cacheados) e predicates usados pelas
regras de validação. A proveniência de cada tabela está no metadata do JSON,
gerado por ``scripts/update_tables.py`` a partir de fontes oficiais.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from functools import lru_cache
from importlib import resources
from types import MappingProxyType
from typing import Any, Final

_TABLES_PACKAGE: Final = "sped.tables"


def _load(name: str) -> dict[str, Any]:
    path = resources.files(_TABLES_PACKAGE).joinpath(f"{name}.json")
    with path.open(encoding="utf-8") as handle:
        document = json.load(handle)
    if not isinstance(document, dict):
        raise ValueError(f"tabela {name!r} inválida")
    return document


@lru_cache(maxsize=8)
def metadata(name: str) -> dict[str, str]:
    """Return the provenance metadata bundled with table ``name``."""
    raw = _load(name)["metadata"]
    return {str(key): str(value) for key, value in raw.items()}


@lru_cache(maxsize=8)
def cfop_codes() -> frozenset[str]:
    """Every CFOP code of Ajuste SINIEF 07/01 and its later amendments."""
    return frozenset(str(code) for code in _load("cfop")["codes"])


@lru_cache(maxsize=8)
def cfop_title_codes() -> frozenset[str]:
    """Group/heading CFOP codes that must not be used in operations."""
    return frozenset(str(code) for code in _load("cfop")["title_codes"])


@lru_cache(maxsize=8)
def ncm_codes() -> frozenset[str]:
    """Every 8-digit NCM code of the current official table."""
    return frozenset(str(code) for code in _load("ncm")["codes"])


@lru_cache(maxsize=8)
def _cst_table(name: str) -> frozenset[str]:
    return frozenset(str(code) for code in _load("cst")["tables"][name])


def cst_origem() -> frozenset[str]:
    """Official first digit of CST-ICMS (origem da mercadoria)."""
    return _cst_table("origem")


def cst_tributacao() -> frozenset[str]:
    """Official last two digits of CST-ICMS (Tabela B do Guia Prático)."""
    return _cst_table("tributacao")


@lru_cache(maxsize=1)
def municipios() -> Mapping[str, str]:
    """IBGE municipality code (7 digits, the ``COD_MUN`` of the layouts) -> UF."""
    codes = _load("municipios")["codes"]
    return MappingProxyType({str(code): str(uf) for code, uf in codes.items()})


@lru_cache(maxsize=1)
def uf_by_ibge_prefix() -> Mapping[str, str]:
    """IBGE state code (first two digits of a municipality code) -> UF."""
    return MappingProxyType({code[:2]: uf for code, uf in municipios().items()})


@lru_cache(maxsize=1)
def ibge_code_of_uf() -> Mapping[str, str]:
    """UF -> IBGE state code (``cUF`` of the NF-e access key)."""
    return MappingProxyType({uf: prefix for prefix, uf in uf_by_ibge_prefix().items()})


def csosn_codes() -> frozenset[str]:
    """Official CSOSN codes (Ajuste SINIEF 03/10, Tabela B)."""
    return _cst_table("csosn")


def valid_cst_icms(value: str) -> bool:
    """Return True for an official CST-ICMS or CSOSN code."""
    if value in csosn_codes():
        return True
    return len(value) == 3 and value[0] in cst_origem() and value[1:] in cst_tributacao()


def valid_cfop(value: str) -> bool:
    """Return True for an operational (non-heading) official CFOP code."""
    return value in cfop_codes() and value not in cfop_title_codes()


#: Pesos oficiais do dígito verificador (Receita Federal, CNPJ/CPF).
_CNPJ_WEIGHTS: Final[tuple[tuple[int, ...], tuple[int, ...]]] = (
    (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2),
    (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2),
)
_CPF_WEIGHTS: Final[tuple[tuple[int, ...], tuple[int, ...]]] = (
    tuple(range(10, 1, -1)),
    tuple(range(11, 1, -1)),
)


def _check_digits(
    value: str,
    weights: tuple[tuple[int, ...], tuple[int, ...]],
    positions: tuple[int, int],
    *,
    cnpj: bool,
) -> bool:
    """Validate two módulo-11 check digits (Receita Federal, CNPJ/CPF)."""
    for factors, position in zip(weights, positions, strict=True):
        total = sum(
            (ord(digit) - 48) * weight
            for digit, weight in zip(value[: len(factors)], factors, strict=True)
        )
        if cnpj:
            remainder = total % 11
            expected = 0 if remainder < 2 else 11 - remainder
        else:
            remainder = total * 10 % 11
            expected = 0 if remainder == 10 else remainder
        if int(value[position]) != expected:
            return False
    return True


_CNPJ_RE: Final = re.compile(r"[0-9A-Z]{12}[0-9]{2}")


def valid_cnpj(value: str) -> bool:
    """True for a CNPJ whose two check digits are correct.

    Accepts the numeric CNPJ and the alphanumeric CNPJ (Receita Federal, IN
    RFB 2.229/2024, in force for new registrations from July 2026): the
    first 12 positions are ``[0-9A-Z]``, the two check digits stay numeric,
    and each character counts as ``ord(c) - 48`` with the usual weights, so
    a digit keeps its value and ``A`` = 17 ... ``Z`` = 42.
    """
    if not _CNPJ_RE.fullmatch(value) or len(set(value)) == 1:
        return False
    return _check_digits(value, _CNPJ_WEIGHTS, (12, 13), cnpj=True)


def valid_cpf(value: str) -> bool:
    """True for an 11-digit CPF whose two check digits are correct."""
    if len(value) != 11 or not value.isdigit() or len(set(value)) == 1:
        return False
    return _check_digits(value, _CPF_WEIGHTS, (9, 10), cnpj=False)


def table_sources() -> dict[str, str]:
    """Return the official source URL of each bundled table."""
    return {name: metadata(name)["source_url"] for name in ("cfop", "ncm", "cst", "municipios")}
