"""Словарное восстановление имён файлов карты."""

from __future__ import annotations

import os
import re
from pathlib import Path

STANDARD_NAMES = [
    "(listfile)",
    "(attributes)",
    "(signature)",
    "war3map.w3e",
    "war3map.shd",
    "war3map.w3i",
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
    "war3map.wpm",
    "war3map.doo",
    "war3mapUnits.doo",
    "war3map.wtg",
    "war3map.wct",
    "war3map.wts",
    "war3map.imp",
    "war3map.j",
    "scripts\\war3map.j",
    "war3map.lua",
    "scripts\\war3map.lua",
    "war3map.mmp",
    "war3mappath.tga",
    "war3mapMap.blp",
    "war3mapMap.tga",
    "war3mapPreview.tga",
    "war3mapmisc.txt",
    "war3mapskin.txt",
    "war3mapextra.txt",
    "war3mapImported\\",
]

DEFAULT_LISTFILE_DIRS = [
    Path(__file__).resolve().parent.parent / "ListFiles",
    Path(__file__).resolve().parent.parent / "listfiles",
]

_TEXT_SUFFIXES = (b".mdl", b".mdx", b".blp")
_NAME_RE = re.compile(rb"[ -~]{1,260}")


def _decode_lines(raw: bytes):
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("latin-1")
    for line in text.splitlines():
        line = line.strip().strip('"')
        if not line or line.startswith(("#", ";", "//")):
            continue
        yield line


def load_dictionary(path: str | Path) -> list[str]:
    path = Path(path)
    if not path.exists():
        return []
    return list(_decode_lines(path.read_bytes()))


def load_dictionaries(paths) -> list[str]:
    names: list[str] = []
    for path in paths:
        names.extend(load_dictionary(path))
    return names


def default_dictionaries() -> list[Path]:
    folders: list[Path] = []
    env = os.environ.get("WC3_TOOLKIT_LISTFILES")
    if env:
        folders.extend(Path(part).expanduser() for part in env.split(os.pathsep) if part)
    folders.extend(DEFAULT_LISTFILE_DIRS)

    found: list[Path] = []
    seen: set[Path] = set()
    single = os.environ.get("WC3_TOOLKIT_LISTFILE")
    if single:
        path = Path(single).expanduser()
        if path.is_file():
            found.append(path)
            seen.add(path)
    for folder in folders:
        if folder in seen or not folder.is_dir():
            continue
        seen.add(folder)
        for path in sorted(folder.glob("*.txt")):
            if path not in seen:
                found.append(path)
                seen.add(path)
    return found


def scan_model_names(data: bytes) -> set[str]:
    """Имена, на которые ссылается модель (текстуры, соседние .mdl/.mdx)."""
    names: set[str] = set()
    for suffix in _TEXT_SUFFIXES:
        start = 0
        while True:
            pos = data.find(suffix, start)
            if pos < 0:
                break
            start = pos + 1
            begin = data.rfind(b"\x00", max(0, pos - 260), pos)
            begin = begin + 1 if begin >= 0 else max(0, pos - 260)
            candidate = data[begin : pos + len(suffix)]
            if not _NAME_RE.fullmatch(candidate):
                continue
            try:
                text = candidate.decode("ascii")
            except UnicodeDecodeError:
                continue
            if "\\" in text or "." in text:
                names.add(text)
    return names


def candidate_names(archive, dictionaries=()) -> list[str]:
    names: list[str] = list(STANDARD_NAMES)
    names.extend(dictionaries)
    if archive.has_file("(listfile)"):
        raw = archive.read_name("(listfile)") or b""
        names.extend(_decode_lines(raw))
    return names


def recover(archive, dictionaries=()) -> list[str]:
    """Восстанавливает имена и возвращает список неизвестных блоков."""
    archive.resolve_names(candidate_names(archive, dictionaries))
    return [f.display_name for f in archive.unknown_files()]
