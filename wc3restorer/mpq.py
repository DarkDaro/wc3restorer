"""Чтение карт Warcraft III (MPQ v1) и доступ к файлам по блокам."""

from __future__ import annotations

import bz2
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from .crypto import name_hashes, normalize_name
from .stormlib import (
    INFO_BLOCK_TABLE,
    INFO_HASH_TABLE,
    INFO_HEADER_OFFSET,
    INFO_SECTOR_SIZE,
    MPQ_FILE_COMPRESS,
    MPQ_FILE_ENCRYPTED,
    MPQ_FILE_EXISTS,
    MPQ_FILE_IMPLODE,
    MPQ_FILE_SINGLE_UNIT,
    MPQ_OPEN_FORCE_MPQ_V1,
    MPQ_OPEN_READ_ONLY,
    StormError,
    get_lib,
)

HASH_ENTRY_FREE = 0xFFFFFFFF
BLOCK_EMPTY = (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF)


class MpqError(RuntimeError):
    pass


@dataclass
class MpqFile:
    block_index: int
    size: int
    compressed_size: int
    flags: int
    name: str | None = None
    hash_index: int | None = None

    @property
    def exists(self) -> bool:
        return bool(self.flags & MPQ_FILE_EXISTS)

    @property
    def encrypted(self) -> bool:
        return bool(self.flags & MPQ_FILE_ENCRYPTED)

    @property
    def display_name(self) -> str:
        return self.name if self.name else f"file{self.block_index:08d}.bin"


class MpqArchive:
    """Архив карты: открывается через StormLib, имена восстанавливаются по словарю."""

    def __init__(self, path: str | Path, extra_names: list[str] | tuple[str, ...] = ()) -> None:
        self.path = Path(path)
        self._lib = get_lib()
        self._handle = self._lib.open_archive(self.path, MPQ_OPEN_FORCE_MPQ_V1 | MPQ_OPEN_READ_ONLY)
        self.header_offset = self._lib.get_u64(self._handle, INFO_HEADER_OFFSET)
        self.sector_size = self._lib.get_uint(self._handle, INFO_SECTOR_SIZE) or 4096
        self._hash_entries = self._lib.hash_table(self._handle)
        self._blocks = self._lib.block_table(self._handle)
        self.files: list[MpqFile] = []
        for index, (pos, csize, size, flags) in enumerate(self._blocks):
            if pos == 0xFFFFFFFF and size == 0xFFFFFFFF:
                continue
            self.files.append(MpqFile(index, size, csize, flags))
        self.by_block = {f.block_index: f for f in self.files}
        self._resolved = False
        if extra_names:
            self.resolve_names(extra_names)

    # --- имена ---

    def resolve_names(self, candidates) -> list[MpqFile]:
        """Сопоставляет имена-кандидаты с хеш-таблицей архива."""
        pair_to_entries: dict[tuple[int, int], list[int]] = {}
        for index, (name1, name2, _locale, _platform, block) in enumerate(self._hash_entries):
            if block == HASH_ENTRY_FREE:
                continue
            pair_to_entries.setdefault((name1, name2), []).append(index)

        for candidate in candidates:
            if not candidate:
                continue
            key = name_hashes(candidate)
            entries = pair_to_entries.get(key)
            if not entries:
                continue
            clean = candidate.replace("/", "\\").lower()
            for index in entries:
                block = self._hash_entries[index][4]
                item = self.by_block.get(block)
                if item is None or item.name:
                    continue
                item.name = clean
                item.hash_index = index
        self._resolved = True
        return self.files

    def known_names(self) -> list[str]:
        return sorted(f.name for f in self.files if f.name)

    def unknown_files(self) -> list[MpqFile]:
        return [f for f in self.files if not f.name]

    # --- чтение ---

    def read(self, item: str | MpqFile) -> bytes:
        if isinstance(item, str):
            data = self._lib.read_named(self._handle, item)
            if data is None:
                raise MpqError(f"файл не найден в архиве: {item}")
            return data
        if item.name:
            data = self._lib.read_named(self._handle, item.name)
            if data is not None:
                return data
        return self._read_raw(item)

    def read_name(self, name: str) -> bytes | None:
        return self._lib.read_named(self._handle, name)

    def has_file(self, name: str) -> bool:
        return self._lib.has_file(self._handle, name)

    def _read_raw(self, item: MpqFile) -> bytes:
        """Прямое чтение блока без имени (без шифрования и нестандартных сжатий)."""
        if item.encrypted:
            raise MpqError(f"блок {item.block_index} зашифрован, имя неизвестно")
        pos = self._blocks[item.block_index][0] + self.header_offset
        with self.path.open("rb") as stream:
            if item.flags & MPQ_FILE_SINGLE_UNIT:
                stream.seek(pos)
                chunk = stream.read(item.compressed_size)
                return self._decompress(chunk, single=True)
            if item.flags & (MPQ_FILE_COMPRESS | MPQ_FILE_IMPLODE):
                count = (item.size + self.sector_size - 1) // self.sector_size
                stream.seek(pos)
                offsets = struct.unpack(f"<{count + 1}I", stream.read(4 * (count + 1)))
                data = bytearray()
                base = pos
                for i in range(count):
                    size = offsets[i + 1] - offsets[i]
                    if size <= 0:
                        continue
                    stream.seek(base + offsets[i])
                    data += self._decompress(stream.read(size), implode=not (item.flags & MPQ_FILE_COMPRESS))
                return bytes(data[: item.size])
            stream.seek(pos)
            return stream.read(item.size)

    @staticmethod
    def _decompress(chunk: bytes, single: bool = False, implode: bool = False) -> bytes:
        if not chunk:
            return b""
        if implode:
            raise MpqError("сжатие PKWARE пока не поддерживается для файлов без имени")
        if single:
            mask, payload = chunk[0], chunk[1:]
        else:
            mask, payload = chunk[0], chunk[1:]
        if mask == 0:
            return payload
        if mask & 0x02:
            return zlib.decompress(payload)
        if mask & 0x10:
            return bz2.decompress(payload)
        raise MpqError(f"неизвестное сжатие сектора: 0x{mask:02X}")

    # --- извлечение ---

    def extract_all(self, destination: str | Path, include_unknown: bool = True) -> dict[str, int]:
        destination = Path(destination)
        destination.mkdir(parents=True, exist_ok=True)
        root = destination.resolve()
        stats = {"files": 0, "unknown": 0, "skipped": 0}
        for item in self.files:
            if not item.name and not include_unknown:
                stats["skipped"] += 1
                continue
            name = sanitize_name(item.display_name)
            if not item.name:
                stats["unknown"] += 1
            target = (destination / name).resolve()
            if target != root and root not in target.parents:
                stats["skipped"] += 1
                continue
            if target.exists():
                stats["skipped"] += 1
                continue
            try:
                data = self.read(item)
            except (MpqError, StormError):
                stats["skipped"] += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            stats["files"] += 1
        return stats

    # --- прочее ---

    def __enter__(self) -> "MpqArchive":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        if self._handle:
            self._lib.close_archive(self._handle)
            self._handle = 0

    def __repr__(self) -> str:
        known = sum(1 for f in self.files if f.name)
        return f"<MpqArchive {self.path.name} файлов={len(self.files)} с именами={known}>"


def sanitize_name(name: str) -> str:
    parts = []
    for part in name.replace("\\", "/").split("/"):
        if part in ("", ".", ".."):
            continue
        parts.append(part)
    return "/".join(parts) or "unnamed"
