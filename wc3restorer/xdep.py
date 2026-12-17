"""Порт X-deprotect (zibada, 2006): восстановление защищённых карт."""

from __future__ import annotations

import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .formats import imp
from .formats.doo import make_sloc_doo
from .listfile import default_dictionaries, load_dictionaries, recover, scan_model_names
from .mpq import MpqArchive
from .pack import build_map_header, pack_folder
from .script import build_wct, decode_jass, parse_script
from .script.wtg import Trigger, Variable as WtgVariable, build_wtg

COPY_NOTICE = (
    "// Map deprotected by X-deprotect (version 2006-10-02) by zibada\r\n"
    "// http://dimon.xgm.ru/xdep/\r\n"
    "// Visit our modmaking community at http://xgm.ru/\r\n\r\n"
)

_PLACEHOLDER_RE = re.compile(r"###XDEP_STRING_(\d+)###")
_ASSET_RE = re.compile(
    rb"([A-Za-z0-9_\-\\/. ()]{1,240}\.(?:txt|blp|tga|mdx|mdl|mp3|slk|wav))",
    re.IGNORECASE,
)
_RESERVED = (
    "InitGlobals",
    "CreateRegions",
    "InitSounds",
    "CreateCameras",
    "CreateAllUnits",
    "InitCustomTriggers",
    "RunInitializationTriggers",
    "InitCustomPlayerSlots",
    "InitCustomTeams",
    "InitAllyPriorities",
    "CreateNeutralPassiveBuildings",
    "CreateNeutralPassive",
    "CreatePlayerBuildings",
    "CreatePlayerUnits",
)


@dataclass
class GlobalVar:
    type: str
    name: str
    original: str
    is_array: bool
    initial: str
    initialized: bool = False


@dataclass
class XdepResult:
    source: Path
    output: Path
    folder: Path
    files: int = 0
    unknown: int = 0
    notes: list[str] = field(default_factory=list)


def preserve_strings(script: str) -> tuple[str, list[str]]:
    strings: list[str] = []
    result: list[str] = []
    index = 0
    while index < len(script):
        if script[index] != '"':
            result.append(script[index])
            index += 1
            continue
        end = index + 1
        while end < len(script):
            if script[end] == "\\":
                end += 2
                continue
            if script[end] == '"':
                break
            end += 1
        if end >= len(script):
            result.append(script[index:])
            break
        prefix = script[max(0, index - 12) : index]
        if prefix == "ExecuteFunc(":
            result.append(script[index : end + 1])
        else:
            strings.append(script[index + 1 : end])
            result.append(f'"###XDEP_STRING_{len(strings) - 1}###"')
        index = end + 1
    return "".join(result), strings


def restore_strings(text: str, strings: list[str]) -> str:
    return _PLACEHOLDER_RE.sub(lambda match: strings[int(match.group(1))], text)


def strip_formatting(script: str) -> str:
    script = re.sub(r"\bendfunction(?=function\b)", "endfunction\n", script)
    script = re.sub(r"\bendglobals(?=function\b)", "endglobals\n", script)
    lines: list[str] = []
    for line in script.splitlines():
        line = re.sub(r"\s+", " ", line.strip())
        line = re.sub(r"(?<=\W) ", "", line)
        line = re.sub(r" (?=\W)", "", line)
        lines.append(line)
    return "\n".join(lines)


def _inline_functions_slow(script: str, limit: int = 200) -> tuple[str, int]:
    pattern = re.compile(
        r"function\s+(\w+)\s+takes\s+nothing\s+returns\s+nothing[ \t]*\n"
        r"(.*?)^endfunction\b",
        re.DOTALL | re.MULTILINE,
    )
    total = 0
    for _ in range(limit):
        changed = False
        for match in list(pattern.finditer(script)):
            name, body = match.group(1), match.group(2)
            if "\nlocal " in "\n" + body or body.strip().startswith("local "):
                continue
            calls = len(re.findall(rf"\bcall\s+{re.escape(name)}\(\)", script))
            if calls != 1:
                continue
            script = script[: match.start()] + script[match.end() :]
            script = re.sub(
                rf"\bcall\s+{re.escape(name)}\(\)",
                body.strip("\n"),
                script,
                count=1,
            )
            total += 1
            changed = True
            break
        if not changed:
            break
    return script, total


