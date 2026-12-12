"""Lethal Trifecta trace names are a table. Every row must match the code."""

import re
from pathlib import Path

from src.agent.domain.trace import UNTRUSTED_INJECTION_MARKER, Trace

README = Path(__file__).resolve().parents[2] / "README.md"
_NAME = re.compile(r"`([a-z][a-z0-9_]*)`")


def _lethal_trifecta(text: str) -> str:
    start = text.index("## Lethal Trifecta")
    rest = text[start:]
    return rest.split("\n## ", 1)[0]


def _trace_name_rows(section: str) -> list[tuple[str, str]]:
    start = section.index("### Trace names")
    rows: list[tuple[str, str]] = []
    seen_header = False
    for line in section[start:].splitlines()[1:]:
        stripped = line.strip()
        if stripped.startswith("#"):
            break
        if not stripped.startswith("|"):
            if rows:
                break
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if cells == ["name", "check"]:
            seen_header = True
            continue
        if all(cell and set(cell) <= set("-: ") for cell in cells):
            continue
        if len(cells) != 2:
            raise AssertionError(cells)
        name = _NAME.fullmatch(cells[0])
        if name is None:
            raise AssertionError(cells[0])
        rows.append((name.group(1), cells[1]))
    if not seen_header or not rows:
        raise AssertionError("Trace names table is empty")
    return rows


def test_readme_trace_names_match_code():
    section = _lethal_trifecta(README.read_text(encoding="utf-8"))
    for name, check in _trace_name_rows(section):
        if check == "trace field":
            assert name in Trace.model_fields, name
        elif check == "injection marker":
            assert name == UNTRUSTED_INJECTION_MARKER, name
        else:
            raise AssertionError(check)
