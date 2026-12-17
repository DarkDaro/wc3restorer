"""Базовые объекты игры: значения параметров из SLK-таблиц.

Таблица нужна для восстановления: по ней ищется родительский объект для
кастомных записей карты и отбрасываются поля, совпадающие с базой.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from .meta import MetaProperty, load_meta, unit_class_property
from .slk import SlkTable, read_slk
from .txt import read_txt, split_values

PROFILE = "Profile"


@dataclass
class TypeSpec:
    name: str
    meta_file: str
    slk_files: list[str]
    accept: Callable[[str], bool]
    not_compare: set[str] = field(default_factory=set)
    extra_props: list[MetaProperty] = field(default_factory=list)
    object_id_column: str | None = None
    txt_files: list[str] = field(default_factory=list)


UNIT_TXT = [
    "CampaignUnitFunc.txt",
    "CampaignUnitStrings.txt",
    "NeutralUnitFunc.txt",
    "NeutralUnitStrings.txt",
    "HumanUnitFunc.txt",
    "HumanUnitStrings.txt",
    "NightElfUnitFunc.txt",
    "NightElfUnitStrings.txt",
    "OrcUnitFunc.txt",
    "OrcUnitStrings.txt",
    "UndeadUnitFunc.txt",
    "UndeadUnitStrings.txt",
]

ABILITY_TXT = [
    "CommonAbilityFunc.txt",
    "CommonAbilityStrings.txt",
    "CampaignAbilityFunc.txt",
    "CampaignAbilityStrings.txt",
    "HumanAbilityFunc.txt",
    "HumanAbilityStrings.txt",
    "ItemAbilityFunc.txt",
    "ItemAbilityStrings.txt",
    "NeutralAbilityFunc.txt",
    "NeutralAbilityStrings.txt",
    "NightElfAbilityFunc.txt",
    "NightElfAbilityStrings.txt",
    "OrcAbilityFunc.txt",
    "OrcAbilityStrings.txt",
    "UndeadAbilityFunc.txt",
    "UndeadAbilityStrings.txt",
]

UPGRADE_TXT = [
    "HumanUpgradeFunc.txt",
    "HumanUpgradeStrings.txt",
    "OrcUpgradeFunc.txt",
    "OrcUpgradeStrings.txt",
    "UndeadUpgradeFunc.txt",
    "UndeadUpgradeStrings.txt",
    "NightElfUpgradeFunc.txt",
    "NightElfUpgradeStrings.txt",
    "NeutralUpgradeFunc.txt",
    "NeutralUpgradeStrings.txt",
    "CampaignUpgradeFunc.txt",
    "CampaignUpgradeStrings.txt",
]


UNIT_PARAM_EXCEPTIONS = {
    "ubpx",
    "ubpy",
    "uhot",
    "unam",
    "utip",
    "utub",
    "ureq",
    "urqa",
}


def _accept_unit(param_id: str) -> bool:
    return param_id.startswith("u")


def _accept_item(param_id: str) -> bool:
    return param_id.startswith("i") or param_id in UNIT_PARAM_EXCEPTIONS


SPECS: dict[str, TypeSpec] = {
    "units": TypeSpec(
        "units",
        "UnitMetaData.slk",
        [
            "UnitData.slk",
            "UnitAbilities.slk",
            "UnitBalance.slk",
            "unitUI.slk",
            "UnitWeapons.slk",
        ],
        _accept_unit,
        not_compare={"EditorSuffix", "tilesets", "inEditor", "dropItems"},
        extra_props=[unit_class_property()],
        txt_files=UNIT_TXT,
    ),
    "items": TypeSpec(
        "items",
        "UnitMetaData.slk",
        ["ItemData.slk"],
        _accept_item,
        txt_files=[
            "ItemAbilityFunc.txt",
            "ItemAbilityStrings.txt",
            "ItemFunc.txt",
            "ItemStrings.txt",
        ],
    ),
    "buffs": TypeSpec(
        "buffs",
        "AbilityBuffMetaData.slk",
        ["AbilityBuffData.slk"],
        lambda param_id: True,
        not_compare={"EditorName", "EditorSuffix"},
        txt_files=ABILITY_TXT,
    ),
    "destructables": TypeSpec(
        "destructables",
        "DestructableMetaData.slk",
        ["DestructableData.slk"],
        lambda param_id: True,
    ),
    "doodads": TypeSpec(
        "doodads",
        "DoodadMetaData.slk",
        ["Doodads.slk"],
        lambda param_id: True,
    ),
    "upgrades": TypeSpec(
        "upgrades",
        "UpgradeMetaData.slk",
        ["UpgradeData.slk"],
        lambda param_id: True,
        txt_files=UPGRADE_TXT,
    ),
    "abilities": TypeSpec(
        "abilities",
        "AbilityMetaData.slk",
        ["AbilityData.slk"],
        lambda param_id: True,
        not_compare={"EditorSuffix"},
        object_id_column="alias",
        txt_files=ABILITY_TXT,
    ),
}

WE_FILES = {
    "units": "war3map.w3u",
    "items": "war3map.w3t",
    "buffs": "war3map.w3h",
    "destructables": "war3map.w3b",
    "doodads": "war3map.w3d",
    "upgrades": "war3map.w3q",
    "abilities": "war3map.w3a",
}


class GameData:
    """Поиск файлов данных игры по имени (плоская папка или дерево)."""

    def __init__(self, root: str | Path, fast: bool = False):
        self.root = Path(root)
        self.fast = fast
        self._index: dict[str, Path] = {}
        if self.root.is_dir():
            for path in self.root.rglob("*"):
                if path.is_file():
                    self._index.setdefault(path.name.lower(), path)

    def find(self, name: str) -> Path | None:
        base = Path(name.replace("\\", "/")).name.lower()
        return self._index.get(base)

    def read_slk(self, name: str, fast: bool | None = None) -> SlkTable | None:
        path = self.find(name)
        if path is None:
            return None
        use_fast = self.fast if fast is None else fast
        return read_slk(path, fast=use_fast)

    def read_text(self, name: str) -> str | None:
        path = self.find(name)
        if path is None:
            return None
        with open(path, "rb") as stream:
            return stream.read().decode("cp1251", "replace")


def _as_int(value) -> int:
    if value is None:
        return 0
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    if text in ("", "-"):
        return 0
    try:
        return int(text)
    except ValueError:
        try:
            return int(float(text.replace(",", ".")))
        except ValueError:
            return 0


def _as_float(value) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if text in ("", "-"):
        return 0.0
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return 0.0


def _as_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        text = f"{value:g}"
        return text
    return str(value)


def convert_value(cell, prop: MetaProperty):
    if cell is None or cell == "":
        return 0 if prop.vtype != 3 else ""
    if prop.vtype == 0:
        return _as_int(cell)
    if prop.vtype in (1, 2):
        return round(_as_float(cell), 2)
    return _as_text(cell)


def _ability_column(prop: MetaProperty, level: int) -> str:
    letter = chr(64 + prop.data) if prop.data > 0 else ""
    return f"{prop.field}{letter}{level}"


def _doodad_column(prop: MetaProperty, level: int) -> str:
    return f"{prop.field}{level:02d}"


def _column_map(
    spec: TypeSpec, props: Iterable[MetaProperty], table: SlkTable
) -> list[tuple[int, MetaProperty, int]]:
    """Сопоставляет колонки SLK с параметрами метаданных."""
    result: list[tuple[int, MetaProperty, int]] = []
    headers = [str(name).lower() for name in table.fields]
    file_props = [p for p in props if p.file.upper() != PROFILE.upper()]
    for index, header in enumerate(headers):
        if index == 0:
            continue
        for prop in file_props:
            levels = range(1, prop.repeat + 1) if prop.is_level else (0,)
            for level in levels:
                if spec.name == "abilities" and prop.is_level:
                    expected = _ability_column(prop, level)
                elif spec.name == "doodads" and prop.is_level:
                    expected = _doodad_column(prop, level)
                else:
                    expected = prop.field
                if expected.lower() == header:
                    result.append((index, prop, level))
                    break
    return result


def normalize_value(value, prop: MetaProperty | None):
    """Нормализация для сравнения (как в оригинале)."""
    if prop is None:
        return value
    if prop.vtype == 3:
        text = "" if value is None else str(value)
        if prop.is_list:
            parts = text.split(",")
            parts.sort()
            text = ",".join(parts)
        if not prop.case_sensitive:
            text = text.upper()
        return text
    if prop.vtype in (1, 2):
        return round(float(value), 2)
    return int(value)


class BaseTable:
    def __init__(self, spec: TypeSpec, props: dict[str, MetaProperty]):
        self.spec = spec
        self.props = props
        self.objects: dict[str, dict[tuple[str, int, int], object]] = {}

    def get(self, object_id: str) -> dict[tuple[str, int, int], object] | None:
        return self.objects.get(object_id)

    def __len__(self) -> int:
        return len(self.objects)

    def ensure(self, object_id: str) -> dict[tuple[str, int, int], object]:
        return self.objects.setdefault(object_id, {})

    @classmethod
    def load(cls, kind: str, gamedata: GameData) -> "BaseTable":
        spec = SPECS[kind]
        meta_path = gamedata.find(spec.meta_file)
        if meta_path is None:
            raise FileNotFoundError(f"нет файла метаданных {spec.meta_file}")
        props = load_meta(meta_path, spec.accept, spec.not_compare)
        for extra in spec.extra_props:
            props[extra.id] = extra
        table = cls(spec, props)
        for slk_name in spec.slk_files:
            slk = gamedata.read_slk(slk_name)
            if slk is None or not slk.rows:
                continue
            file_tag = Path(slk_name).stem.upper()
            id_column = slk.fields[0]
            rows = []
            for row in slk.rows:
                object_id = str(row.get(id_column) or "").strip()
                if object_id:
                    rows.append((object_id, row))
            for index, prop, level in _column_map(spec, props.values(), slk):
                if prop.file.upper() != file_tag and not (
                    spec.name == "doodads" and prop.file.upper() == "DOODADDATA"
                ):
                    continue
                column = slk.fields[index]
                for object_id, row in rows:
                    if prop.use_specific and object_id not in prop.use_specific:
                        continue
                    if object_id in prop.not_specific:
                        continue
                    cell = row.get(column)
                    if cell is None:
                        continue
                    table.ensure(object_id)[(prop.id, level, prop.data)] = convert_value(cell, prop)
        table._load_profile(gamedata)
        return table

    def _load_profile(self, gamedata: GameData) -> None:
        """Дополняет объекты строками из TXT (имена, подсказки, уровни)."""
        by_field: dict[str, list[MetaProperty]] = defaultdict(list)
        for prop in self.props.values():
            if prop.file.upper() == "PROFILE":
                by_field[prop.field.upper()].append(prop)
        for candidates in by_field.values():
            candidates.sort(key=lambda prop: (prop.index, prop.id))

        allow_strip = self.spec.name in ("upgrades", "doodads")
        suffix = re.compile(r"^(.*?)(\d+)$")
        for name in self.spec.txt_files:
            path = gamedata.find(name)
            if path is None:
                continue
            txt = read_txt(path)
            for object_id, entries in txt.sections.items():
                if len(object_id) != 4:
                    continue
                values = self.objects.get(object_id)
                if values is None:
                    continue
                seen: set[tuple[str, int, int]] = set()
                for key, raw in entries.items():
                    full = key.strip().upper()
                    candidates = by_field.get(full)
                    key_index = 0
                    if not candidates and allow_strip:
                        match = suffix.match(full)
                        if match:
                            candidates = by_field.get(match.group(1))
                            key_index = int(match.group(2))
                    if not candidates:
                        continue
                    prop = candidates[0]
                    parts = split_values(raw)
                    if not parts:
                        continue
                    if prop.append_index:
                        value = ",".join(parts) if prop.index == -1 else parts[0]
                        target = (prop.id, key_index + 1, prop.data)
                        if target in seen:
                            continue
                        seen.add(target)
                        values[target] = convert_value(value, prop)
                    elif prop.is_level:
                        for level, value in enumerate(parts, start=1):
                            target = (prop.id, level, prop.data)
                            if target in seen:
                                continue
                            seen.add(target)
                            values[target] = convert_value(value, prop)
                    elif prop.index == -1:
                        target = (prop.id, 0, prop.data)
                        if target in seen:
                            continue
                        seen.add(target)
                        values[target] = convert_value(",".join(parts), prop)
                    else:
                        for position, value in enumerate(parts):
                            target_prop = candidates[min(position, len(candidates) - 1)]
                            target = (target_prop.id, 0, target_prop.data)
                            if target in seen:
                                continue
                            seen.add(target)
                            values[target] = convert_value(value, target_prop)
