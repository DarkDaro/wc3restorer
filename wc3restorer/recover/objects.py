"""Восстановление объектных файлов карты.

Алгоритм повторяет w3map Restorer:
1. запись с ID, который есть в данных игры, — стандартный объект;
2. иначе подбирается родитель по совпадению параметров (и особому условию);
3. в файл пишутся только поля, отличающиеся от родителя.
"""

from __future__ import annotations

import struct
from collections import defaultdict
from dataclasses import dataclass

from ..formats import we
from ..formats.objects import ModField, ObjectFile, ObjectMod
from ..gamedata.base import BaseTable, normalize_value
from ..gamedata.meta import MetaProperty

Key = tuple[str, int, int]


@dataclass
class RecoverStats:
    standard_in: int = 0
    custom_in: int = 0
    standard_out: int = 0
    custom_out: int = 0
    dropped: int = 0
    unknown_fields: int = 0
    parents_found: int = 0
    duplicates: int = 0

    def report(self) -> str:
        return (
            f"стандартных {self.standard_in} -> {self.standard_out}, "
            f"кастомных {self.custom_in} -> {self.custom_out}, "
            f"родителей найдено {self.parents_found}, "
            f"отброшено {self.dropped}, "
            f"неизвестных полей {self.unknown_fields}"
        )


def _raw_value(field: ModField):
    return field.value


def _coerce(field: ModField, prop: MetaProperty) -> ModField | None:
    """Приводит тип поля к типу метаданных (как в оригинале при чтении)."""
    value_type = field.type
    value = field.value
    if value_type == we.TYPE_STRING and prop.vtype != we.TYPE_STRING:
        raw = str(value).encode(we.ENCODING, "replace")
        raw = raw[:4].ljust(4, b"\x00")
        if prop.vtype == we.TYPE_INT:
            value = struct.unpack("<i", raw)[0]
        else:
            value, _ = we.read_real(raw, 0)
        value_type = prop.vtype
    elif value_type != we.TYPE_STRING and prop.vtype == we.TYPE_STRING:
        if value_type == we.TYPE_INT:
            value = str(value)
        else:
            value = f"{float(value):g}"
        value_type = we.TYPE_STRING
    level = field.level if prop.is_level else 0
    return ModField(field.id, value_type, value, level, field.data, field.extra)


def _resolved(value, prop: MetaProperty | None, wts):
    if prop is not None and prop.vtype == we.TYPE_STRING and prop.string_ext and wts is not None:
        if isinstance(value, str):
            return wts.resolve(value)
    return value


class BaseIndex:
    """Обратный индекс значений базовых объектов для быстрого поиска родителя."""

    def __init__(self, base: BaseTable):
        self.base = base
        self.by_value: dict[tuple[str, int, int, object], set[str]] = defaultdict(set)

    def build(self) -> None:
        for object_id, values in self.base.objects.items():
            for key, value in values.items():
                prop = self.base.props.get(key[0])
                self.by_value[(*key, normalize_value(value, prop))].add(object_id)

    def candidates(self, fields: list[ModField], wts) -> set[str]:
        result: set[str] = set()
        for field in fields:
            prop = self.base.props.get(field.id)
            if prop is None:
                continue
            key = (field.id, field.level if prop.is_level else 0, field.data)
            value = normalize_value(_resolved(field.value, prop, wts), prop)
            result |= self.by_value.get((*key, value), set())
        return result


def _score(
    fields: list[ModField],
    values: dict[Key, object],
    base: BaseTable,
    wts,
) -> tuple[int, int]:
    matches = 0
    compared = 0
    for field in fields:
        prop = base.props.get(field.id)
        if prop is None:
            continue
        key = (field.id, field.level if prop.is_level else 0, field.data)
        if key not in values:
            continue
        compared += 1
        mine = normalize_value(_resolved(field.value, prop, wts), prop)
        theirs = normalize_value(values[key], prop)
        if mine == theirs:
            matches += 1
    return matches, compared


def find_parent(
    fields: list[ModField],
    base: BaseTable,
    wts=None,
    index: BaseIndex | None = None,
    special=None,
) -> str | None:
    if index is None:
        index = BaseIndex(base)
    if not index.by_value:
        index.build()
    candidates = index.candidates(fields, wts)
    best_id = None
    best_score = 0
    best_compared = 0
    for object_id in sorted(candidates):
        values = base.objects[object_id]
        if special is not None and not special(fields, values, base):
            continue
        matches, compared = _score(fields, values, base, wts)
        if matches > best_score or (matches == best_score and compared > best_compared):
            best_id = object_id
            best_score = matches
            best_compared = compared
    if best_score < 1:
        return None
    return best_id


def _prepare(
    fields: list[ModField], base: BaseTable, stats: RecoverStats
) -> list[ModField]:
    result: list[ModField] = []
    seen: set[Key] = set()
    for field in fields:
        prop = base.props.get(field.id)
        if prop is None:
            stats.unknown_fields += 1
            continue
        coerced = _coerce(field, prop)
        if coerced is None:
            continue
        key = (coerced.id, coerced.level, coerced.data)
        if key in seen:
            stats.duplicates += 1
            continue
        seen.add(key)
        result.append(coerced)
    return result


def _differences(
    fields: list[ModField],
    values: dict[Key, object] | None,
    base: BaseTable,
    wts,
) -> list[ModField]:
    if values is None:
        return fields
    result = []
    for field in fields:
        prop = base.props.get(field.id)
        key = (field.id, field.level, field.data)
        if key in values and prop is not None:
            mine = normalize_value(_resolved(field.value, prop, wts), prop)
            theirs = normalize_value(values[key], prop)
            if mine == theirs:
                continue
        result.append(field)
    return result


def recover_object_file(
    source: ObjectFile,
    base: BaseTable,
    wts=None,
    index: BaseIndex | None = None,
    special=None,
) -> tuple[ObjectFile, RecoverStats]:
    stats = RecoverStats(standard_in=len(source.standard), custom_in=len(source.custom))
    if index is None:
        index = BaseIndex(base)

    result = ObjectFile(version=2)

    for item in source.standard:
        values = base.objects.get(item.id)
        if values is None:
            stats.dropped += 1
            continue
        fields = _prepare(item.fields, base, stats)
        fields = _differences(fields, values, base, wts)
        if not fields:
            stats.dropped += 1
            continue
        result.standard.append(ObjectMod(item.id, fields))
        stats.standard_out += 1

    for item in source.custom:
        fields = _prepare(item.fields, base, stats)
        if not fields:
            stats.dropped += 1
            continue
        parent = item.base_id
        values = base.objects.get(parent) if parent else None
        if values is None:
            found = find_parent(fields, base, wts, index, special)
            if found is not None:
                parent = found
                values = base.objects[found]
                stats.parents_found += 1
        if parent is None or len(parent) != 4:
            stats.dropped += 1
            continue
        fields = _differences(fields, values, base, wts)
        if not fields:
            # ID кастомного объекта нельзя терять: на него могут ссылаться
            # триггеры и расстановка. Пишем пустую запись-копию базы.
            result.custom.append(ObjectMod(item.id, [], base_id=parent))
            stats.custom_out += 1
            continue
        result.custom.append(ObjectMod(item.id, fields, base_id=parent))
        stats.custom_out += 1

    return result, stats
