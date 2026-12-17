"""Сборка war3map.wtg: одна категория и script-триггеры."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class Trigger:
    name: str
    enabled: bool = True
    script: bool = True
    initially_on: bool = False
    run_on_init: bool = False
    parent: int = 0


@dataclass(slots=True)
class Variable:
    name: str
    type: str
    is_array: bool = False
    initialized: bool = False
    initial: str = ""


def _u32(value: int) -> bytes:
    return int(value).to_bytes(4, "little", signed=False)


def _cstring(value: str) -> bytes:
    return value.encode("utf-8") + b"\0"


def build_wtg(
    triggers: list[Trigger],
    category: str = "MapScript",
    variables: list[Variable] | None = None,
    unknown: int = 0,
    category_id: int = 0,
) -> bytes:
    variables = variables or []
    out = bytearray(b"WTG!")
    out += _u32(7)
    out += _u32(1)
    out += _u32(category_id) + _cstring(category) + _u32(0)
    out += _u32(unknown)
    out += _u32(len(variables))
    for variable in variables:
        out += _cstring(variable.name)
        out += _cstring(variable.type)
        out += _u32(1)
        out += _u32(1 if variable.is_array else 0)
        out += _u32(1)
        out += _u32(1 if variable.initialized else 0)
        out += _cstring(variable.initial if variable.initialized else "")
    out += _u32(len(triggers))
    for trigger in triggers:
        out += _cstring(trigger.name)
        out += _cstring("")
        out += _u32(0)
        out += _u32(1 if trigger.enabled else 0)
        out += _u32(1 if trigger.script else 0)
        out += _u32(1 if trigger.initially_on else 0)
        out += _u32(1 if trigger.run_on_init else 0)
        out += _u32(trigger.parent)
        out += _u32(0)
    return bytes(out)
