"""Метаданные объектов Warcraft III (MetaData.slk).

Каждая строка метаданных описывает один параметр объекта: его четырёхбуквенный
идентификатор в объектном файле, поле в SLK/TXT, тип значения и признаки
(уровневый параметр, локализуемая строка, участие в сравнении).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .slk import SlkTable, read_slk

TYPE_BOOL = 0
TYPE_INT = 0
TYPE_REAL = 1
TYPE_UNREAL = 2
TYPE_STRING = 3
TYPE_LIST = 3

# типы метаданных, которые в объектном файле хранятся как int
_INT_TYPES = {
    "int",
    "deathType",
    "versionFlags",
    "teamColor",
    "attackBits",
    "channelType",
    "channelFlags",
    "morphFlags",
    "detectionType",
    "stackFlags",
    "interactionFlags",
    "fullFlags",
    "silenceFlags",
    "spellDetail",
    "defenseTypeInt",
    "pickFlags",
    "techAvail",
}

# типы-списки: в файле это строка, но сравнивать нужно как отсортированный набор
_LIST_TYPES = {
    "stringList",
    "unitList",
    "abilityList",
    "techList",
    "itemList",
    "intList",
    "upgradeList",
    "modelList",
    "heroAbilityList",
    "pathingListRequire",
    "tilesetList",
    "targetList",
    "pathingListPrevent",
    "unitClass",
    "lightningList",
    "buffList",
    "effectList",
}

_REAL_TYPES = {"real"}
_UNREAL_TYPES = {"unreal"}

LIST_FIELDS_HINT = {"vertR", "vertG", "vertB"}


def value_type(meta_type: str) -> int:
    if meta_type in _REAL_TYPES:
        return TYPE_REAL
    if meta_type in _UNREAL_TYPES:
        return TYPE_UNREAL
    if meta_type in _LIST_TYPES:
        return TYPE_LIST
    if meta_type == "bool" or meta_type in _INT_TYPES:
        return TYPE_INT
    return TYPE_STRING


@dataclass(frozen=True)
class MetaProperty:
    id: str
    field: str
    file: str
    index: int
    meta_type: str
    vtype: int
    is_list: bool
    is_bool: bool
    is_level: bool
    repeat: int
    data: int
    string_ext: bool
    case_sensitive: bool
    append_index: bool = False
    use_specific: frozenset[str] = frozenset()
    not_specific: frozenset[str] = frozenset()

    @property
    def key(self) -> str:
        """Ключ поля: для Profile регистр не важен, для SLK учитывается как в таблице."""
        return self.field.upper() if self.file.upper() == "PROFILE" else self.field


def _to_int(value, default: int = 0) -> int:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return default


def _is_true(value) -> bool:
    if value is None:
        return False
    try:
        return int(value) != 0
    except (TypeError, ValueError):
        return str(value).strip() not in ("", "0")


def load_meta(
    path,
    accept: Callable[[str], bool] | None = None,
    not_compare: set[str] | None = None,
) -> dict[str, MetaProperty]:
    """Читает MetaData.slk и возвращает параметры по их ID."""
    table: SlkTable = read_slk(path)
    not_compare = {name.upper() for name in (not_compare or set())}
    result: dict[str, MetaProperty] = {}
    for row in table.rows:
        param_id = str(row.get("ID") or "").strip()
        if len(param_id) != 4:
            continue
        if accept is not None and not accept(param_id):
            continue
        field = str(row.get("field") or "").strip()
        if not field:
            continue
        in_file = str(row.get("slk") or "").strip()
        if not in_file:
            continue
        meta_type = str(row.get("type") or "string").strip()
        repeat = _to_int(row.get("repeat"), 0)
        is_level = repeat > 0
        if in_file.upper() == "DOODADDATA" and field in LIST_FIELDS_HINT:
            is_level = True
            repeat = 10

        def id_set(column: str) -> frozenset[str]:
            raw = row.get(column)
            if not raw:
                return frozenset()
            return frozenset(part.strip() for part in str(raw).split(",") if part.strip())

        result[param_id] = MetaProperty(
            id=param_id,
            field=field.upper() if in_file.upper() == "PROFILE" else field,
            file=in_file,
            index=_to_int(row.get("index"), -1),
            meta_type=meta_type,
            vtype=value_type(meta_type),
            is_list=meta_type in _LIST_TYPES,
            is_bool=meta_type == "bool",
            is_level=is_level,
            repeat=repeat,
            data=_to_int(row.get("data"), 0),
            string_ext=_is_true(row.get("stringExt")),
            case_sensitive=_is_true(row.get("caseSens")),
            append_index=_is_true(row.get("appendIndex")),
            use_specific=id_set("useSpecific"),
            not_specific=id_set("notSpecific"),
        )
    return result


def unit_class_property() -> MetaProperty:
    """Служебное свойство unitClass (bcls): из unitUI.slk, в файлы не пишется."""
    return MetaProperty(
        id="bcls",
        field="unitClass",
        file="UnitUI",
        index=0,
        meta_type="string",
        vtype=TYPE_STRING,
        is_list=False,
        is_bool=False,
        is_level=False,
        repeat=0,
        data=0,
        string_ext=False,
        case_sensitive=True,
    )
