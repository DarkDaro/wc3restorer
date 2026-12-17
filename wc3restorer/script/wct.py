"""Сборка war3map.wct версии 1: блоки текста script-триггеров."""

from __future__ import annotations


def _u32(value: int) -> bytes:
    return int(value).to_bytes(4, "little", signed=False)


def _cstring(value: str) -> bytes:
    return value.encode("utf-8") + b"\0"


def build_wct(blocks: list[str], comment: str = "", common: str = "") -> bytes:
    out = bytearray()
    out += _u32(1)
    out += _cstring(comment)
    if common:
        data = common.encode("utf-8")
        out += _u32(len(data) + 1)
        out += data + b"\0"
    else:
        out += _u32(0)
    out += _u32(len(blocks))
    for block in blocks:
        data = block.encode("utf-8")
        out += _u32(len(data) + 1)
        out += data + b"\0"
    return bytes(out)


def _decode_block(raw: bytes) -> str:
    if raw.endswith(b"\0"):
        raw = raw[:-1]
    return raw.decode("utf-8", "replace")


def parse_wct(data: bytes) -> tuple[str, str, list[str]]:
    """Читает WCT так же, как редактор: комментарий, общий скрипт, блоки триггеров."""
    if len(data) < 4 or int.from_bytes(data[:4], "little") != 1:
        raise ValueError("не WCT версии 1")
    offset = 4
    end = data.index(b"\0", offset)
    comment = data[offset:end].decode("utf-8", "replace")
    offset = end + 1
    size = int.from_bytes(data[offset : offset + 4], "little")
    offset += 4
    common = _decode_block(data[offset : offset + size]) if size else ""
    offset += size
    count = int.from_bytes(data[offset : offset + 4], "little")
    offset += 4
    blocks: list[str] = []
    for _ in range(count):
        if offset + 4 > len(data):
            break
        size = int.from_bytes(data[offset : offset + 4], "little")
        offset += 4
        if not size:
            blocks.append("")
            continue
        blocks.append(_decode_block(data[offset : offset + size]))
        offset += size
    return comment, common, blocks