def _inline_functions_fast(script: str) -> tuple[str, int]:
    pattern = re.compile(
        r"function\s+(\w+)\s+takes\s+nothing\s+returns\s+nothing[ \t]*\n"
        r"(.*?)^endfunction\b",
        re.DOTALL | re.MULTILINE,
    )
    call_re = re.compile(r"\bcall\s+(\w+)\(\)")
    matches = list(pattern.finditer(script))
    counts: dict[str, int] = {}
    for call in call_re.finditer(script):
        name = call.group(1)
        counts[name] = counts.get(name, 0) + 1
    seen: set[str] = set()
    candidates: list[str] = []
    for match in matches:
        name, body = match.group(1), match.group(2)
        if "\nlocal " in "\n" + body or body.strip().startswith("local "):
            continue
        if counts.get(name, 0) != 1 or name in seen:
            continue
        seen.add(name)
        candidates.append(name)
    total = 0
    for name in candidates:
        if total >= 200:
            break
        if counts.get(name, 0) != 1:
            continue
        header = f"function {name} takes nothing returns nothing"
        start = script.find(header)
        body = None
        span = None
        if start >= 0:
            newline = script.find("\n", start)
            if newline >= 0 and all(ch in " \t" for ch in script[start + len(header) : newline]):
                body_start = newline + 1
                search_from = max(0, body_start - 1)
                while True:
                    end = script.find("\nendfunction", search_from)
                    if end < 0:
                        break
                    end_word = end + len("\nendfunction")
                    if end_word >= len(script) or not (script[end_word].isalnum() or script[end_word] == "_"):
                        body = script[body_start : end + 1]
                        span = (start, end_word)
                        break
                    search_from = end + 1
        if body is None:
            name_pattern = re.compile(
                r"function\s+" + re.escape(name) + r"\s+takes\s+nothing\s+returns\s+nothing[ \t]*\n"
                r"(.*?)^endfunction\b",
                re.DOTALL | re.MULTILINE,
            )
            match = name_pattern.search(script)
            if match is None:
                continue
            body = match.group(1)
            span = (match.start(), match.end())
        if "\nlocal " in "\n" + body or body.strip().startswith("local "):
            continue
        script = script[: span[0]] + script[span[1] :]
        call_pattern = re.compile(r"\bcall\s+" + re.escape(name) + r"\(\)")
        script, replaced = call_pattern.subn(
            lambda _match, value=body: value.strip("\n"), script, count=1
        )
        total += 1
        counts[name] = 0
        if not replaced:
            rest, extra = _inline_functions_slow(script, 200 - total)
            return rest, total + extra
    return script, total


def inline_functions(script: str, fast: bool = False) -> tuple[str, int]:
    if fast:
        return _inline_functions_fast(script)
    return _inline_functions_slow(script)


def rename_reserved_functions(script: str) -> tuple[str, int]:
    replacements: dict[str, str] = {}
    for name in _RESERVED:
        if not re.search(rf"\bfunction\s+{re.escape(name)}\b", script):
            continue
        suffix = 2
        new_name = f"{name}{suffix}"
        while re.search(rf"\bfunction\s+{re.escape(new_name)}\b", script):
            suffix += 1
            new_name = f"{name}{suffix}"
        replacements[name] = new_name
    for old, new in replacements.items():
        script = re.sub(rf"\b{re.escape(old)}\b", new, script)
    return script, len(replacements)


