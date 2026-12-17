"""Объектные файлы карты.

Простые (юниты, предметы, бафы, разрушаемые):
    war3map.w3u/.w3t/.w3h/.w3b

С уровнями (способности, декорации, улучшения):
    war3map.w3a/.w3d/.w3q

Формат версии 2:
    uint32 version
    uint32 count; записи: id[4], new_id[4], uint32 полей, поля
    uint32 count; записи: base_id[4], new_id[4], uint32 полей, поля

Поле простого объекта:
    id[4], uint32 тип, значение, 4 служебных байта
Поле объекта с уровнями:
    id[4], uint32 тип, uint32 уровень, uint32 данные, значение, 4 служебных байта
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from . import we

SIMPLE_FILES = {"war3map.w3u", "war3map.w3t", "war3map.w3h", "war3map.w3b"}
LEVEL_FILES = {"war3map.w3a", "war3map.w3d", "war3map.w3q"}


class ObjectFormatError(ValueError):
    pass


@dataclass
class ModField:
    id: str
    type: int
    value: object
    level: int = 0
    data: int = 0
    extra: bytes = b"\x00\x00\x00\x00"

    @property
    def type_name(self) -> str:
        return we.TYPE_NAMES.get(self.type, f"type{self.type}")


@dataclass
class ObjectMod:
    id: str
    fields: list[ModField] = field(default_factory=list)
    base_id: str | None = None

    @property
    def original_id(self) -> str:
        return self.base_id or self.id

    def field_map(self) -> dict[tuple[str, int, int], ModField]:
        return {(f.id, f.level, f.data): f for f in self.fields}


@dataclass
class ObjectFile:
    version: int = 2
    standard: list[ObjectMod] = field(default_factory=list)
    custom: list[ObjectMod] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.standard) + len(self.custom)

    def all_objects(self) -> list[ObjectMod]:
        return [*self.standard, *self.custom]


def is_level_file(name: str) -> bool:
    return name.replace("/", "\\").split("\\")[-1].lower() in LEVEL_FILES


def _read_code(data: bytes, offset: int) -> tuple[str, int]:
    if offset + 4 > len(data):
        raise ObjectFormatError(f"обрыв файла на смещении {offset}")
    return we.read_code(data, offset)


def _read_fields(
    data: bytes, offset: int, owner: str, level_based: bool
) -> tuple[list[ModField], int]:
    count, offset = we.read_uint(data, offset)
    fields: list[ModField] = []
    for _ in range(count):
        field_id, offset = _read_code(data, offset)
        value_type, offset = we.read_uint(data, offset)
        level = 0
        data_index = 0
        if level_based:
            level, offset = we.read_int(data, offset)
            data_index, offset = we.read_int(data, offset)
        if value_type == we.TYPE_STRING:
            value, offset = we.read_string(data, offset)
        elif value_type in (we.TYPE_REAL, we.TYPE_UNREAL):
            value, offset = we.read_real(data, offset)
        elif value_type == we.TYPE_INT:
            value, offset = we.read_int(data, offset)
        else:
            raise ObjectFormatError(
                f"объект {owner!r}: неизвестный тип поля {field_id!r} = {value_type}"
            )
        extra = data[offset : offset + 4]
        offset += 4
        fields.append(ModField(field_id, value_type, value, level, data_index, extra))
    return fields, offset


def read_object_file(data: bytes, level_based: bool = False) -> ObjectFile:
    if len(data) < 8:
        raise ObjectFormatError("файл короче заголовка")
    version, offset = we.read_uint(data, 0)
    result = ObjectFile(version=version)
    count, offset = we.read_uint(data, offset)
    for _ in range(count):
        object_id, offset = _read_code(data, offset)
        _new_id, offset = _read_code(data, offset)
        fields, offset = _read_fields(data, offset, object_id, level_based)
        result.standard.append(ObjectMod(object_id, fields))
    count, offset = we.read_uint(data, offset)
    for _ in range(count):
        base_id, offset = _read_code(data, offset)
        object_id, offset = _read_code(data, offset)
        fields, offset = _read_fields(data, offset, object_id, level_based)
        result.custom.append(ObjectMod(object_id, fields, base_id=base_id))
    return result


def _write_fields(fields: list[ModField], level_based: bool) -> bytes:
    chunks = [struct.pack("<I", len(fields))]
    for item in fields:
        chunks.append(item.id.encode(we.ENCODING, "replace"))
        chunks.append(struct.pack("<I", item.type))
        if level_based:
            chunks.append(struct.pack("<ii", item.level, item.data))
        chunks.append(we.encode_value(item.type, item.value))
        chunks.append(item.extra[:4].ljust(4, b"\x00"))
    return b"".join(chunks)


def write_object_file(source: ObjectFile, level_based: bool = False) -> bytes:
    chunks = [struct.pack("<II", source.version, len(source.standard))]
    for item in source.standard:
        chunks.append(item.id.encode(we.ENCODING, "replace"))
        chunks.append(b"\x00\x00\x00\x00")
        chunks.append(_write_fields(item.fields, level_based))
    chunks.append(struct.pack("<I", len(source.custom)))
    for item in source.custom:
        chunks.append((item.base_id or "").encode(we.ENCODING, "replace"))
        chunks.append(item.id.encode(we.ENCODING, "replace"))
        chunks.append(_write_fields(item.fields, level_based))
    return b"".join(chunks)


def dump_object_file(source: ObjectFile, limit: int | None = None) -> list[dict]:
    rows = []
    for kind, items in (("standard", source.standard), ("custom", source.custom)):
        for item in items[:limit] if limit else items:
            rows.append(
                {
                    "kind": kind,
                    "base": item.base_id,
                    "id": item.id,
                    "fields": [
                        {
                            "id": f.id,
                            "type": f.type_name,
                            "level": f.level,
                            "data": f.data,
                            "value": f.value,
                        }
                        for f in item.fields
                    ],
                }
            )
    return rows
