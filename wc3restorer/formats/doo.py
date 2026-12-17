"""war3mapUnits.doo — пустой файл юнитов со стартовыми позициями."""

from __future__ import annotations

import struct

from . import we

SIGNATURE = b"W3do"
VERSION = 8
SUBVERSION = 11


def make_units_doo(map_info) -> bytes:
    chunks: list[bytes] = [
        SIGNATURE,
        struct.pack("<ii", VERSION, SUBVERSION),
        struct.pack("<i", len(map_info.players)),
    ]
    for index, player in enumerate(map_info.players):
        chunks.append(b"sloc")
        chunks.append(we.encode_int(0))
        chunks.append(we.encode_real(player.x))
        chunks.append(we.encode_real(player.y))
        chunks.append(we.encode_int(0))
        chunks.append(we.encode_int(0))
        chunks.append(we.encode_real(1.0))
        chunks.append(we.encode_real(1.0))
        chunks.append(we.encode_real(1.0))
        chunks.append(bytes([2]))
        chunks.append(we.encode_int(player.number))
        chunks.append(b"\x00\x00")
        chunks.append(we.encode_int(0))
        chunks.append(we.encode_int(0))
        chunks.append(we.encode_int(-1))
        chunks.extend(we.encode_int(0) for _ in range(10))
        chunks.append(we.encode_int(1))
        chunks.append(we.encode_int(-1))
        chunks.append(we.encode_int(-1))
        chunks.append(we.encode_int(index))
    return b"".join(chunks)


def save_units_doo(map_info, path) -> None:
    with open(path, "wb") as stream:
        stream.write(make_units_doo(map_info))


def make_sloc_doo(locations: list[tuple[int, float, float, int]]) -> bytes:
    """Стартовые позиции из скрипта: (owner, x, y, id), как в Xdep."""
    chunks: list[bytes] = [
        SIGNATURE,
        struct.pack("<ii", VERSION, SUBVERSION),
        struct.pack("<i", len(locations)),
    ]
    for owner, x, y, item_id in locations:
        chunks.append(b"sloc")
        chunks.append(struct.pack("<I", owner))
        chunks.append(struct.pack("<ffff", x, y, 1024.0, 0.0))
        chunks.append(struct.pack("<fff", 1.0, 1.0, 1.0))
        chunks.append(bytes([2]))
        chunks.append(struct.pack("<I", owner))
        chunks.append(b"\x00\x00")
        chunks.append(struct.pack("<II", 0, 0))
        chunks.append(struct.pack("<I", 0xFFFFFFFF))
        chunks.append(struct.pack("<10I", *([0] * 10)))
        chunks.append(struct.pack("<III", 1, 0xFFFFFFFF, 0xFFFFFFFF))
        chunks.append(struct.pack("<I", item_id))
    return b"".join(chunks) + b"\n"
