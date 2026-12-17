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
    b0, b1, b2, b3 = data[offset : offset + 4]
    base = 2.0 * math.pow(4.0, (b3 - 192) if b3 >= 128 else (b3 - 64))
    value = b0 * base / 8388608.0 + b1 * base / 32768.0
    if b2 > 128:
        value += base + (b2 - 128) * base / 64.0
    else:
        value += b2 * base / 128.0
    value += base
    if b3 >= 128:
        value = -value
    return round(value, 2), offset + 4


def read_code(data: bytes, offset: int) -> tuple[str, int]:
    return data[offset : offset + 4].decode(ENCODING, "replace"), offset + 4


def read_string(data: bytes, offset: int) -> tuple[str, int]:
    end = data.find(b"\x00", offset)
    if end < 0:
        end = len(data)
    return data[offset:end].decode(ENCODING, "replace"), end + 1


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
    """Кодирование по ValueToWE(double) из оригинала."""
    result = bytearray(4)
    number = abs(value)
    exponent = 60
    while 2.0 * math.pow(4.0, exponent - 64) <= number:
        exponent += 1
    exponent -= 1
    base = 2.0 * math.pow(4.0, exponent - 64)
    number -= base
    if number <= base:
        result[2] = int(number / (base / 128.0)) & 0xFF
        number -= result[2] * (base / 128.0)
    else:
        number -= base
        result[2] = int(number / (base / 64.0)) & 0xFF
        number -= result[2] * (base / 64.0)
        result[2] = (result[2] + 128) & 0xFF
    result[1] = int(number / (base / 32768.0)) & 0xFF
    number -= result[1] * (base / 32768.0)
    result[0] = int(number / (base / 8388608.0)) & 0xFF
    if value < 0:
        exponent += 128
    result[3] = exponent & 0xFF
    return bytes(result)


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
