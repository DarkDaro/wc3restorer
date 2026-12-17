"""war3map.w3i — информация о карте."""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from . import we

ENCODING = we.ENCODING


class W3IError(ValueError):
    pass


@dataclass
class MapPlayer:
    number: int = 0
    type: int = 1
    race: int = 1
    pos: int = 0
    name: str = "Unknow"
    x: float = 0.0
    y: float = 0.0
    low_prio: int = 0
    high_prio: int = 0


@dataclass
class MapClan:
    flags: int = 0
    mask: int = -1
    name: str = "Unknow"


@dataclass
class MapInfo:
    version: int = 25
    saves: int = 0
    editor_version: int = 0
    name: str = ""
    author: str = ""
    description: str = ""
    recommended: str = ""
    camera: bytes = b"\x00" * 56
    flags: int = 0
    tileset: int = ord("A")
    load_index: int = -1
    load_path: str = ""
    load_text: str = ""
    load_title: str = ""
    load_sub: str = ""
    prolog_index: int = 0
    prolog_path: str = ""
    prolog_text: str = ""
    prolog_title: str = ""
    prolog_sub: str = ""
    fog_style: int = 0
    fog_start: float = 0.0
    fog_end: float = 0.0
    fog_density: float = 0.0
    fog_color: bytes = b"\x00\x00\x00\xff"
    water_color: int = 0
    water_path: str = ""
    tail5: bytes = b"\x00" * 5
    players: list[MapPlayer] = field(default_factory=list)
    clans: list[MapClan] = field(default_factory=list)
    roc_a: int = 0
    roc_b: int = 0
    after: list[int] = field(default_factory=lambda: [0, 0, 0, 0])

    @property
    def is_tft(self) -> bool:
        return self.version == 25

    # --- чтение ---

    @classmethod
    def parse(cls, data: bytes) -> "MapInfo":
        offset = 0

        def read_int() -> int:
            nonlocal offset
            if offset + 4 > len(data):
                raise W3IError(f"обрыв на смещении {offset}")
            value = struct.unpack_from("<i", data, offset)[0]
            offset += 4
            return value

        def read_real() -> float:
            nonlocal offset
            value, offset = we.read_real(data, offset)
            return value

        def read_string() -> str:
            nonlocal offset
            value, offset = we.read_string(data, offset)
            return value

        def read_bytes(size: int) -> bytes:
            nonlocal offset
            chunk = data[offset : offset + size]
            offset += size
            return chunk

        info = cls()
        info.version = read_int()
        if info.version != 25:
            info.version = 18
        info.saves = read_int()
        info.editor_version = read_int()
        info.name = read_string()
        info.author = read_string()
        info.description = read_string()
        info.recommended = read_string()
        info.camera = read_bytes(56).ljust(56, b"\x00")
        info.flags = read_int()
        info.tileset = read_bytes(1)[0] if offset < len(data) else 0

        if info.is_tft:
            info.load_index = read_int()
            info.load_path = read_string()
        else:
            info.roc_a = read_int()
        info.load_text = read_string()
        info.load_title = read_string()
        info.load_sub = read_string()

        if info.is_tft:
            info.prolog_index = read_int()
            info.prolog_path = read_string()
        else:
            info.roc_b = read_int()
        info.prolog_text = read_string()
        info.prolog_title = read_string()
        info.prolog_sub = read_string()

        if info.is_tft:
            info.fog_style = read_int()
            info.fog_start = read_real()
            info.fog_end = read_real()
            info.fog_density = read_real()
            info.fog_color = read_bytes(4)
            info.water_color = read_int()
            info.water_path = read_string()
            info.tail5 = read_bytes(5)

        count = read_int()
        for _ in range(count):
            player = MapPlayer()
            player.number = read_int()
            player.type = read_int()
            player.race = read_int()
            player.pos = read_int()
            player.name = read_string()
            player.x = read_real()
            player.y = read_real()
            player.low_prio = read_int()
            player.high_prio = read_int()
            info.players.append(player)

        count = read_int()
        for _ in range(count):
            clan = MapClan()
            clan.flags = read_int()
            clan.mask = read_int()
            clan.name = read_string()
            info.clans.append(clan)

        info.after = [read_int()]
        if info.is_tft:
            info.after.append(read_int())
        info.after.extend([read_int(), read_int()])
        return info

    @classmethod
    def from_file(cls, path) -> "MapInfo":
        with open(path, "rb") as stream:
            return cls.parse(stream.read())

    # --- запись ---

    def to_bytes(self) -> bytes:
        chunks: list[bytes] = [
            we.encode_int(self.version),
            we.encode_int(self.saves),
            we.encode_int(self.editor_version),
            we.encode_string(self.name),
            we.encode_string(self.author),
            we.encode_string(self.description),
            we.encode_string(self.recommended),
            self.camera.ljust(56, b"\x00")[:56],
            we.encode_int(self.flags),
            bytes([self.tileset & 0xFF]),
        ]
        if self.is_tft:
            chunks.append(we.encode_int(self.load_index))
            chunks.append(we.encode_string(self.load_path))
        else:
            chunks.append(we.encode_int(self.roc_a))
        chunks.append(we.encode_string(self.load_text))
        chunks.append(we.encode_string(self.load_title))
        chunks.append(we.encode_string(self.load_sub))

        if self.is_tft:
            chunks.append(we.encode_int(self.prolog_index))
            chunks.append(we.encode_string(self.prolog_path))
        else:
            chunks.append(we.encode_int(self.roc_b))
        chunks.append(we.encode_string(self.prolog_text))
        chunks.append(we.encode_string(self.prolog_title))
        chunks.append(we.encode_string(self.prolog_sub))

        if self.is_tft:
            chunks.append(we.encode_int(self.fog_style))
            chunks.append(we.encode_real(self.fog_start))
            chunks.append(we.encode_real(self.fog_end))
            chunks.append(we.encode_real(self.fog_density))
            chunks.append(self.fog_color.ljust(4, b"\x00")[:4])
            chunks.append(we.encode_int(self.water_color))
            chunks.append(we.encode_string(self.water_path))
            chunks.append(self.tail5.ljust(5, b"\x00")[:5])

        chunks.append(we.encode_int(len(self.players)))
        for player in self.players:
            chunks.extend(
                [
                    we.encode_int(player.number),
                    we.encode_int(player.type),
                    we.encode_int(player.race),
                    we.encode_int(player.pos),
                    we.encode_string(player.name),
                    we.encode_real(player.x),
                    we.encode_real(player.y),
                    we.encode_int(player.low_prio),
                    we.encode_int(player.high_prio),
                ]
            )
        chunks.append(we.encode_int(len(self.clans)))
        for clan in self.clans:
            chunks.extend(
                [we.encode_int(clan.flags), we.encode_int(clan.mask), we.encode_string(clan.name)]
            )
        after = list(self.after) or [0, 0, 0, 0]
        chunks.append(we.encode_int(after[0]))
        index = 1
        if self.is_tft and len(after) > 1:
            chunks.append(we.encode_int(after[1]))
            index = 2
        chunks.append(we.encode_int(after[index] if index < len(after) else 0))
        chunks.append(we.encode_int(after[index + 1] if index + 1 < len(after) else 0))
        return b"".join(chunks)

    def save(self, path) -> None:
        with open(path, "wb") as stream:
            stream.write(self.to_bytes())
