"""Таблица строк war3map.wts."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

ENCODING = "cp1251"

_STRING_RE = re.compile(r"^\s*STRING\s+(\d+)\s*$", re.IGNORECASE)


@dataclass
class LocaleStrings:
    values: dict[int, str] = field(default_factory=dict)
    _by_text: dict[str, int] = field(default_factory=dict)
    _next: int = 1
    encoding: str = ENCODING

    @classmethod
    def parse(cls, data: bytes) -> "LocaleStrings":
        if data.startswith(b"\xef\xbb\xbf"):
            encoding = "utf-8-sig"
            text = data.decode(encoding, "replace").lstrip("\ufeff")
        else:
            try:
                text = data.decode("utf-8")
                encoding = "utf-8"
            except UnicodeDecodeError:
                encoding = ENCODING
                text = data.decode(encoding, "replace")
        result = cls(encoding=encoding)
        lines = text.splitlines()
        index = 0
        while index < len(lines):
            match = _STRING_RE.match(lines[index])
            if not match:
                index += 1
                continue
            number = int(match.group(1))
            index += 1
            while index < len(lines) and lines[index].strip() != "{":
                if _STRING_RE.match(lines[index]):
                    break
                index += 1
            if index >= len(lines) or lines[index].strip() != "{":
                continue
            index += 1
            body: list[str] = []
            while index < len(lines) and lines[index].strip() != "}":
                body.append(lines[index])
                index += 1
            index += 1
            value = "\n".join(body)
            if number not in result.values:
                result.values[number] = value
                result._by_text.setdefault(value, number)
            result._next = max(result._next, number + 1)
        return result

    @classmethod
    def from_file(cls, path) -> "LocaleStrings":
        with open(path, "rb") as stream:
            return cls.parse(stream.read())

    def to_bytes(self) -> bytes:
        chunks: list[str] = []
        for number in sorted(self.values):
            chunks.append(f"STRING {number}\n{{\n{self.values[number]}\n}}\n\n")
        return "".join(chunks).encode(self.encoding, "replace")

    def save(self, path) -> None:
        with open(path, "wb") as stream:
            stream.write(self.to_bytes())

    # --- доступ ---

    def get(self, number: int, default: str = "") -> str:
        return self.values.get(number, default)

    def have_text(self, text: str) -> bool:
        return text in self._by_text

    def index_by_text(self, text: str) -> int:
        return self._by_text[text]

    def add(self, text: str) -> int:
        if text in self._by_text:
            return self._by_text[text]
        number = self._next
        self._next += 1
        self.values[number] = text
        self._by_text[text] = number
        return number

    def resolve(self, value: str) -> str:
        """TRIGSTR_123 -> текст; остальные строки без изменений."""
        if value.startswith("TRIGSTR_"):
            try:
                number = int(value[8:])
            except ValueError:
                return value
            return self.values.get(number, value)
        return value

    def make(self, value: str) -> str:
        """Текст -> TRIGSTR_n (с добавлением в таблицу)."""
        return f"TRIGSTR_{self.add(value)}"
