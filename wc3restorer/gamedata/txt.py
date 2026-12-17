"""Чтение TXT-таблиц Warcraft III (INI-подобный формат)."""

from __future__ import annotations

from dataclasses import dataclass, field

ENCODING = "cp1251"


@dataclass
class TxtTable:
    sections: dict[str, dict[str, str]] = field(default_factory=dict)

    def get(self, section: str, key: str, default: str = "") -> str:
        return self.sections.get(section, {}).get(key, default)

    def __len__(self) -> int:
        return len(self.sections)


def _clean_value(value: str) -> str:
    value = value.strip()
    if value.endswith(","):
        value = value[:-1]
    if len(value) >= 2 and value.startswith('"') and value.endswith('"'):
        value = value[1:-1]
    return value


def parse_txt(text: str) -> TxtTable:
    table = TxtTable()
    section: dict[str, str] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("//", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = table.sections.setdefault(line[1:-1].strip(), {})
            continue
        if section is None or "=" not in line:
            continue
        key, value = line.split("=", 1)
        section[key.strip()] = _clean_value(value)
    return table


def decode_text(raw: bytes) -> str:
    """TXT игры бывают в CP1251 и в UTF-8 (обычно с BOM)."""
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode(ENCODING, "replace")


def read_txt(path) -> TxtTable:
    with open(path, "rb") as stream:
        return parse_txt(decode_text(stream.read()))


def split_values(value: str) -> list[str]:
    """Разбивает значение TXT на параметры: запятые вне кавычек.

    Так же, как TxtReader в оригинале: кавычки снимаются, запятая внутри
    кавычек остаётся частью значения, пустые параметры сохраняются.
    """
    values: list[str] = []
    index = 0
    size = len(value)
    while True:
        while index < size and value[index] in " \t":
            index += 1
        if index < size and value[index] == '"':
            index += 1
            start = index
            while index < size and value[index] != '"':
                index += 1
            values.append(value[start:index])
            index += 1
        else:
            start = index
            while index < size and value[index] not in ",\r\n":
                index += 1
            values.append(value[start:index].strip())
        while index < size and value[index] in " \t":
            index += 1
        if index < size and value[index] == ",":
            index += 1
            continue
        break
    return values


def merge_txt(base: TxtTable, extra: TxtTable) -> TxtTable:
    result = TxtTable()
    for name, values in base.sections.items():
        result.sections[name] = dict(values)
    for name, values in extra.sections.items():
        result.sections.setdefault(name, {}).update(values)
    return result
