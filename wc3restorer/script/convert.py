"""Разбор war3map.j на блоки, переименование и запись war3map.wtg/wct."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .jass import Function, Script, parse_script, parse_variable
from .wct import build_wct
from .wtg import Trigger, build_wtg

_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_STRING_RE = re.compile(r'"(?:\\.|[^"\\])*"')
_EXEC_RE = re.compile(r'(ExecuteFunc\s*\(\s*")([^"]*)(")')


@dataclass(slots=True)
class ScriptReport:
    functions: int = 0
    globals: int = 0
    blocks: int = 0
    encoding: str = ""
    unknown: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def decode_jass(data: bytes) -> tuple[str, str]:
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8"), "utf-8-sig"
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1251"), "cp1251"


def rename_text(
    text: str, mapping: dict[str, str], fallback: dict[str, str] | None = None
) -> str:
    """Заменяет идентификаторы вне строк. Строки обрабатываются отдельно."""
    if not mapping and not fallback:
        return text

    def replace(match: re.Match[str]) -> str:
        token = match.group(0)
        value = mapping.get(token)
        if value is None and fallback is not None:
            value = fallback.get(token, token)
        return token if value is None else value

    pieces: list[str] = []
    position = 0
    for match in _STRING_RE.finditer(text):
        chunk = text[position : match.start()]
        pieces.append(_IDENT_RE.sub(replace, chunk))
        pieces.append(match.group(0))
        position = match.end()
    tail = text[position:]
    pieces.append(_IDENT_RE.sub(replace, tail))
    return "".join(pieces)


def _type_prefix(type_name: str, local: bool) -> str:
    if not local:
        return type_name
    return "loc" + type_name[:1].upper() + type_name[1:]


def assign_names(
    script: Script,
    rename: bool,
    names: dict[str, str] | None = None,
    fast: bool = False,
) -> tuple[dict[str, str], dict[str, str], list[dict[str, str]]]:
    func_map: dict[str, str] = {}
    global_map: dict[str, str] = {}
    local_maps: list[dict[str, str]] = []

    if not rename:
        return func_map, global_map, local_maps

    taken = {token for token in _IDENT_RE.findall(script.text)}
    generated: set[str] = set()

    def unique(
        candidate: str,
        origin: str,
        scope: set[str] | None = None,
        made: set[str] | None = None,
        extra_scope: set[str] | None = None,
    ) -> str:
        result = candidate
        suffix = 2
        used_names = made if made is not None else generated
        known = scope if scope is not None else taken
        while result in used_names or (
            (result in known or (extra_scope is not None and result in extra_scope))
            and result != origin
        ):
            result = f"{candidate}_{suffix}"
            suffix += 1
        used_names.add(result)
        return result

    number = 1
    counts = Counter(function.name for function in script.functions)
    for function in script.functions:
        if function.name in ("main", "config") or counts[function.name] > 1:
            func_map[function.name] = function.name
            continue
        func_map[function.name] = unique(f"Func_{number}", function.name)
        number += 1

    counters: dict[tuple[str, bool], int] = {}
    for variable in script.globals:
        key = (variable.type, variable.is_array)
        index = counters.get(key, 1)
        counters[key] = index + 1
        base = f"{_type_prefix(variable.type, False)}{'Arr' if variable.is_array else ''}_{index}"
        global_map[variable.name] = unique(base, variable.name)

    for function in script.functions:
        mapping: dict[str, str] = {}
        counters = {}
        local_made: set[str] = set()
        if fast:
            local_scope = None
            local_ids = set(_IDENT_RE.findall(function.text)) if function.locals else None
        else:
            local_scope = set(_IDENT_RE.findall(function.text)) | taken
            local_ids = None
        for variable in function.locals:
            key = (variable.type, variable.is_array)
            index = counters.get(key, 1)
            counters[key] = index + 1
            base = f"{_type_prefix(variable.type, True)}{'Arr' if variable.is_array else ''}_{index}"
            if fast:
                mapping[variable.name] = unique(base, variable.name, taken, local_made, local_ids)
            else:
                mapping[variable.name] = unique(base, variable.name, local_scope, local_made)
        local_maps.append(mapping)

    if names:
        for mapping in (func_map, global_map):
            for old, new in names.items():
                if old in mapping:
                    mapping[old] = new
        for mapping in local_maps:
            for old, new in names.items():
                if old in mapping:
                    mapping[old] = new

    return func_map, global_map, local_maps


def _globals_block(script: Script, mapping: dict[str, str]) -> str:
    body = rename_text(script.globals_text, mapping)
    lines: list[str] = []
    for line in body.split("\n"):
        variable = parse_variable(line)
        if variable is None:
            continue
        text = (variable.modifiers + " ") if variable.modifiers else ""
        if variable.is_const:
            text += "constant "
        text += variable.type + " "
        if variable.is_array:
            text += "array "
        text += variable.name
        if variable.default:
            text += " = " + variable.default
        lines.append(text)
    return "globals\r\n" + "".join(line + "\r\n" for line in lines) + "endglobals"


def _function_text(
    function: Function,
    mapping: dict[str, str],
    rename: bool,
    unknown: list[str],
    fallback: dict[str, str] | None = None,
) -> str:
    text = function.text

    def replace_exec(match: re.Match[str]) -> str:
        target = match.group(2)
        mapped = mapping.get(target)
        if mapped is None and fallback is not None:
            mapped = fallback.get(target)
        if mapped is not None:
            return match.group(1) + mapped + match.group(3)
        if target:
            unknown.append(f"{function.name}:{target}")
        return match.group(0)

    if rename:
        text = _EXEC_RE.sub(replace_exec, text)
    text = rename_text(text, mapping, fallback)
    if rename and function.name not in ("main", "config"):
        lines = text.split("\n")
        index = min(function.head_line_no, len(lines))
        lines[index:index] = ["", "//Original name:", "//    " + function.name]
        text = "\n".join(lines)
    return text


def build_blocks(
    script: Script,
    rename: bool,
    split_functions: bool,
    names: dict[str, str] | None = None,
    fast: bool = False,
) -> tuple[list[str], list[Trigger], ScriptReport]:
    report = ScriptReport(functions=len(script.functions), globals=len(script.globals))
    unknown: list[str] = []

    if script.is_vjass:
        blocks = [script.text]
        triggers = [Trigger("Script", enabled=True, script=True, initially_on=False, run_on_init=True)]
        report.blocks = 1
        report.notes.append(
            "vJASS: скрипт оставлен одним блоком без переименования, "
            "scope/library не разделяются"
        )
        return blocks, triggers, report

    func_map, global_map, local_maps = assign_names(script, rename, names, fast=fast)
    shared = {**global_map, **func_map}

    header = rename_text(script.header, shared).strip()
    common = _globals_block(script, shared)
    tail = rename_text(script.tail, shared).strip()
    if header:
        common = header + "\r\n" + common
    if tail:
        common += "\r\n" + tail

    function_texts: list[str] = []
    for index, function in enumerate(script.functions):
        if fast:
            local = local_maps[index] if index < len(local_maps) else None
            function_texts.append(
                _function_text(function, local or {}, rename, unknown, fallback=shared)
            )
        else:
            mapping = {**shared, **local_maps[index]} if index < len(local_maps) else shared
            function_texts.append(_function_text(function, mapping, rename, unknown))

    warning = ""
    if rename and unknown:
        warning = (
            "After rename functions script become unusable due to ExecuteFunc,\r\n"
            "You must manually edit it, or repeat the restore remove the check mark from \"Rename functions\".\r\n"
            "Unknown calls:\r\n"
            + "".join(f"    {line}\r\n" for line in unknown)
        )

    if not split_functions:
        blocks = [warning, common, "\r\n".join(text.rstrip("\r\n") for text in function_texts) + "\r\n"]
        triggers = [
            Trigger("ReadMe and remove", enabled=False, script=True, initially_on=True),
            Trigger("Variables", enabled=True, script=True, initially_on=False),
            Trigger("Script", enabled=True, script=True, initially_on=False, run_on_init=True),
        ]
    else:
        blocks = []
        triggers = []
        if warning:
            blocks.append(warning)
            triggers.append(Trigger("ReadMe and remove", enabled=False, script=True, initially_on=True))
        blocks.append(common)
        triggers.append(Trigger("Variables", enabled=True, script=True, initially_on=False))
        for function, text in zip(script.functions, function_texts):
            blocks.append(text)
            triggers.append(Trigger("Function " + function.name, enabled=True, script=True, initially_on=False))

    report.blocks = len(blocks)
    report.unknown = unknown
    return blocks, triggers, report


def build_script_files(
    folder: str | Path,
    rename: bool = True,
    split_functions: bool = False,
    names: dict[str, str] | None = None,
    fast: bool = False,
) -> ScriptReport | None:
    folder = Path(folder)
    script_path = folder / "war3map.j"
    if not script_path.exists():
        return None
    text, encoding = decode_jass(script_path.read_bytes())
    script = parse_script(text)
    blocks, triggers, report = build_blocks(script, rename, split_functions, names, fast=fast)
    report.encoding = encoding
    (folder / "war3map.wtg").write_bytes(build_wtg(triggers))
    (folder / "war3map.wct").write_bytes(build_wct(blocks))
    return report


def _safe_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("._")
    return cleaned or "function"


def export_script(
    text: str,
    out_dir: str | Path,
    rename: bool = True,
    names: dict[str, str] | None = None,
) -> ScriptReport:
    """Раскладывает скрипт на шапку, globals и отдельные функции + словарь имён."""
    import json

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "functions").mkdir(exist_ok=True)
    script = parse_script(text)
    func_map, global_map, local_maps = assign_names(script, rename, names)
    shared = {**global_map, **func_map}

    header = rename_text(script.header, shared).strip()
    (out / "header.j").write_text(header + ("\n" if header else ""), encoding="utf-8", newline="\n")
    (out / "globals.j").write_text(_globals_block(script, shared) + "\n", encoding="utf-8", newline="\n")

    unknown: list[str] = []
    functions: list[dict[str, object]] = []
    globals_dict: list[dict[str, object]] = []
    used: set[str] = set()

    for index, function in enumerate(script.functions):
        mapping = {**shared, **local_maps[index]} if index < len(local_maps) else shared
        text_out = _function_text(function, mapping, rename, unknown)
        base = _safe_name(func_map.get(function.name, function.name))[:50]
        candidate = f"{index + 1:05d}_{base}.j"
        number = 2
        while candidate in used:
            candidate = f"{index + 1:05d}_{base}_{number}.j"
            number += 1
        used.add(candidate)
        filename = candidate
        (out / "functions" / filename).write_text(text_out + "\n", encoding="utf-8", newline="\n")
        functions.append(
            {
                "name": function.name,
                "new": func_map.get(function.name, function.name),
                "modifiers": function.modifiers,
                "takes": [{"type": type_name, "name": name} for type_name, name in function.params],
                "returns": function.returns,
                "locals": [
                    {
                        "name": variable.name,
                        "new": mapping.get(variable.name, variable.name),
                        "type": variable.type,
                        "array": variable.is_array,
                    }
                    for variable in function.locals
                ],
                "file": f"functions/{filename}",
            }
        )

    for variable in script.globals:
        globals_dict.append(
            {
                "name": variable.name,
                "new": global_map.get(variable.name, variable.name),
                "modifiers": variable.modifiers,
                "type": variable.type,
                "array": variable.is_array,
                "const": variable.is_const,
                "default": variable.default,
            }
        )

    dictionary = {
        "vjass": script.is_vjass,
        "counts": {"functions": len(script.functions), "globals": len(script.globals)},
        "functions": functions,
        "globals": globals_dict,
    }
    (out / "dictionary.json").write_text(
        json.dumps(dictionary, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n"
    )
    report = ScriptReport(
        functions=len(script.functions),
        globals=len(script.globals),
        blocks=len(script.functions) + 2,
        unknown=unknown,
    )
    if script.is_vjass:
        report.notes.append("vJASS: функции лежат отдельными файлами, scope/library не разделялись")
    return report
