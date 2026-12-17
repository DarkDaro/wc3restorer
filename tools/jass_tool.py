#!/usr/bin/env python3
"""Помощник по war3map.j: разбор, словарь, триггеры и проверка форматов."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from wc3restorer.script import (  # noqa: E402
    build_script_files,
    decode_jass,
    export_script,
    parse_script,
    parse_wct,
)
from wc3restorer.script.jass import _strip_comments  # noqa: E402

_FUNC_START_VERIFY = re.compile(
    r"^\s*(?:(?:private|public|static|constant)\s+)*function\s+[A-Za-z_]\w*\s+takes\b"
)


class Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def u32(self) -> int:
        value = int.from_bytes(self.data[self.pos : self.pos + 4], "little")
        self.pos += 4
        return value

    def cstr(self) -> str:
        end = self.data.index(b"\0", self.pos)
        text = self.data[self.pos : end].decode("utf-8", "replace")
        self.pos = end + 1
        return text

    def rest(self) -> int:
        return len(self.data) - self.pos


def read_wtg(data: bytes) -> dict:
    reader = Reader(data)
    magic = data[:4].decode("ascii", "replace")
    reader.pos = 4
    version = reader.u32()
    categories = []
    for _ in range(reader.u32()):
        category_id = reader.u32()
        name = reader.cstr()
        is_comment = reader.u32() if version == 7 else 0
        categories.append({"id": category_id, "name": name, "comment": is_comment})
    reader.u32()
    variables = []
    for _ in range(reader.u32()):
        name = reader.cstr()
        type_name = reader.cstr()
        reader.u32()
        is_array = reader.u32()
        array_size = reader.u32() if version == 7 else 0
        reader.u32()
        reader.cstr()
        variables.append(
            {"name": name, "type": type_name, "array": is_array, "array_size": array_size}
        )
    triggers = []
    for _ in range(reader.u32()):
        name = reader.cstr()
        description = reader.cstr()
        flags = [reader.u32() for _ in range(5)]
        parent = reader.u32()
        ecas = reader.u32()
        triggers.append(
            {
                "name": name,
                "description": description,
                "enabled": flags[1],
                "script": flags[2],
                "initially_on": flags[3],
                "run_on_init": flags[4],
                "parent": parent,
                "ecas": ecas,
            }
        )
        if ecas:
            triggers[-1]["note"] = "ECA не разбираются"
            break
    return {
        "magic": magic,
        "version": version,
        "categories": categories,
        "variables": variables,
        "triggers": triggers,
        "rest": reader.rest(),
    }


def cmd_split(args) -> int:
    path = Path(args.script)
    text, encoding = decode_jass(path.read_bytes())
    names = None
    if args.names:
        names = json.loads(Path(args.names).read_text(encoding="utf-8"))
    report = export_script(text, Path(args.out), rename=not args.no_rename, names=names)
    print(f"функций {report.functions}, глобальных {report.globals}, кодировка {encoding}")
    print(f"результат: {args.out}")
    if report.unknown:
        print(f"неизвестных ExecuteFunc: {len(report.unknown)}")
    return 0


def cmd_triggers(args) -> int:
    folder = Path(args.folder)
    names = None
    if args.names:
        names = json.loads(Path(args.names).read_text(encoding="utf-8"))
    report = build_script_files(
        folder,
        rename=not args.no_rename,
        split_functions=args.split,
        names=names,
    )
    if report is None:
        print(f"в {folder} нет war3map.j", file=sys.stderr)
        return 1
    print(
        f"функций {report.functions}, глобальных {report.globals}, "
        f"блоков {report.blocks}, кодировка {report.encoding}"
    )
    print(f"записано: {folder / 'war3map.wtg'}, {folder / 'war3map.wct'}")
    return 0


def cmd_dump(args) -> int:
    path = Path(args.path)
    files = [path] if path.is_file() else [path / "war3map.wct", path / "war3map.wtg"]
    for file in files:
        if not file.exists():
            continue
        data = file.read_bytes()
        print(f"=== {file.name} ({len(data)} байт)")
        if file.suffix.lower() == ".wct":
            comment, common, blocks = parse_wct(data)
            print(f"версия 1, комментарий {len(comment)} символов, общий блок {len(common)}")
            for index, block in enumerate(blocks):
                head = block.strip().splitlines()[:1]
                print(f"  блок {index}: {len(block)} байт {head}")
        else:
            info = read_wtg(data)
            print(f"версия {info['version']}, остаток {info['rest']} байт")
            print(f"категории: {[item['name'] for item in info['categories']]}")
            print(f"переменные: {len(info['variables'])}")
            for trigger in info["triggers"]:
                print(
                    f"  триггер {trigger['name']!r}: script={trigger['script']}, "
                    f"enabled={trigger['enabled']}, ecas={trigger['ecas']}"
                )
    return 0


def cmd_find(args) -> int:
    text, encoding = decode_jass(Path(args.script).read_bytes())
    script = parse_script(text)
    query = args.query.lower()
    found = 0
    if args.kind in ("all", "function"):
        for function in script.functions:
            if query in function.name.lower() or query in function.text.lower():
                head = next(
                    (line.strip() for line in function.text.splitlines() if "function " in line),
                    "",
                )
                print(f"[функция] {function.name}  локалов={len(function.locals)}  {head}")
                found += 1
    if args.kind in ("all", "global"):
        for variable in script.globals:
            if query in variable.name.lower():
                print(
                    f"[глобал] {variable.name}  {variable.type}"
                    f"{' array' if variable.is_array else ''}"
                )
                found += 1
    if not found:
        print("не найдено")
    return 0


def cmd_stats(args) -> int:
    text, encoding = decode_jass(Path(args.script).read_bytes())
    script = parse_script(text)
    types = Counter(variable.type for variable in script.globals)
    print(f"кодировка: {encoding}")
    print(f"vJASS: {'да' if script.is_vjass else 'нет'}")
    print(f"функций: {len(script.functions)}")
    print(f"глобальных переменных: {len(script.globals)}")
    print(f"типы глобалов: {', '.join(f'{k} {v}' for k, v in types.most_common(8))}")
    heavy = sorted(script.functions, key=lambda item: len(item.locals), reverse=True)[:5]
    for function in heavy:
        print(f"  {function.name}: локалов {len(function.locals)}")
    return 0


_FUNC_DECL = re.compile(
    r"^\s*(?:(?:private|public|static)\s+)*function\s+([A-Za-z_]\w*)\s+takes\b",
    re.M,
)


def _count_endfunctions(text: str) -> int:
    total = 0
    depth = 0
    in_block = False
    for line in text.splitlines():
        code, in_block = _strip_comments(line, in_block)
        stripped = code.strip()
        if _FUNC_START_VERIFY.match(stripped):
            depth += 1
        elif stripped.startswith("endfunction") and depth > 0:
            depth -= 1
            total += 1
    return total


def cmd_verify(args) -> int:
    text, encoding = decode_jass(Path(args.script).read_bytes())
    original = parse_script(text)
    wct = Path(args.folder) / "war3map.wct"
    if not wct.exists():
        print(f"нет {wct}")
        return 1
    _, _, blocks = parse_wct(wct.read_bytes())
    combined = "\n".join(blocks)
    out = parse_script(combined)

    if args.xdep:
        wtg_path = Path(args.folder) / "war3map.wtg"
        if not wtg_path.exists():
            print(f"нет {wtg_path}")
            return 1
        info = read_wtg(wtg_path.read_bytes())
        names = [function.name for function in out.functions]
        errors: list[str] = []
        if out.globals:
            errors.append(f"в WCT Xdep не должно быть globals: {len(out.globals)}")
        if len(info["variables"]) != len(original.globals):
            errors.append(
                f"переменных WTG {len(info['variables'])} != глобалов {len(original.globals)}"
            )
        if not any(re.fullmatch(r"main\d+", name) for name in names):
            errors.append("нет mainN")
        if "InitTrig_init" not in names:
            errors.append("нет InitTrig_init")
        if "config" in names:
            errors.append("config не удалён")
        print(f"оригинал: функций {len(original.functions)}, глобалов {len(original.globals)}")
        print(f"WCT Xdep: функций {len(names)}, блоков {len(blocks)}")
        print(f"WTG Xdep: переменных {len(info['variables'])}")
        print(f"кодировка: {encoding}")
        if errors:
            print("ошибки:")
            for error in errors:
                print("  " + error)
            return 1
        print("ok")
        return 0
    if len(out.functions) != len(original.functions):
        errors.append(f"функций: {len(out.functions)} != {len(original.functions)}")
    if len(out.globals) != len(original.globals):
        errors.append(f"глобалов: {len(out.globals)} != {len(original.globals)}")
    ends = _count_endfunctions(combined)
    if ends != len(out.functions):
        errors.append(f"endfunction: {ends} != function: {len(out.functions)}")

    names = Counter(function.name for function in out.functions)
    if original.is_vjass:
        print("vJASS: дубли имён в исходнике не считаются ошибкой")
    else:
        duplicates = [name for name, count in names.items() if count > 1]
        if duplicates:
            errors.append(f"дубли имён: {', '.join(duplicates[:5])}")

    if args.same_names:
        expected = Counter(function.name for function in original.functions)
        if expected != names:
            missing = expected - names
            extra = names - expected
            if missing:
                errors.append(f"потеряны: {', '.join(list(missing)[:5])}")
            if extra:
                errors.append(f"лишние: {', '.join(list(extra)[:5])}")

    print(f"оригинал: функций {len(original.functions)}, глобалов {len(original.globals)}")
    print(f"WCT:      функций {len(out.functions)}, глобалов {len(out.globals)}, блоков {len(blocks)}")
    print(f"кодировка: {encoding}")
    if errors:
        print("ошибки:")
        for error in errors:
            print("  " + error)
        return 1
    print("ok")
    return 0


def _strip_annotations(text: str) -> str:
    lines: list[str] = []
    skip = False
    for line in text.replace("\r\n", "\n").split("\n"):
        stripped = line.strip()
        if stripped == "//Original name:":
            skip = True
            continue
        if skip and stripped.startswith("//    "):
            skip = False
            continue
        skip = False
        if stripped:
            lines.append(line.rstrip())
    return "\n".join(lines)


def cmd_rebuild(args) -> int:
    folder = Path(args.folder)
    _, _, blocks = parse_wct((folder / "war3map.wct").read_bytes())
    text = "\n".join(block.replace("\x00", "") for block in blocks)
    Path(args.out).write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"блоков {len(blocks)}, {len(text)} символов -> {args.out}")
    return 0


def cmd_diff(args) -> int:
    left_text, _ = decode_jass(Path(args.left).read_bytes())
    right_text, _ = decode_jass(Path(args.right).read_bytes())
    left = parse_script(left_text)
    right = parse_script(right_text)
    print(f"функций: {len(left.functions)} vs {len(right.functions)}")
    print(f"глобалов: {len(left.globals)} vs {len(right.globals)}")

    if len(left.functions) != len(right.functions):
        names_left = Counter(function.name for function in left.functions)
        names_right = Counter(function.name for function in right.functions)
        missing = names_left - names_right
        extra = names_right - names_left
        if missing:
            print("потеряны:", ", ".join(list(missing)[:10]))
        if extra:
            print("лишние:", ", ".join(list(extra)[:10]))
        return 1

    changed = [
        (a.name, b.name)
        for a, b in zip(left.functions, right.functions)
        if _strip_annotations(a.text) != _strip_annotations(b.text)
    ]
    print(f"изменено функций: {len(changed)}")
    for old, new in changed[: args.limit]:
        print("  " + (old if old == new else f"{old} -> {new}"))
    if len(changed) > args.limit:
        print(f"  ... ещё {len(changed) - args.limit}")
    return 0 if not changed else 1


def cmd_check(args) -> int:
    folder = Path(args.folder)
    wct = folder / "war3map.wct"
    wtg = folder / "war3map.wtg"
    errors = []
    if not wct.exists():
        errors.append("нет war3map.wct")
    if not wtg.exists():
        errors.append("нет war3map.wtg")
    if errors:
        print("\n".join(errors))
        return 1
    _, _, blocks = parse_wct(wct.read_bytes())
    info = read_wtg(wtg.read_bytes())
    triggers = len(info["triggers"])
    print(f"WCT: блоков {len(blocks)}")
    print(f"WTG: категорий {len(info['categories'])}, триггеров {triggers}")
    if len(blocks) != triggers:
        errors.append(f"блоков WCT {len(blocks)} != триггеров WTG {triggers}")
    if info["rest"]:
        errors.append(f"WTG: не разобрано {info['rest']} байт")
    if blocks and "globals" not in blocks[0] and not any("globals" in block for block in blocks):
        if not args.xdep or not info["variables"]:
            errors.append("в блоках нет globals")
    if not (folder / "war3map.j").exists():
        errors.append("нет war3map.j")
    if errors:
        print("ошибки:")
        for error in errors:
            print("  " + error)
        return 1
    print("ok")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jass_tool", description="Помощник по war3map.j")
    sub = parser.add_subparsers(dest="command", required=True)

    split = sub.add_parser("split", help="разложить на шапку, globals и функции")
    split.add_argument("script", help="файл war3map.j")
    split.add_argument("out", help="папка результата")
    split.add_argument("--no-rename", action="store_true")
    split.add_argument("--names", help="JSON-словарь имён")
    split.set_defaults(func=cmd_split)

    triggers = sub.add_parser("triggers", help="собрать war3map.wtg/wct в папке с war3map.j")
    triggers.add_argument("folder", help="папка с war3map.j")
    triggers.add_argument("--split", action="store_true", help="каждая функция отдельным триггером")
    triggers.add_argument("--no-rename", action="store_true")
    triggers.add_argument("--names", help="JSON-словарь имён")
    triggers.set_defaults(func=cmd_triggers)

    dump = sub.add_parser("dump", help="показать структуру wct/wtg")
    dump.add_argument("path", help="файл .wct/.wtg или папка карты")
    dump.set_defaults(func=cmd_dump)

    find = sub.add_parser("find", help="поиск по функциям и глобалам")
    find.add_argument("script", help="файл war3map.j")
    find.add_argument("query", help="строка поиска")
    find.add_argument("--kind", choices=("all", "function", "global"), default="all")
    find.set_defaults(func=cmd_find)

    stats = sub.add_parser("stats", help="сводка по скрипту")
    stats.add_argument("script", help="файл war3map.j")
    stats.set_defaults(func=cmd_stats)

    check = sub.add_parser("check", help="проверить пару wct/wtg")
    check.add_argument("folder", help="папка с war3map.wct, war3map.wtg, war3map.j")
    check.add_argument("--xdep", action="store_true", help="схема Xdep: глобалы в WTG, WCT без globals")
    check.set_defaults(func=cmd_check)

    verify = sub.add_parser("verify", help="сверить war3map.j и собранный war3map.wct")
    verify.add_argument("script", help="исходный файл war3map.j")
    verify.add_argument("folder", help="папка с war3map.wct")
    verify.add_argument(
        "--same-names",
        action="store_true",
        help="требовать совпадения имён (режим --no-rename)",
    )
    verify.add_argument("--xdep", action="store_true", help="схема Xdep: глобалы в WTG, WCT без globals")
    verify.set_defaults(func=cmd_verify)

    rebuild = sub.add_parser("rebuild", help="собрать war3map.j обратно из war3map.wct")
    rebuild.add_argument("folder", help="папка с war3map.wct")
    rebuild.add_argument("out", help="куда записать war3map.j")
    rebuild.set_defaults(func=cmd_rebuild)

    diff = sub.add_parser("diff", help="сравнить два war3map.j по функциям")
    diff.add_argument("left", help="первый war3map.j")
    diff.add_argument("right", help="второй war3map.j")
    diff.add_argument("--limit", type=int, default=20, help="сколько изменений печатать")
    diff.set_defaults(func=cmd_diff)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:  # noqa: BLE001 - инструмент должен показать причину
        print(f"ошибка: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