def process_globals(
    script: str, rename_globals: bool, fast: bool = False
) -> tuple[list[GlobalVar], str]:
    parsed = parse_script(script)
    counts: dict[str, int] = {}
    variables: list[GlobalVar] = []
    replacements: dict[str, str] = {}
    for variable in parsed.globals:
        if variable.is_const:
            continue
        original = variable.name
        if rename_globals:
            type_key = variable.type + ("s" if variable.is_array else "")
            counts[type_key] = counts.get(type_key, 0) + 1
            new_name = f"{type_key}{counts[type_key]:02d}"
            replacements[original] = "udg_" + new_name
        else:
            new_name = original
            if new_name.startswith("udg_"):
                new_name = new_name[4:]
            elif new_name.startswith("gg_"):
                new_name = new_name[3:]
        replacements[original] = "udg_" + new_name
        variables.append(
            GlobalVar(
                type=variable.type,
                name=new_name,
                original=original,
                is_array=variable.is_array,
                initial=variable.default,
            )
        )
    if replacements and fast:
        names = sorted(replacements, key=len, reverse=True)
        pattern = re.compile(r"\b(?:" + "|".join(re.escape(name) for name in names) + r")\b")
        script = pattern.sub(lambda match: replacements[match.group(0)], script)
    else:
        for original, replacement in replacements.items():
            script = re.sub(rf"\b{re.escape(original)}\b", replacement, script)
    return variables, script


def detect_start_locations(script: str) -> list[tuple[int, float, float, int]]:
    players: dict[int, int] = {}
    for match in re.finditer(
        r"call\s+SetPlayerStartLocation\(Player\((\d+)\),(\d+)\)", script
    ):
        players[int(match.group(2))] = int(match.group(1))
    locations: list[tuple[int, float, float, int]] = []
    for match in re.finditer(r"call\s+DefineStartLocation\((.*?),(.*?),(.*?)\)", script):
        try:
            index = int(match.group(1))
            x = float(match.group(2))
            y = float(match.group(3))
        except ValueError:
            continue
        owner = players.get(index)
        if owner is None:
            continue
        locations.append((owner, x, y, len(locations) + 1))
    return locations


def initialize_wtg(script: str, variables: list[GlobalVar]) -> tuple[str, str]:
    suffix = 2
    main_name = f"main{suffix}"
    while re.search(rf"\bfunction\s+{re.escape(main_name)}\b", script):
        suffix += 1
        main_name = f"main{suffix}"

    script = re.sub(r"^.*?\bendglobals\b\s*", "", script, count=1, flags=re.DOTALL)
    # 2026-10-26: xDeprotector оставляет config в тексте WCT; блок не удаляем.
    # script = re.sub(
    #     r"\s*function\s+config\s+takes\s+nothing\s+returns\s+nothing.*?\bendfunction\b",
    #     "",
    #     script,
    #     count=1,
    #     flags=re.DOTALL,
    # )
    script = re.sub(
        r"\s*function\s+InitCustomTeams\s+takes\s+nothing\s+returns\s+nothing"
        r".*?\bendfunction\b",
        "",
        script,
        count=1,
        flags=re.DOTALL,
    )
    script = re.sub(
        r"function\s+main\s+takes\s+nothing\s+returns\s+nothing",
        f"function {main_name} takes nothing returns nothing",
        script,
        count=1,
    )
    script = re.sub(r"\s*call\s+InitBlizzard\(\)", "", script, count=1)

    init_lines: list[str] = []
    for variable in variables:
        initial = variable.initial.strip()
        if re.fullmatch(
            r'(|""|false|0|null|Create(?:Timer|Group|Force)\(\))',
            initial,
            re.IGNORECASE,
        ):
            continue
        if variable.type in ("boolean", "real", "integer", "string"):
            variable.initialized = True
            continue
        init_lines.append(f"set udg_{variable.name} = {initial}")

    body = "\n".join(init_lines)
    if body:
        body += "\n"
    script = script.rstrip() + (
        "\n\nfunction InitTrig_init takes nothing returns nothing\n"
        f"{body}"
        f'call ExecuteFunc("{main_name}")\n'
        "endfunction\n"
    )
    return main_name, script


def indent_script(script: str) -> str:
    lines = script.replace("\r\n", "\n").split("\n")
    level = 0
    result: list[str] = []
    for line in lines:
        line = line.strip()
        if re.match(r"^(end(?:if|loop|function)|else(?:if)?)\b", line):
            level = max(0, level - 1)
        result.append("\t" * level + line)
        if re.match(r"^(if|loop|function|else(?:if)?)\b", line):
            level += 1
        if line == "endfunction":
            level = 0
    return "\n".join(result)


