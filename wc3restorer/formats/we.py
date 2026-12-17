"""Значения Warcraft III в объектных файлах (Functions.cs)."""

from __future__ import annotations

import math
import struct

ENCODING = "cp1251"

TYPE_INT = 0
TYPE_REAL = 1
TYPE_UNREAL = 2
TYPE_STRING = 3

TYPE_NAMES = {0: "int", 1: "real", 2: "unreal", 3: "string"}


def read_int(data: bytes, offset: int) -> tuple[int, int]:
    return struct.unpack_from("<i", data, offset)[0], offset + 4


def read_uint(data: bytes, offset: int) -> tuple[int, int]:
    return struct.unpack_from("<I", data, offset)[0], offset + 4


def read_real(data: bytes, offset: int) -> tuple[float, int]:
    return struct.unpack_from("<f", data, offset)[0], offset + 4


def read_code(data: bytes, offset: int) -> tuple[str, int]:
    return data[offset : offset + 4].decode(ENCODING, "replace"), offset + 4


def read_string(data: bytes, offset: int) -> tuple[str, int]:
    end = data.find(b"\x00", offset)
    if end < 0:
        end = len(data)
    raw = data[offset:end]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode(ENCODING, "replace")
    return text, end + 1


def read_value(data: bytes, offset: int, value_type: int):
    if value_type == TYPE_STRING:
        return read_string(data, offset)
    if value_type in (TYPE_REAL, TYPE_UNREAL):
        return read_real(data, offset)
    return read_int(data, offset)


def encode_int(value: int) -> bytes:
    return struct.pack("<i", int(value))


def encode_bool(value: bool) -> bytes:
    return struct.pack("<i", 1 if value else 0)


def encode_real(value: float) -> bytes:
    return struct.pack("<f", float(value))


def encode_string(value: str) -> bytes:
    return value.encode(ENCODING, "replace") + b"\x00"


def encode_value(value_type: int, value) -> bytes:
    if value_type == TYPE_STRING:
        return encode_string("" if value is None else str(value))
    if value_type in (TYPE_REAL, TYPE_UNREAL):
        return encode_real(float(value))
    if isinstance(value, bool):
        return encode_bool(value)
    return encode_int(int(value))


def type_of_value(value) -> int:
    if isinstance(value, str):
        return TYPE_STRING
    if isinstance(value, float):
        return TYPE_REAL
    return TYPE_INT


def format_value(value_type: int, value) -> str:
    if value_type == TYPE_STRING:
        return repr(value)
    if value_type in (TYPE_REAL, TYPE_UNREAL):
        return f"{value:g}"
    return str(value)
