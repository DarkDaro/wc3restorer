"""war3map.imp — таблица импортированных файлов."""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from . import we

# файлы, которые не являются импортом (WarFiles.cs:287)
SERVICE_FILES = {
    "(listfile)",
    "(signature)",
    "(attributes)",
    "war3map.w3e",
    "war3map.shd",
    "war3map.w3i",
    "war3map.doo",
    "war3mapunits.doo",
    "war3map.wtg",
    "war3map.wct",
    "war3map.wts",
    "war3map.w3r",
    "war3map.w3c",
    "war3map.w3s",
    "war3map.w3u",
    "war3map.w3t",
    "war3map.w3a",
    "war3map.w3b",
    "war3map.w3d",
    "war3map.w3q",
    "war3map.w3h",
    "war3map.imp",
    "war3map.j",
    "scripts\\war3map.j",
    "war3map.mmp",
    "war3mappath.tga",
    "war3map.wpm",
    "war3mapmap.blp",
    "war3mapmap.tga",
    "war3mappreview.tga",
    "war3mapmisc.txt",
    "war3mapskin.txt",
    "war3mapextra.txt",
}


@dataclass
class ImportEntry:
    flag: int = 5
    path: str = ""


@dataclass
class ImportFile:
    version: int = 1
    entries: list[ImportEntry] = field(default_factory=list)

    @classmethod
    def parse(cls, data: bytes) -> "ImportFile":
        version, offset = we.read_uint(data, 0)
        count, offset = we.read_uint(data, offset)
        result = cls(version)
        for _ in range(count):
            flag = data[offset]
            path, offset = we.read_string(data, offset + 1)
            result.entries.append(ImportEntry(flag, path))
        return result

    @classmethod
    def from_file(cls, path) -> "ImportFile":
        with open(path, "rb") as stream:
            return cls.parse(stream.read())

    def to_bytes(self) -> bytes:
        chunks = [struct.pack("<II", self.version, len(self.entries))]
        for entry in self.entries:
            chunks.append(bytes([entry.flag & 0xFF]))
            chunks.append(we.encode_string(entry.path))
        return b"".join(chunks)

    def save(self, path) -> None:
        with open(path, "wb") as stream:
            stream.write(self.to_bytes())

    def custom_paths(self) -> list[str]:
        return [entry.path for entry in self.entries if entry.path.lower() not in SERVICE_FILES]


def make_import(paths) -> ImportFile:
    result = ImportFile()
    for path in paths:
        normalized = path.replace("/", "\\")
        if normalized.lower() in SERVICE_FILES:
            continue
        result.entries.append(ImportEntry(5, normalized))
    return result