def scan_assets(folder: Path) -> set[str]:
    names: set[str] = set()
    for path in folder.rglob("*"):
        if not path.is_file() or path.name.lower() in {"(listfile)", "(attributes)", "(signature)"}:
            continue
        try:
            if path.stat().st_size > 32 * 1024 * 1024:
                continue
            data = path.read_bytes()
        except OSError:
            continue
        names.update(scan_model_names(data))
        for match in _ASSET_RE.finditer(data):
            raw = match.group(1).decode("latin-1").strip(" \t\r\n\"'")
            raw = raw.replace("/", "\\").lstrip("\\/")
            if len(raw) < 3:
                continue
            names.add(raw)
            lower = raw.lower()
            for old, new in ((".mdl", ".mdx"), (".mdx", ".mdl"), (".blp", ".tga"), (".tga", ".blp")):
                if lower.endswith(old):
                    names.add(raw[:-4] + new)
        if len(names) > 20000:
            break
    return names


def _move_unknowns(folder: Path) -> None:
    unknown = folder / "~unknowns"
    if not unknown.exists():
        return
    target = folder.parent / f"{folder.name}_unknowns"
    index = 2
    while target.exists():
        target = folder.parent / f"{folder.name}_unknowns_{index}"
        index += 1
    shutil.move(str(unknown), str(target))


def _archive_als(folder: Path) -> None:
    removed = folder.parent / f"{folder.name}_removed"
    removed.mkdir(parents=True, exist_ok=True)
    for name in ("(attributes)", "(listfile)", "(signature)"):
        source = folder / name
        if source.exists():
            shutil.move(str(source), str(removed / name))


def _patch_w3i(folder: Path) -> bool:
    path = folder / "war3map.w3i"
    if not path.exists():
        return False
    data = path.read_bytes()
    if not data or data[-1] != 0xFF:
        return False
    path.write_bytes(data[:-1] + b"\x00\x00\x00\x00")
    return True


def _extract(map_path: Path, folder: Path, dictionaries, scan: bool, log) -> tuple[dict[str, int], int]:
    with MpqArchive(map_path) as archive:
        recover(archive, dictionaries)
        stats = archive.extract_all(folder)
        rounds = 0
        while scan and archive.unknown_files() and rounds < 8:
            rounds += 1
            before = len(archive.unknown_files())
            candidates = scan_assets(folder)
            archive.resolve_names(candidates)
            after = len(archive.unknown_files())
            if after >= before:
                break
            more = archive.extract_all(folder)
            stats["files"] += more["files"]
            log(f"скан имён: {before} -> {after} неизвестных")
        unknown = len(archive.unknown_files())
        stats["unknown"] = unknown
    _move_unknowns(folder)
    return stats, unknown


def _wtg_variables(variables: list[GlobalVar], strings: list[str]) -> list[WtgVariable]:
    result: list[WtgVariable] = []
    for variable in variables:
        initial = ""
        if variable.initialized:
            initial = restore_strings(variable.initial, strings)
            if variable.type == "string" and initial.startswith('"') and initial.endswith('"'):
                initial = initial[1:-1]
        result.append(
            WtgVariable(
                name=variable.name,
                type=variable.type,
                is_array=variable.is_array,
                initialized=variable.initialized,
                initial=initial,
            )
        )
    return result


