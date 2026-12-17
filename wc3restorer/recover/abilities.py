"""Достройка флагов способностей (race/hero/item).

Оригинал (Ability.Recover) после восстановления способностей смотрит,
в каких списках юнитов и предметов встречается ID способности, и
выставляет `arac`, `aher`, `aite`. Без этого защищённые карты получают
способности с неверной расой/признаком героя.
"""

from __future__ import annotations

from ..formats.objects import ModField, ObjectFile
from ..gamedata.base import BaseTable, normalize_value

Key = tuple[str, int, int]

BASE_KEYS = {
    "race": ("arac", 0, 0),
    "hero": ("aher", 0, 0),
    "item": ("aite", 0, 0),
    "levels": ("alev", 0, 0),
}


def map_values(base: BaseTable, recovered: ObjectFile | None) -> dict[str, dict[Key, object]]:
    """Базовые объекты с наложенными правками карты (как коллекция карты)."""
    values = {object_id: dict(items) for object_id, items in base.objects.items()}
    if recovered is None:
        return values
    for entry in recovered.standard:
        target = values.setdefault(entry.id, {})
        for item in entry.fields:
            target[(item.id, item.level, item.data)] = item.value
    for entry in recovered.custom:
        parent = values.get(entry.base_id) if entry.base_id else None
        target = dict(parent) if parent is not None else {}
        values[entry.id] = target
        for item in entry.fields:
            target[(item.id, item.level, item.data)] = item.value
    return values


def _split_list(value) -> set[str]:
    if not isinstance(value, str):
        return set()
    return {part.strip() for part in value.split(",") if part.strip()}


def collect_lists(
    unit_values: dict[str, dict[Key, object]],
    item_values: dict[str, dict[Key, object]],
) -> tuple[set[str], set[str], set[str]]:
    normal: set[str] = set()
    hero: set[str] = set()
    items: set[str] = set()
    for values in unit_values.values():
        normal |= _split_list(values.get(("uabi", 0, 0)))
        hero |= _split_list(values.get(("uhab", 0, 0)))
    for values in item_values.values():
        items |= _split_list(values.get(("iabi", 0, 0)))
    return normal, hero, items


def _desired_flags(
    ability_id: str,
    entry,
    parent: dict[Key, object] | None,
    standard: bool,
    normal: set[str],
    hero: set[str],
    items: set[str],
) -> dict[str, object]:
    if ability_id in normal:
        flags = {"hero": 0, "item": 0}
    elif ability_id in hero:
        flags = {"hero": 1, "item": 0}
    elif ability_id in items:
        flags = {"hero": 0, "item": 1}
    else:
        if standard:
            return {}
        current = entry.field_map()
        levels = current.get(BASE_KEYS["levels"])
        raw = levels.value if levels is not None else (parent or {}).get(BASE_KEYS["levels"], 0)
        try:
            level_count = int(raw)
        except (TypeError, ValueError):
            level_count = 0
        flags = {"hero": 0, "item": 0} if level_count <= 1 else {"hero": 1, "item": 0}
        flags["race"] = "other"
        return flags
    if not standard:
        flags["race"] = "human"
    return flags


def _field_type(name: str) -> int:
    return 3 if name == "race" else 0


def _assign(
    entry,
    name: str,
    value,
    base: BaseTable,
    parent: dict[Key, object] | None,
) -> None:
    field_id, level, data = BASE_KEYS[name]
    key = (field_id, level, data)
    prop = base.props.get(field_id)
    parent_value = (parent or {}).get(key)
    existing = next(
        (item for item in entry.fields if (item.id, item.level, item.data) == key),
        None,
    )
    if parent_value is not None and prop is not None:
        if normalize_value(value, prop) == normalize_value(parent_value, prop):
            if existing is not None:
                entry.fields.remove(existing)
            return
    if existing is not None:
        existing.type = _field_type(name)
        existing.value = value
    else:
        entry.fields.append(ModField(field_id, _field_type(name), value, level, data))


def apply_flags(
    abilities: ObjectFile,
    base: BaseTable,
    normal: set[str],
    hero: set[str],
    items: set[str],
) -> None:
    for entry in abilities.standard:
        parent = base.objects.get(entry.id)
        flags = _desired_flags(entry.id, entry, parent, True, normal, hero, items)
        for name, value in flags.items():
            _assign(entry, name, value, base, parent)

    for entry in abilities.custom:
        parent = base.objects.get(entry.base_id) if entry.base_id else None
        flags = _desired_flags(entry.id, entry, parent, False, normal, hero, items)
        for name, value in flags.items():
            _assign(entry, name, value, base, parent)
