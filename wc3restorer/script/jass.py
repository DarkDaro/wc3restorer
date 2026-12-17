"""Построчный разбор war3map.j: шапка, globals, функции."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_FUNC_MODIFIERS = r"(?:(?:private|public|static|constant)\s+)*"
_VAR_MODIFIERS = r"(?:(?:private|public|static)\s+)*"
_FUNC_HEAD = re.compile(
    rf"^\s*{_FUNC_MODIFIERS}function\s+([A-Za-z_]\w*)\s+takes\s+(.*?)\s+returns\s+([A-Za-z_]\w*)"
)
_FUNC_START = re.compile(rf"^\s*{_FUNC_MODIFIERS}function\s+[A-Za-z_]\w*\s+takes\b")
_GLOBALS_START = re.compile(r"^globals\s*$")
_GLOBALS_END = re.compile(r"^endglobals\b")
_VJASS = re.compile(r"^(scope|library|struct|interface|module)\b")


@dataclass(slots=True)
class Variable:
    type: str
    name: str
    is_array: bool = False
    is_const: bool = False
    default: str = ""
    modifiers: str = ""


@dataclass(slots=True)
class Function:
    name: str
    text: str
    params: list[tuple[str, str]] = field(default_factory=list)
    returns: str = "nothing"
    locals: list[Variable] = field(default_factory=list)
    modifiers: str = ""
    head_line: str = ""
    head_line_no: int = 0


@dataclass(slots=True)
class Script:
    text: str
    header: str
    globals_text: str
    globals: list[Variable]
    functions: list[Function]
    tail: str = ""
    is_vjass: bool = False


_VAR_RE = re.compile(
    rf"^\s*({_VAR_MODIFIERS})(?:(constant)\s+)?([A-Za-z_]\w*)\s+"
    r"(?:(array)\s+)?([A-Za-z_]\w*)\s*(?:=\s*(.*))?$",
    re.DOTALL,
)


def _strip_comments(line: str, in_block: bool) -> tuple[str, bool]:
    pieces: list[str] = []
    index = 0
    while index < len(line):
        if in_block:
            end = line.find("*/", index)
            if end < 0:
                return "".join(pieces), True
            in_block = False
            index = end + 2
            continue
        block = line.find("/*", index)
        slashes = line.find("//", index)
        if slashes >= 0 and (block < 0 or slashes < block):
            pieces.append(line[index:slashes])
            return "".join(pieces), False
        if block < 0:
            pieces.append(line[index:])
            return "".join(pieces), False
        pieces.append(line[index:block])
        in_block = True
        index = block + 2
    return "".join(pieces), in_block


def parse_variable(line: str) -> Variable | None:
    clean, _ = _strip_comments(line, False)
    text = clean.strip()
    if not text:
        return None
    match = _VAR_RE.match(text)
    if not match:
        return None
    modifiers, is_const, type_name, is_array, name, default = match.groups()
    return Variable(
        type=type_name,
        name=name,
        is_array=bool(is_array),
        is_const=bool(is_const),
        default=(default or "").strip(),
        modifiers=(modifiers or "").strip(),
    )


def _parse_params(text: str) -> list[tuple[str, str]]:
    text = text.strip()
    if not text or text.startswith("nothing"):
        return []
    params: list[tuple[str, str]] = []
    for chunk in text.split(","):
        parts = chunk.split()
        if len(parts) >= 2:
            params.append((parts[0], parts[-1]))
    return params


def _make_function(lines: list[str], head_index: int = 0) -> Function:
    head = lines[head_index]
    match = _FUNC_HEAD.match(head)
    if match:
        name, raw_params, returns = match.groups()
        params = _parse_params(raw_params)
    else:
        parts = head.split()
        name = parts[1] if len(parts) > 1 else ""
        params = []
        returns = "nothing"
    modifiers = ""
    position = head.find("function")
    if position > 0:
        modifiers = head[:position].strip()
    locals_list: list[Variable] = []
    for line in lines[head_index + 1 :]:
        stripped = line.strip()
        if stripped.startswith("local "):
            variable = parse_variable(stripped[6:])
            if variable is not None:
                locals_list.append(variable)
    return Function(
        name=name,
        text="\n".join(lines),
        params=params,
        returns=returns,
        locals=locals_list,
        modifiers=modifiers,
        head_line=head,
        head_line_no=head_index,
    )


def parse_script(text: str) -> Script:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")

    header: list[str] = []
    globals_lines: list[str] = []
    pending: list[str] = []
    functions: list[Function] = []
    current: list[str] | None = None
    current_head = 0
    in_globals = False
    in_function = False
    globals_done = False
    in_block = False
    is_vjass = False

    for line in lines:
        code, in_block = _strip_comments(line, in_block)
        stripped = code.strip()
        if _VJASS.match(stripped):
            is_vjass = True

        if in_function and current is not None:
            current.append(line)
            if stripped.startswith("endfunction"):
                functions.append(_make_function(current, current_head))
                current = None
                in_function = False
            continue

        if in_globals:
            if stripped.startswith("endglobals"):
                in_globals = False
                globals_done = True
            else:
                globals_lines.append(line)
            continue

        if _FUNC_START.match(stripped):
            current = pending + [line]
            current_head = len(pending)
            pending = []
            in_function = True
            continue

        if _GLOBALS_START.match(stripped):
            in_globals = True
            continue

        (pending if globals_done else header).append(line)

    if current is not None:
        functions.append(_make_function(current, current_head))
    elif pending and functions:
        functions[-1].text += "\n" + "\n".join(pending)
        pending = []

    globals_list: list[Variable] = []
    for line in globals_lines:
        variable = parse_variable(line)
        if variable is not None:
            globals_list.append(variable)

    return Script(
        text=text,
        header="\n".join(header),
        globals_text="\n".join(globals_lines),
        globals=globals_list,
        functions=functions,
        tail="\n".join(pending),
        is_vjass=is_vjass,
    )