def xdep_map(
    map_path: str | Path,
    out_path: str | Path,
    workdir: str | Path | None = None,
    dictionaries=None,
    scan: bool = True,
    delete_als: bool = True,
    patch_w3i: bool = True,
    build_imp: bool = True,
    recover_script: bool = True,
    inline: bool = True,
    rename_reserved: bool = False,
    rename_globals: bool = False,
    indent: bool = True,
    build_doo: bool = True,
    dummy_doo: bool = True,
    listfile: bool = False,
    fast: bool = False,
    log=print,
) -> XdepResult:
    map_path = Path(map_path)
    out_path = Path(out_path)
    work_root = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="xdep-"))
    folder = work_root / map_path.stem
    result = XdepResult(map_path, out_path, folder)

    dictionary_names = (
        load_dictionaries([Path(path) for path in dictionaries])
        if dictionaries
        else load_dictionaries(default_dictionaries())
    )
    stats, unknown = _extract(map_path, folder, dictionary_names, scan, log)
    result.files = stats["files"]
    result.unknown = unknown
    log(f"распаковано: {stats['files']} файлов, неизвестных {unknown} -> {folder}")
    if unknown:
        result.notes.append(f"неизвестных имён: {unknown}")

    if delete_als:
        _archive_als(folder)
    if patch_w3i and _patch_w3i(folder):
        result.notes.append("war3map.w3i: последний 0xFF заменён четырьмя нулями")

    strings: list[str] = []
    if recover_script:
        j_path = folder / "war3map.j"
        legacy = folder / "scripts" / "war3map.j"
        if not j_path.exists() and legacy.exists():
            j_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(legacy), str(j_path))
        if j_path.exists():
            script, encoding = decode_jass(j_path.read_bytes())
            parsed = parse_script(script)
            if parsed.is_vjass:
                result.notes.append(
                    "vJASS: схема Xdep не поддерживает scope/library; WTG/WCT/doo не пересобраны"
                )
            else:
                script, strings = preserve_strings(script)
                script = strip_formatting(script)
                if inline and len(script) <= 2_000_000:
                    script, count = inline_functions(script, fast=fast)
                    result.notes.append(f"встроено функций: {count}")
                elif inline:
                    result.notes.append("inline пропущен: скрипт больше 2 МБ")
                if rename_reserved:
                    script, count = rename_reserved_functions(script)
                    result.notes.append(f"переименовано reserved-функций: {count}")
                variables, script = process_globals(script, rename_globals, fast=fast)
                locations = detect_start_locations(script)
                main_name, script = initialize_wtg(script, variables)
                variables_wtg = _wtg_variables(variables, strings)

                block = restore_strings(script, strings)
                block = block.replace("\r\n", "\n")
                if indent:
                    block = indent_script(block)
                block = re.sub(
                    r"(?m)^(endfunction)[ \t]*\n(?=function\b)",
                    r"\1\n\n",
                    block,
                )
                block = COPY_NOTICE + "\n" + block
                block = block.rstrip("\n") + "\n\n"
                block = block.replace("\r\n", "\n").replace("\n", "\r\n")
                (folder / "war3map.wtg").write_bytes(
                    build_wtg(
                        [Trigger("init", script=True, parent=1)],
                        category="triggers",
                        variables=variables_wtg,
                        unknown=2,
                        category_id=1,
                    )
                )
                (folder / "war3map.wct").write_bytes(
                    build_wct([block], comment="", common=COPY_NOTICE)
                )
                result.notes.append(
                    f"скрипт: {encoding}, глобалов {len(variables_wtg)}, main -> {main_name}"
                )
                if build_doo and locations:
                    (folder / "war3mapUnits.doo").write_bytes(make_sloc_doo(locations))
                    result.notes.append(f"war3mapUnits.doo: стартовых позиций {len(locations)}")
                elif dummy_doo:
                    (folder / "war3mapUnits.doo").write_bytes(make_sloc_doo([]))
                    result.notes.append("war3mapUnits.doo: пустой")
        else:
            result.notes.append("war3map.j не найден")
    elif build_doo and dummy_doo:
        (folder / "war3mapUnits.doo").write_bytes(make_sloc_doo([]))

    if build_imp:
        files = sorted(
            path.relative_to(folder).as_posix().replace("/", "\\")
            for path in folder.rglob("*")
            if path.is_file()
        )
        imp.make_import(files).save(folder / "war3map.imp")

    source_header = map_path.read_bytes()[:512]
    if len(source_header) < 512:
        source_header = build_map_header(map_path.stem, 0, 1)
    packed = pack_folder(
        folder,
        out_path,
        source_header,
        listfile=listfile,
        remove_als=delete_als,
    )
    log(f"собрано: {packed['files']} файлов, {packed['size']} байт -> {out_path}")
    return result
