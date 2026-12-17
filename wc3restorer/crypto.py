"""Хеширование имён MPQ (нужно для восстановления списка файлов)."""

CRYPT_TABLE: list[int] = []


def _build_table() -> None:
    seed = 0x00100001
    table = [0] * 0x500
    for index1 in range(0x100):
        index2 = index1
        for _ in range(5):
            seed = (seed * 125 + 3) % 0x2AAAAB
            temp1 = (seed & 0xFFFF) << 0x10
            seed = (seed * 125 + 3) % 0x2AAAAB
            temp2 = seed & 0xFFFF
            table[index2] = (temp1 | temp2) & 0xFFFFFFFF
            index2 += 0x100
    CRYPT_TABLE.extend(table)


_build_table()

HASH_TABLE_OFFSET = 0
HASH_NAME_A = 1
HASH_NAME_B = 2
HASH_FILE_KEY = 3

_UPPER = {c: c - 32 for c in range(ord("a"), ord("z") + 1)}


def normalize_name(name: str) -> str:
    """Имя приводится к виду, в котором его хеширует StormLib."""
    out = []
    for ch in name:
        if ch == "/":
            out.append("\\")
        else:
            out.append(chr(_UPPER.get(ord(ch), ord(ch))))
    return "".join(out)


def hash_string(name: str, hash_type: int) -> int:
    data = normalize_name(name).encode("utf-8", "surrogatepass")
    seed1 = 0x7FED7FED
    seed2 = 0xEEEEEEEE
    table = CRYPT_TABLE
    for byte in data:
        seed1 = table[(hash_type << 8) + byte] ^ ((seed1 + seed2) & 0xFFFFFFFF)
        seed2 = (byte + seed1 + seed2 + (seed2 << 5) + 3) & 0xFFFFFFFF
    return seed1 & 0xFFFFFFFF


def name_hashes(name: str) -> tuple[int, int]:
    return hash_string(name, HASH_NAME_A), hash_string(name, HASH_NAME_B)
