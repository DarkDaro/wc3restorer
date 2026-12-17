"""ctypes-обёртка над StormLib x64.

Сборка StormLib из официального релиза использует TCHAR = wchar_t,
поэтому все строковые параметры передаются как c_wchar_p.
"""

from __future__ import annotations

import ctypes as C
import os
import struct
from pathlib import Path

MAX_PATH = 260

MPQ_OPEN_READ_ONLY = 0x00000100
MPQ_OPEN_FORCE_MPQ_V1 = 0x00080000
MPQ_OPEN_NO_LISTFILE = 0x00010000
MPQ_OPEN_NO_ATTRIBUTES = 0x00020000
MPQ_OPEN_NO_HEADER_SEARCH = 0x00040000

MPQ_CREATE_ARCHIVE_V1 = 0x00000000
MPQ_CREATE_LISTFILE = 0x00100000
MPQ_CREATE_ATTRIBUTES = 0x00200000

MPQ_FILE_IMPLODE = 0x00000100
MPQ_FILE_COMPRESS = 0x00000200
MPQ_FILE_ENCRYPTED = 0x00010000
MPQ_FILE_FIX_KEY = 0x00020000
MPQ_FILE_PATCH_FILE = 0x00100000
MPQ_FILE_SINGLE_UNIT = 0x01000000
MPQ_FILE_DELETE_MARKER = 0x02000000
MPQ_FILE_SECTOR_CRC = 0x04000000
MPQ_FILE_EXISTS = 0x80000000
MPQ_FILE_REPLACEEXISTING = 0x80000000

MPQ_COMPRESSION_HUFFMANN = 0x01
MPQ_COMPRESSION_ZLIB = 0x02
MPQ_COMPRESSION_PKWARE = 0x08
MPQ_COMPRESSION_BZIP2 = 0x10
MPQ_COMPRESSION_ADPCM_MONO = 0x40
MPQ_COMPRESSION_ADPCM_STEREO = 0x80

# Классы SFileGetFileInfo
INFO_HEADER_OFFSET = 5
INFO_HEADER_SIZE = 6
INFO_HASH_TABLE_SIZE = 18
INFO_HASH_TABLE = 19
INFO_BLOCK_TABLE_SIZE = 22
INFO_BLOCK_TABLE = 23
INFO_ARCHIVE_SIZE = 32
INFO_MAX_FILE_COUNT = 33
INFO_SECTOR_SIZE = 35
INFO_NUMBER_OF_FILES = 36
INFO_FLAGS = 39

INFO_FILE_INDEX = 45
INFO_FILE_SIZE = 48
INFO_COMPRESSED_SIZE = 49
INFO_FILE_FLAGS = 50
INFO_LOCALE = 46


class StormError(RuntimeError):
    pass


def _name_bytes(name: str) -> bytes:
    """Внутренние имена StormLib принимает как ANSI (char*), а не TCHAR."""
    try:
        return name.encode("mbcs")
    except UnicodeEncodeError:
        return name.encode("utf-8", "replace")


class FindData(C.Structure):
    _fields_ = [
        ("cFileName", C.c_char * MAX_PATH),
        ("szPlainName", C.c_char_p),
        ("dwHashIndex", C.c_uint32),
        ("dwBlockIndex", C.c_uint32),
        ("dwFileSize", C.c_uint32),
        ("dwFileFlags", C.c_uint32),
        ("dwCompSize", C.c_uint32),
        ("dwFileTimeLo", C.c_uint32),
        ("dwFileTimeHi", C.c_uint32),
        ("lcLocale", C.c_uint32),
    ]


def _find_dll() -> Path:
    env = os.environ.get("WC3RESTORER_STORMLIB")
    if env:
        return Path(env)
    here = Path(__file__).resolve().parent
    candidates = [
        here.parent / "_vendor" / "StormLib.dll",
        here / "StormLib.dll",
        here.parent / "StormLib.dll",
    ]
    for path in candidates:
        if path.exists():
            return path
    raise StormError("StormLib.dll не найден (положите его в _vendor или задайте WC3RESTORER_STORMLIB)")


