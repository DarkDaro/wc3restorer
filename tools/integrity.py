"""Проверка целостности Warcraft III Toolkit по manifest.sha256."""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST_NAME = "manifest.sha256"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_manifest(path: Path) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for number, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "  " not in line:
            raise ValueError(f"строка {number}: ожидается '<sha256>  <путь>'")
        digest, relative = line.split("  ", 1)
        if len(digest) != 64 or any(ch not in "0123456789abcdefABCDEF" for ch in digest):
            raise ValueError(f"строка {number}: некорректный SHA-256")
        rows.append((relative, digest.lower()))
    return rows


def verify(root: Path, manifest: Path | None = None) -> dict[str, list[str]]:
    manifest = manifest or root / MANIFEST_NAME
    if not manifest.is_file():
        raise FileNotFoundError(f"не найден {manifest}")
    rows = parse_manifest(manifest)
    if not rows:
        raise ValueError("manifest пуст")
    resolved_root = root.resolve()
    missing: list[str] = []
    mismatched: list[str] = []
    checked = 0
    for relative, expected in rows:
        target = (resolved_root / relative).resolve()
        try:
            target.relative_to(resolved_root)
        except ValueError:
            mismatched.append(f"{relative} (путь вне папки приложения)")
            continue
        if not target.is_file():
            missing.append(relative)
            continue
        checked += 1
        actual = file_sha256(target)
        if actual != expected:
            mismatched.append(f"{relative}\n    ожидалось: {expected}\n    получено:  {actual}")
    return {"checked": [str(checked)], "missing": missing, "mismatched": mismatched}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Проверка целостности Warcraft III Toolkit")
    parser.add_argument("--root", default=str(ROOT), help="папка приложения")
    parser.add_argument("--manifest", help="путь к manifest.sha256")
    parser.add_argument("--quiet", action="store_true", help="только итог")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    manifest = Path(args.manifest).resolve() if args.manifest else None
    try:
        result = verify(root, manifest)
    except Exception as error:
        print(f"Ошибка проверки: {error}", file=sys.stderr)
        return 2

    checked = int(result["checked"][0])
    missing = result["missing"]
    mismatched = result["mismatched"]
    if missing or mismatched:
        print(f"Проверка не пройдена: проверено {checked} файлов.")
        if missing:
            print(f"Отсутствуют файлы ({len(missing)}):")
            for item in missing:
                print(f"  - {item}")
        if mismatched:
            print(f"Не совпали хеши ({len(mismatched)}):")
            for item in mismatched:
                print(f"  - {item}")
        return 1
    if not args.quiet:
        print(f"Проверка пройдена: {checked} файлов соответствуют manifest.sha256.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
