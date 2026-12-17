"""Чтение таблиц SLK (SYLK), которые использует Warcraft III."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

ENCODING = "cp1251"
_FAST_LINE_RE = re.compile(r"^C;X(\d+);(?:Y(\d+);)?K(.*)$")


def _split(line: str) -> list[str]:
    parts: list[str] = []
    current: list[str] = []
    quoted = False
    index = 0
    while index < len(line):
        char = line[index]
        if char == '"':
            if quoted and index + 1 < len(line) and line[index + 1] == '"':
                current.append('"')
                index += 2
                continue
            quoted = not quoted
            current.append(char)
        elif char == ";" and not quoted:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
        index += 1
    parts.append("".join(current))
    return parts


def _cell_value(raw: str):
    if not raw.startswith("K"):
        return None
    value = raw[1:]
    if value == "":
        return ""
    if value.startswith('"'):
        text = value[1:]
        if text.endswith('"'):
            text = text[:-1]
        return text.replace('""', '"')
    try:
        if any(ch in value for ch in ".eE") and not value.lower().startswith("0x"):
            return float(value)
        return int(value)
    except ValueError:
        return value


@dataclass
class SlkTable:
    fields: list[str] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)

    @property
    def by_id(self) -> dict[str, dict]:
        result = {}
        for row in self.rows:
            key = row.get(self.fields[0]) if self.fields else None
            if key is not None:
                result[str(key)] = row
        return result

    def get(self, object_id: str) -> dict | None:
        for row in self.rows:
            if str(row.get(self.fields[0])) == object_id:
                return row
        return None

    def __len__(self) -> int:
        return len(self.rows)


def _parse_slk_fast(text: str) -> SlkTable:
    cells: dict[int, dict[int, object]] = {}
    max_col = 0
    current_row = 0
    for line in text.splitlines():
        if not line or not line.startswith("C;"):
            continue
        match = _FAST_LINE_RE.match(line)
        if match is not None:
            col = int(match.group(1))
            if match.group(2) is not None:
                current_row = int(match.group(2))
            row = current_row
            value = _cell_value("K" + match.group(3))
            cells.setdefault(row, {})[col] = value
            if col > max_col:
                max_col = col
            continue
        parts = _split(line)
        col = None
        value = None
        row = current_row
        for part in parts[1:]:
            if part.startswith("X"):
                col = int(part[1:])
            elif part.startswith("Y"):
                row = int(part[1:])
                current_row = row
            elif part.startswith("K"):
                value = _cell_value(part)
        if col is None or row is None:
            continue
        cells.setdefault(row, {})[col] = value
        max_col = max(max_col, col)

    header_row = cells.get(1, {})
    fields = [str(header_row.get(col, f"col{col}")) for col in range(1, max_col + 1)]
    table = SlkTable(fields=fields)
    for row_number in sorted(cells):
        if row_number == 1:
            continue
        source = cells[row_number]
        record = {}
        for col in range(1, max_col + 1):
            record[fields[col - 1]] = source.get(col, "")
        table.rows.append(record)
    return table


def parse_slk(text: str, fast: bool = False) -> SlkTable:
    if fast:
        return _parse_slk_fast(text)
    cells: dict[int, dict[int, object]] = {}
    max_col = 0
    current_row = 0
    for line in text.splitlines():
        if not line or not line.startswith("C;"):
            continue
        parts = _split(line)
        col = None
        value = None
        row = current_row
        for part in parts[1:]:
            if part.startswith("X"):
                col = int(part[1:])
            elif part.startswith("Y"):
                row = int(part[1:])
                current_row = row
            elif part.startswith("K"):
                value = _cell_value(part)
        if col is None or row is None:
            continue
        cells.setdefault(row, {})[col] = value
        max_col = max(max_col, col)

    header_row = cells.get(1, {})
    fields = [str(header_row.get(col, f"col{col}")) for col in range(1, max_col + 1)]
    table = SlkTable(fields=fields)
    for row_number in sorted(cells):
        if row_number == 1:
            continue
        source = cells[row_number]
        record = {}
        for col in range(1, max_col + 1):
            if col - 1 < len(fields):
                record[fields[col - 1]] = source.get(col, "")
        table.rows.append(record)
    return table


def read_slk(path, fast: bool = False) -> SlkTable:
    with open(path, "rb") as stream:
        return parse_slk(stream.read().decode(ENCODING, "replace"), fast=fast)
