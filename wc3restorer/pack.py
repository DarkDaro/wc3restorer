"""Сборка карты: заголовок HM3W + MPQ v1."""

from __future__ import annotations

import struct
import tempfile
from pathlib import Path

from .stormlib import (
    MPQ_CREATE_ARCHIVE_V1,
    MPQ_CREATE_LISTFILE,
    MPQ_FILE_COMPRESS,
    MPQ_FILE_REPLACEEXISTING,
    MPQ_COMPRESSION_PKWARE,
    MPQ_OPEN_FORCE_MPQ_V1,
    get_lib,
)

MAP_HEADER_SIZE = 512


def build_map_header(name: str, flags: int, max_players: int) -> bytes:
    encoded = name.encode("cp1251", "replace")[:400]
    body = (
        b"HM3W"
        + struct.pack("<I", 0)
        + encoded
        + b"\x00"
        + struct.pack("<ii", flags, max_players)
        + b"\x00" * 8
    )
    return body.ljust(MAP_HEADER_SIZE, b"\x00")[:MAP_HEADER_SIZE]


def pack_folder(
    folder: str | Path,
    out_path: str | Path,
    header: bytes,
    compress: bool = True,
    listfile: bool = True,
    remove_als: bool = False,
) -> dict[str, int]:
    folder = Path(folder)
    out_path = Path(out_path)
    files = sorted(path for path in folder.rglob("*") if path.is_file())
    internal = {"(listfile)", "(attributes)", "(signature)"}
    files = [path for path in files if path.name.lower() not in internal]
    flags = MPQ_FILE_REPLACEEXISTING | (MPQ_FILE_COMPRESS if compress else 0)
    lib = get_lib()
    with tempfile.TemporaryDirectory(prefix="wc3pack-") as temp:
        archive_path = Path(temp) / "packed.mpq"
        handle = lib.create_archive(
            archive_path,
            len(files) + 1,
            MPQ_CREATE_ARCHIVE_V1 | (MPQ_CREATE_LISTFILE if listfile else 0),
        )
        try:
            for path in files:
                name = path.relative_to(folder).as_posix().replace("/", "\\")
                lib.add_file(
                    handle,
                    path,
                    name,
                    flags,
                    MPQ_COMPRESSION_PKWARE if compress else 0,
                    MPQ_COMPRESSION_PKWARE if compress else 0,
                )
        finally:
            lib.close_archive(handle)
        if remove_als:
            edit = lib.open_archive(archive_path, MPQ_OPEN_FORCE_MPQ_V1)
            try:
                for name in ("(listfile)", "(attributes)", "(signature)"):
                    lib.remove_file(edit, name)
                lib.flush_archive(edit)
            finally:
                lib.close_archive(edit)
        payload = archive_path.read_bytes()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(header + payload)
    return {"files": len(files), "size": len(header) + len(payload)}
