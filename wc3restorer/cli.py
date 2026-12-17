"""CLI: просмотр и распаковка карт Warcraft III."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .listfile import default_dictionaries, load_dictionaries, recover
from .mpq import MpqArchive
from .recover.map import restore_map
from .script import decode_jass, export_script
from .xdep import xdep_map


def _prepare_archive(path: Path, dictionary_paths) -> MpqArchive:
    archive = MpqArchive(path)
    paths = [Path(p) for p in dictionary_paths] if dictionary_paths else default_dictionaries()
    names = load_dictionaries(paths)
    recover(archive, names)
    return archive


def cmd_list(args) -> int:
    with _prepare_archive(Path(args.map), args.dictionary) as archive:
        rows = []
        for item in sorted(archive.files, key=lambda f: (f.name is None, f.name or "")):
            rows.append(
                {
                    "block": item.block_index,
                    "name": item.name or f"<без имени {item.block_index}>",
                    "size": item.size,
                    "compressed": item.compressed_size,
                    "encrypted": item.encrypted,
                }
            )
        if args.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
        else:
            print(f"Архив: {archive.path}")
            print(f"Файлов: {len(rows)}, с именами: {sum(1 for r in rows if not r['name'].startswith('<'))}")
            for row in rows:
                mark = "  " if not row["encrypted"] else "E "
                print(f"{mark}{row['block']:5d} {row['size']:10d} {row['name']}")
    return 0


def cmd_extract(args) -> int:
    with _prepare_archive(Path(args.map), args.dictionary) as archive:
        stats = archive.extract_all(Path(args.dest), include_unknown=not args.no_unknown)
        print(
            f"Извлечено: {stats['files']}, без имён: {stats['unknown']}, "
            f"пропущено: {stats['skipped']} -> {args.dest}"
        )
    return 0


def cmd_info(args) -> int:
    with _prepare_archive(Path(args.map), args.dictionary) as archive:
        known = archive.known_names()
        print(f"Путь: {archive.path}")
        print(f"Смещение MPQ: 0x{archive.header_offset:X}")
        print(f"Сектор: {archive.sector_size}")
        print(f"Файлов: {len(archive.files)}")
        print(f"С именами: {len(known)}")
        print(f"Без имён: {len(archive.files) - len(known)}")
    return 0


def _load_names(path: str | None) -> dict[str, str] | None:
    if not path:
        return None
    with open(path, encoding="utf-8") as stream:
        data = json.load(stream)
    if not isinstance(data, dict):
        raise ValueError("словарь имён должен быть объектом JSON")
    return {str(key): str(value) for key, value in data.items()}


def cmd_restore(args) -> int:
    result = restore_map(
        Path(args.map),
        Path(args.out),
        Path(args.data),
        Path(args.workdir) if args.workdir else None,
        args.dictionary,
        script=args.script,
        rename=not args.no_rename,
        split_functions=args.split_functions,
        names=_load_names(args.names),
        fast=args.fast,
        log=(lambda text: None) if args.quiet else print,
    )
    if args.quiet:
        print(f"Готово: {result.output}")
    for note in result.notes:
        print(f"Примечание: {note}")
    return 0


def cmd_xdep(args) -> int:
    result = xdep_map(
        Path(args.map),
        Path(args.out),
        Path(args.workdir) if args.workdir else None,
        args.dictionary,
        scan=not args.no_scan,
        delete_als=not args.keep_als,
        patch_w3i=not args.no_patch_w3i,
        build_imp=not args.no_imp,
        recover_script=not args.no_script,
        inline=not args.no_inline,
        rename_reserved=args.rename_reserved,
        rename_globals=args.rename_globals,
        indent=not args.no_indent,
        build_doo=not args.no_doo,
        dummy_doo=not args.no_dummy_doo,
        listfile=args.listfile,
        fast=args.fast,
        log=(lambda text: None) if args.quiet else print,
    )
    if args.quiet:
        print(f"Готово: {result.output}")
    for note in result.notes:
        print(f"Примечание: {note}")
    return 0


def cmd_split(args) -> int:
    path = Path(args.script)
    text, encoding = decode_jass(path.read_bytes())
    report = export_script(
        text,
        Path(args.out),
        rename=not args.no_rename,
        names=_load_names(args.names),
    )
    print(
        f"Функций: {report.functions}, глобальных переменных: {report.globals}, "
        f"кодировка: {encoding} -> {args.out}"
    )
    if report.unknown:
        print(f"Неизвестных ExecuteFunc: {len(report.unknown)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="wc3restorer", description="Разбор карт Warcraft III (MPQ v1)")
    sub = parser.add_subparsers(dest="command", required=True)

    for name, func, help_text in (
        ("list", cmd_list, "показать файлы карты"),
        ("extract", cmd_extract, "распаковать карту в папку"),
        ("info", cmd_info, "краткая информация об архиве"),
    ):
        sub_parser = sub.add_parser(name, help=help_text)
        sub_parser.add_argument("map", help="файл карты .w3x/.w3m")
        sub_parser.add_argument("dest", nargs="?", default="extracted", help="папка для распаковки")
        sub_parser.add_argument("--dictionary", action="append", help="свой список имён (можно несколько)")
        sub_parser.add_argument("--json", action="store_true", help="вывод в JSON")
        sub_parser.add_argument("--no-unknown", action="store_true", help="не извлекать файлы без имён")
        sub_parser.set_defaults(func=func)

    restore = sub.add_parser("restore", help="восстановить карту и собрать заново")
    restore.add_argument("map", help="файл карты .w3x/.w3m")
    restore.add_argument("out", help="куда записать восстановленную карту")
    restore.add_argument("--data", required=True, help="папка с SLK-данными игры")
    restore.add_argument("--workdir", help="папка для распакованных файлов")
    restore.add_argument("--dictionary", action="append", help="свой список имён (можно несколько)")
    restore.add_argument("--script", action="store_true", help="разобрать war3map.j и пересобрать war3map.wtg/wct")
    restore.add_argument("--no-rename", action="store_true", help="не переименовывать функции и переменные")
    restore.add_argument("--split-functions", action="store_true", help="каждая функция: отдельный script-триггер")
    restore.add_argument("--names", help="JSON-словарь имён: старом_имени -> новое")
    restore.add_argument("--fast", action="store_true", help="ускоренный разбор SLK")
    restore.add_argument("--quiet", action="store_true", help="печатать только итог")
    restore.set_defaults(func=cmd_restore)

    xdep = sub.add_parser("xdep", help="восстановить карту по схеме X-deprotect")
    xdep.add_argument("map", help="файл карты .w3x/.w3m")
    xdep.add_argument("out", help="куда записать восстановленную карту")
    xdep.add_argument("--workdir", help="папка для распакованных файлов")
    xdep.add_argument("--dictionary", action="append", help="свой список имён (можно несколько)")
    xdep.add_argument("--no-scan", action="store_true", help="не сканировать содержимое для имён")
    xdep.add_argument("--keep-als", action="store_true", help="не убирать (attributes)/(listfile)/(signature)")
    xdep.add_argument("--no-patch-w3i", action="store_true", help="не править последний 0xFF в w3i")
    xdep.add_argument("--no-imp", action="store_true", help="не пересобирать war3map.imp")
    xdep.add_argument("--no-script", action="store_true", help="не пересобирать wtg/wct")
    xdep.add_argument("--no-inline", action="store_true", help="не встраивать функции")
    xdep.add_argument("--rename-reserved", action="store_true", help="переименовать reserved-функции")
    xdep.add_argument("--rename-globals", action="store_true", help="переименовать глобалы в typeNN")
    xdep.add_argument("--no-indent", action="store_true", help="не добавлять отступы в WCT")
    xdep.add_argument("--no-doo", action="store_true", help="не пересобирать war3mapUnits.doo")
    xdep.add_argument("--no-dummy-doo", action="store_true", help="не писать пустой doo без стартовых позиций")
    xdep.add_argument("--listfile", action="store_true", help="оставить (listfile) в архиве")
    xdep.add_argument("--fast", action="store_true", help="ускоренный режим обработки скрипта")
    xdep.add_argument("--quiet", action="store_true", help="печатать только итог")
    xdep.set_defaults(func=cmd_xdep)

    split = sub.add_parser("split", help="разложить war3map.j на шапку, globals и функции")
    split.add_argument("script", help="файл war3map.j")
    split.add_argument("out", help="папка для результата")
    split.add_argument("--no-rename", action="store_true", help="не переименовывать идентификаторы")
    split.add_argument("--names", help="JSON-словарь имён: старом_имени -> новое")
    split.set_defaults(func=cmd_split)
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:  # noqa: BLE001 - CLI должен показать причину
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