class StormLib:
    def __init__(self, dll_path: Path | None = None) -> None:
        self.path = Path(dll_path) if dll_path else _find_dll()
        self.lib = C.WinDLL(str(self.path))
        self._bind()

    def _bind(self) -> None:
        lib = self.lib
        lib.SFileOpenArchive.argtypes = [C.c_wchar_p, C.c_uint32, C.c_uint32, C.POINTER(C.c_void_p)]
        lib.SFileOpenArchive.restype = C.c_bool
        lib.SFileCloseArchive.argtypes = [C.c_void_p]
        lib.SFileCloseArchive.restype = C.c_bool
        lib.SFileCreateArchive.argtypes = [C.c_wchar_p, C.c_uint32, C.c_uint32, C.POINTER(C.c_void_p)]
        lib.SFileCreateArchive.restype = C.c_bool
        lib.SFileFlushArchive.argtypes = [C.c_void_p]
        lib.SFileFlushArchive.restype = C.c_bool
        lib.SFileHasFile.argtypes = [C.c_void_p, C.c_char_p]
        lib.SFileHasFile.restype = C.c_bool
        lib.SFileOpenFileEx.argtypes = [C.c_void_p, C.c_char_p, C.c_uint32, C.POINTER(C.c_void_p)]
        lib.SFileOpenFileEx.restype = C.c_bool
        lib.SFileGetFileSize.argtypes = [C.c_void_p, C.POINTER(C.c_uint32)]
        lib.SFileGetFileSize.restype = C.c_uint32
        lib.SFileReadFile.argtypes = [C.c_void_p, C.c_void_p, C.c_uint32, C.POINTER(C.c_uint32), C.c_void_p]
        lib.SFileReadFile.restype = C.c_bool
        lib.SFileCloseFile.argtypes = [C.c_void_p]
        lib.SFileCloseFile.restype = C.c_bool
        lib.SFileGetFileInfo.argtypes = [C.c_void_p, C.c_int, C.c_void_p, C.c_uint32, C.POINTER(C.c_uint32)]
        lib.SFileGetFileInfo.restype = C.c_bool
        lib.SFileAddFileEx.argtypes = [C.c_void_p, C.c_wchar_p, C.c_char_p, C.c_uint32, C.c_uint32, C.c_uint32]
        lib.SFileAddFileEx.restype = C.c_bool
        lib.SFileRemoveFile.argtypes = [C.c_void_p, C.c_char_p, C.c_uint32]
        lib.SFileRemoveFile.restype = C.c_bool
        lib.SFileFindFirstFile.argtypes = [C.c_void_p, C.c_char_p, C.POINTER(FindData), C.c_wchar_p, C.POINTER(C.c_void_p)]
        lib.SFileFindFirstFile.restype = C.c_bool
        lib.SFileFindNextFile.argtypes = [C.c_void_p, C.POINTER(FindData)]
        lib.SFileFindNextFile.restype = C.c_bool
        lib.SFileFindClose.argtypes = [C.c_void_p]
        lib.SFileFindClose.restype = C.c_bool
        lib.SFileSetDataCompression.argtypes = [C.c_uint32]
        lib.SFileSetDataCompression.restype = C.c_bool

    # --- архивы ---

    def open_archive(self, path: str | Path, flags: int = MPQ_OPEN_FORCE_MPQ_V1) -> int:
        handle = C.c_void_p()
        if not self.lib.SFileOpenArchive(str(path), 0, flags, C.byref(handle)):
            raise StormError(f"не удалось открыть архив: {path}")
        return handle.value

    def close_archive(self, handle: int) -> None:
        self.lib.SFileCloseArchive(C.c_void_p(handle))

    def create_archive(self, path: str | Path, max_files: int, flags: int = MPQ_CREATE_ARCHIVE_V1) -> int:
        handle = C.c_void_p()
        if not self.lib.SFileCreateArchive(str(path), flags, max_files, C.byref(handle)):
            raise StormError(f"не удалось создать архив: {path}")
        return handle.value

    def flush_archive(self, handle: int) -> None:
        self.lib.SFileFlushArchive(C.c_void_p(handle))

    def has_file(self, handle: int, name: str) -> bool:
        return bool(self.lib.SFileHasFile(C.c_void_p(handle), _name_bytes(name)))

    def remove_file(self, handle: int, name: str) -> bool:
        return bool(self.lib.SFileRemoveFile(C.c_void_p(handle), _name_bytes(name), 0))

    # --- файлы ---

    def open_file(self, handle: int, name: str) -> int | None:
        file_handle = C.c_void_p()
        if not self.lib.SFileOpenFileEx(C.c_void_p(handle), _name_bytes(name), 0, C.byref(file_handle)):
            return None
        return file_handle.value

    def close_file(self, file_handle: int) -> None:
        self.lib.SFileCloseFile(C.c_void_p(file_handle))

    def file_size(self, file_handle: int) -> int:
        high = C.c_uint32()
        low = self.lib.SFileGetFileSize(C.c_void_p(file_handle), C.byref(high))
        return (high.value << 32) | low

    def read_file(self, file_handle: int, size: int | None = None) -> bytes:
        if size is None:
            size = self.file_size(file_handle)
        result = bytearray()
        remaining = size
        while remaining > 0:
            chunk = min(remaining, 1 << 20)
            buffer = C.create_string_buffer(chunk)
            read = C.c_uint32()
            if not self.lib.SFileReadFile(C.c_void_p(file_handle), buffer, chunk, C.byref(read), None):
                break
            if read.value == 0:
                break
            result += buffer.raw[: read.value]
            remaining -= read.value
        return bytes(result)

    def read_named(self, handle: int, name: str) -> bytes | None:
        file_handle = self.open_file(handle, name)
        if file_handle is None:
            return None
        try:
            return self.read_file(file_handle)
        finally:
            self.close_file(file_handle)

    def add_file(
        self,
        handle: int,
        disk_path: str | Path,
        archive_name: str,
        flags: int = MPQ_FILE_COMPRESS | MPQ_FILE_EXISTS,
        compression: int = MPQ_COMPRESSION_ZLIB,
        compression_next: int | None = None,
    ) -> None:
        name = _name_bytes(archive_name)
        if compression_next is None:
            compression_next = compression
        ok = self.lib.SFileAddFileEx(C.c_void_p(handle), str(disk_path), name, flags, compression, compression_next)
        if not ok:
            raise StormError(f"не удалось добавить файл в архив: {archive_name}")

    # --- информация ---

    def get_info(self, handle: int, info_class: int, size: int = 0) -> bytes:
        need = C.c_uint32()
        if size <= 0:
            self.lib.SFileGetFileInfo(C.c_void_p(handle), info_class, None, 0, C.byref(need))
            size = need.value or 4
        buffer = C.create_string_buffer(size)
        if not self.lib.SFileGetFileInfo(C.c_void_p(handle), info_class, buffer, size, C.byref(need)):
            raise StormError(f"SFileGetFileInfo({info_class}) не удался")
        return buffer.raw[: need.value]

    def get_uint(self, handle: int, info_class: int) -> int:
        return struct.unpack("<I", self.get_info(handle, info_class, 4))[0]

    def get_u64(self, handle: int, info_class: int) -> int:
        return struct.unpack("<Q", self.get_info(handle, info_class, 8))[0]

    def hash_table(self, handle: int) -> list[tuple[int, int, int, int, int]]:
        count = self.get_uint(handle, INFO_HASH_TABLE_SIZE)
        raw = self.get_info(handle, INFO_HASH_TABLE, count * 16)
        return [struct.unpack_from("<IIHHI", raw, i * 16) for i in range(count)]

    def block_table(self, handle: int) -> list[tuple[int, int, int, int]]:
        count = self.get_uint(handle, INFO_BLOCK_TABLE_SIZE)
        raw = self.get_info(handle, INFO_BLOCK_TABLE, count * 16)
        return [struct.unpack_from("<IIII", raw, i * 16) for i in range(count)]

    # --- перебор ---

    def find_first(self, handle: int, mask: str = "*") -> tuple[int, list[str]]:
        data = FindData()
        find_handle = C.c_void_p()
        names: list[str] = []
        if not self.lib.SFileFindFirstFile(C.c_void_p(handle), _name_bytes(mask), C.byref(data), None, C.byref(find_handle)):
            return 0, names
        while True:
            names.append(data.cFileName.decode("cp1251", "replace"))
            if not self.lib.SFileFindNextFile(find_handle, C.byref(data)):
                break
        self.lib.SFileFindClose(find_handle)
        return len(names), names


_lib: StormLib | None = None


def get_lib() -> StormLib:
    global _lib
    if _lib is None:
        _lib = StormLib()
    return _lib
