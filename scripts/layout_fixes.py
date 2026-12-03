#!/usr/bin/env python3
"""Correções verificadas aplicadas aos leiautes extraídos dos documentos oficiais.

A extração automática dos PDFs (``generate_layouts.py``) perde linhas de
tabela e, quando um registro sai vazio, completa-o com a tabela do Guia
3.2.4, que já traz campos de 2027 (por exemplo ``IND_BENEFICIO``). Este
módulo corrige isso de forma explícita e auditável:

1. ``layout_overrides/efd_icmsipi.json`` — lista de campos de cada registro
   divergente, por versão, conferida na tabela do Guia Prático ou da Nota
   Técnica daquela versão (fonte e página em cada entrada);
2. ``layout_overrides/efd_icmsipi_levels.json`` — nível hierárquico de cada
   registro, que é o mesmo em todos os Guias e NTs conferidos;
3. mnemônicos normalizados para ``[A-Z0-9_]`` em todas as obrigações
   (``MES_REF*`` -> ``MES_REF``, ``CHV_DOCe`` -> ``CHV_DOCE``).

``generate_layouts.py`` e ``generate_layouts_accounting.py`` chamam
:func:`apply_fixes` antes de gravar. Para corrigir os JSON já gerados sem
reprocessar os PDFs (a saída do gerador é determinística)::

    python scripts/layout_fixes.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Final

from sped.core.types import normalize_field_name

ROOT: Final = Path(__file__).resolve().parent.parent
OVERRIDES: Final = Path(__file__).resolve().parent / "layout_overrides"
LAYOUTS: Final = ROOT / "src" / "sped" / "layouts"


def _load(name: str) -> dict[str, Any]:
    path = OVERRIDES / name
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def apply_fixes(document: dict[str, Any]) -> dict[str, Any]:
    """Apply the verified corrections to one layout document in place."""
    meta = document["metadata"]
    obrigacao = str(meta["obrigacao"])
    cod_ver = str(meta["cod_ver"])
    registers: dict[str, Any] = document["registers"]
    overrides = _load(f"{obrigacao}.json").get("versions", {}).get(cod_ver, {})
    for code, entry in overrides.items():
        current = registers.get(code, {})
        registers[code] = {
            "title": current.get("title") or entry.get("title", ""),
            "level": current.get("level"),
            "occurrence": current.get("occurrence"),
            "fields": [dict(field) for field in entry["fields"]],
            "source": entry["source"],
        }
    levels = _load(f"{obrigacao}_levels.json").get("levels", {})
    for code, register in registers.items():
        if code in levels:
            register["level"] = int(levels[code])
        for field in register["fields"]:
            field["name"] = normalize_field_name(str(field["name"]))
    # Mnemonics the official table prints truncated or misspelled in one
    # version; each entry names the field position and why it is renamed.
    for rename in _load(f"{obrigacao}.json").get("renames", []):
        if cod_ver in rename["versions"] and rename["register"] in registers:
            for field in registers[rename["register"]]["fields"]:
                if int(field["num"]) == int(rename["num"]):
                    field["name"] = rename["name"]
    meta["corrected_registers"] = len(overrides)
    document["registers"] = dict(sorted(registers.items()))
    return document


def main() -> int:
    for obrigacao_dir in sorted(path for path in LAYOUTS.iterdir() if path.is_dir()):
        for path in sorted(obrigacao_dir.glob("[0-9][0-9][0-9].json")):
            document = json.loads(path.read_text(encoding="utf-8"))
            apply_fixes(document)
            path.write_text(
                json.dumps(document, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            corrected = document["metadata"]["corrected_registers"]
            print(f"{obrigacao_dir.name}/{path.name}: {corrected}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
