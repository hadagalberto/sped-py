"""What `merge_files` must keep: every record, once, under its own parent.

Expected results were written by hand from the rules of the official guides:
each block is opened and closed once, a registration (cadastro) appears once
and a child follows its parent.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from sped import load_layout, validate, write
from sped.analysis import merge_files, recompute_apuracao
from sped.core.reader import SpedParseError
from sped.factories import SyntheticOptions, write_synthetic

BASE = Path(__file__).parent / "fixtures" / "real" / "efd_icmsipi_019_perfil_a.txt"


def _lines(path: Path) -> list[str]:
    return [line for line in path.read_bytes().decode("latin-1").split("\r\n") if line]


def _codes(path: Path) -> list[str]:
    return [line.split("|")[1] for line in _lines(path)]


def _insert_after(path: Path, prefix: str, new: list[str], cod_ver: str, obrigacao: str) -> Path:
    lines = _lines(path)
    index = max(i for i, line in enumerate(lines) if line.startswith(prefix))
    lines[index + 1 : index + 1] = new
    write(lines, path, layout=load_layout(cod_ver, obrigacao))
    return path


def test_every_block_is_opened_and_closed_once(tmp_path: Path) -> None:
    first = write_synthetic(tmp_path / "1.txt", SyntheticOptions())
    second = write_synthetic(tmp_path / "2.txt", SyntheticOptions(participant="CLIENTE002"))
    merged = merge_files([first, second], tmp_path / "merged.txt")
    codes = _codes(merged)
    counts = Counter(codes)
    assert {code: counts[code] for code in counts if code.endswith(("001", "990"))} == {
        code: 1 for code in counts if code.endswith(("001", "990"))
    }
    blocks = [code[0] for code in codes[:-1]]
    changes = [block for i, block in enumerate(blocks) if i == 0 or block != blocks[i - 1]]
    assert len(changes) == len(set(changes))
    assert codes.index("1990") < codes.index("9001")


def test_children_stay_under_their_own_parent(tmp_path: Path) -> None:
    """0205 of an item that both files have, and E111 of the second file."""
    layout = load_layout("019")
    first, second = tmp_path / "1.txt", tmp_path / "2.txt"
    first.write_bytes(BASE.read_bytes())
    lines = _lines(BASE)
    item = next(i for i, line in enumerate(lines) if line.startswith("|0200|PROD01|"))
    old_name = "|0205|NOME ANTIGO|01012020|31122024||"
    lines.insert(item + 1, old_name)
    lines.insert(item + 1, "|0200|NOVO|ITEM NOVO|||UN|00|22030000||22|||")
    # The next line belongs to PROD01 only if it comes right after it.
    lines[item + 1], lines[item + 2] = lines[item + 2], lines[item + 1]
    e110 = next(i for i, line in enumerate(lines) if line.startswith("|E110|"))
    lines.insert(e110 + 1, "|E111|SP000207|AJUSTE|0,00|")
    write(lines, second, layout=layout)

    out = _lines(merge_files([first, second], tmp_path / "merged.txt"))
    assert out[out.index(old_name) - 1].startswith("|0200|PROD01|")
    adjust = out.index("|E111|SP000207|AJUSTE|0,00|")
    assert out[adjust - 1].startswith("|E110|")
    assert sum(line.startswith("|0200|") for line in out) == (
        sum(line.startswith("|0200|") for line in _lines(BASE)) + 1
    )


def test_ecd_keeps_the_whole_chart_of_accounts(tmp_path: Path) -> None:
    options = SyntheticOptions(obrigacao="ecd", cod_ver="009")
    first = write_synthetic(tmp_path / "1.txt", options)
    second = write_synthetic(tmp_path / "2.txt", options)
    account = next(line for line in _lines(first) if line.startswith("|I050|"))
    code = account.split("|")[6]
    new = [account.replace(f"|{code}|", f"|{code}.{n}|") for n in (1, 2)]
    _insert_after(first, "|I050|", new[:1], "009", "ecd")
    _insert_after(second, "|I050|", new[1:], "009", "ecd")
    merged = _lines(merge_files([first, second], tmp_path / "merged.txt"))
    assert [line for line in merged if line.startswith("|I050|")] == [account, *new]


def test_contribuicoes_keeps_every_accountant_and_i010(tmp_path: Path) -> None:
    """0100 and I010 are "vários por arquivo" in EFD-Contribuições."""
    layout = load_layout("006", "efd_contribuicoes")
    options = SyntheticOptions(obrigacao="efd_contribuicoes", cod_ver="006")
    paths = []
    for number, name in enumerate(("CONTADORA UM", "CONTADOR DOIS")):
        path = write_synthetic(tmp_path / f"{number}.txt", options)
        names = layout.register("0100").field_names[1:]
        row = "|0100|" + "|".join(name if field == "NOME" else "" for field in names) + "|"
        lines = [line for line in _lines(path) if not line.startswith("|0100|")]
        lines.insert(lines.index(next(x for x in lines if x.startswith("|0001|"))) + 1, row)
        write(lines, path, layout=layout)
        paths.append(path)
    merged = _lines(merge_files(paths, tmp_path / "merged.txt"))
    names_found = [line.split("|")[2] for line in merged if line.startswith("|0100|")]
    assert names_found == ["CONTADORA UM", "CONTADOR DOIS"]


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        ("|C999|x|", "C999"),
        ("|0190|KG|QUILO|sobra|", "além do leiaute"),
        ("0190|KG|QUILO|", "delimitadores"),
    ],
)
def test_a_line_that_would_be_lost_stops_the_merge(tmp_path: Path, bad: str, message: str) -> None:
    path = tmp_path / "bad.txt"
    lines = _lines(BASE)
    lines.insert(4, bad)
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("latin-1"))
    with pytest.raises(SpedParseError, match=message) as caught:
        merge_files([BASE, path], tmp_path / "merged.txt")
    assert caught.value.line_no == 5
    with pytest.raises(SpedParseError, match=message):
        recompute_apuracao(path, tmp_path / "recomputed.txt")
    assert not (tmp_path / "recomputed.txt").exists()
    assert not (tmp_path / "merged.txt").exists()


def test_detail_without_its_document_is_not_given_to_another(tmp_path: Path) -> None:
    lines = _lines(BASE)
    first = next(i for i, line in enumerate(lines) if line.startswith("|C100|"))
    path = tmp_path / "orphan.txt"
    orphan = next(line for line in lines if line.startswith("|C190|"))
    lines.insert(first, orphan)
    write(lines, path, layout=load_layout("019"))
    with pytest.raises(SpedParseError, match="sem o registro pai C100"):
        merge_files([BASE, path], tmp_path / "merged.txt")


def test_merged_parts_are_still_valid(tmp_path: Path) -> None:
    """One taxpayer, one month: the entry in one file and the exit in the other."""
    layout = load_layout("019")
    lines = _lines(BASE)
    start = next(i for i, line in enumerate(lines) if line.startswith("|C100|0|"))
    exit_ = next(i for i, line in enumerate(lines) if line.startswith("|C100|1|"))
    end = next(i for i, line in enumerate(lines) if line.startswith("|C990|"))
    parts = [lines[:exit_] + lines[end:], lines[:start] + lines[exit_:]]
    # The inventory is in the first part only: its block H comes empty in the other.
    inventory = ("|H005|", "|H010|", "|H020|")
    parts[1] = [
        "|H001|1|" if line.startswith("|H001|") else line
        for line in parts[1]
        if not line.startswith(inventory)
    ]
    paths = []
    for number, part in enumerate(parts):
        path = tmp_path / f"{number}.txt"
        write([line for line in part if not line.startswith("|E116|")], path, layout=layout)
        paths.append(path)
    merged = merge_files(paths, tmp_path / "merged.txt")
    assert validate(merged) == []
    expected = [line for line in lines if not line.startswith(("|E116|", "|9", "|E990|"))]
    assert [line for line in _lines(merged) if not line.startswith(("|9", "|E990|"))] == expected
