"""Генерация manifest.sha256 для проверки целостности приложения."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST_NAME = "manifest.sha256"

EXCLUDE_DIRS = {
    ".git",
    ".idea",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "archive",
    "build",
    "dist",
    "docs",
    "env",
    "logs",
    "output",
    "venv",
    "work",
}
EXCLUDE_SUFFIXES = {
    ".bak",
    ".failed",
    ".lnk",
    ".log",
    ".pyc",
    ".pyo",
    ".tmp",
    ".w3m",
    ".w3x",
    ".zip",
}


def is_included(relative: Path) -> bool:
    if relative.name == MANIFEST_NAME:
        return False
    if relative.name.startswith("wc3toolkit_config.json"):
        return False
    if any(part in EXCLUDE_DIRS for part in relative.parts[:-1]):
        return False
    if relative.suffix.lower() in EXCLUDE_SUFFIXES:
        return False
    return True


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_manifest(root: Path) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if not is_included(relative):
            continue
        rows.append((relative.as_posix(), file_sha256(path)))
    return rows


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    root = ROOT
    if "--root" in argv:
        index = argv.index("--root")
        if index + 1 >= len(argv):
            print("Ошибка: после --root нужен путь", file=sys.stderr)
            return 2
        root = Path(argv[index + 1]).resolve()
    rows = build_manifest(root)
    target = root / MANIFEST_NAME
    text = "".join(f"{digest}  {name}\n" for name, digest in rows)
    target.write_text(text, encoding="utf-8", newline="\n")
    print(f"manifest.sha256: {len(rows)} файлов -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
