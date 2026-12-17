"""Полный проход восстановления карты."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ..formats import imp
from ..formats.doo import make_units_doo
from ..formats.objects import ObjectFile, is_level_file, read_object_file, write_object_file
from ..formats.w3i import MapInfo
from ..formats.wts import LocaleStrings
from ..gamedata.base import BaseTable, GameData, WE_FILES
from ..listfile import default_dictionaries, load_dictionaries, recover
from ..mpq import MpqArchive
from ..pack import build_map_header, pack_folder
from ..script import build_script_files
from .abilities import apply_flags, collect_lists, map_values
from .objects import BaseIndex, recover_object_file

DEFAULT_CAMERA = bytes.fromhex(
    "000030c5000050c50000304500003045000030c5"
    "0000304500003045000050c5"
    "06000000060000000400000008000000"
    "3400000034000000"
)


@dataclass
class RestoreResult:
    source: Path
    output: Path
    folder: Path
    files: int = 0
    object_stats: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def _default_map_info(name: str) -> MapInfo:
    info = MapInfo()
    info.name = name
    info.camera = DEFAULT_CAMERA
    info.players = []
    return info


def _restore_ability_flags(
    abilities: ObjectFile,
    cache: dict[str, BaseTable],
    recovered: dict[str, ObjectFile],
    game: GameData,
    result: RestoreResult,
) -> None:
    """Выставляет race/hero/item по спискам юнитов и предметов карты."""
    if "units" not in cache:
        cache["units"] = BaseTable.load("units", game)
    if "items" not in cache:
        cache["items"] = BaseTable.load("items", game)
    units = map_values(cache["units"], recovered.get("units"))
    items = map_values(cache["items"], recovered.get("items"))
    normal, hero, item = collect_lists(units, items)
    apply_flags(abilities, cache["abilities"], normal, hero, item)
    result.notes.append(
        "способности: в списках юнитов "
        f"{len(normal)}, героев {len(hero)}, предметов {len(item)}"
    )


def restore_map(
    map_path: str | Path,
    out_path: str | Path,
    data_dir: str | Path,
    workdir: str | Path | None = None,
    dictionaries=None,
    script: bool = False,
    rename: bool = True,
    split_functions: bool = False,
    names: dict[str, str] | None = None,
    fast: bool = False,
    log=print,
) -> RestoreResult:
    map_path = Path(map_path)
    out_path = Path(out_path)
    work_root = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="wc3restore-"))
    folder = work_root / map_path.stem
    result = RestoreResult(map_path, out_path, folder)

    dictionary_names = load_dictionaries([Path(p) for p in dictionaries]) if dictionaries else load_dictionaries(
        default_dictionaries()
    )
    with MpqArchive(map_path) as archive:
        recover(archive, dictionary_names)
        stats = archive.extract_all(folder)
    result.files = stats["files"]
    log(f"Распаковано: {stats['files']} файлов -> {folder}")

    wts_path = folder / "war3map.wts"
    wts = LocaleStrings.from_file(wts_path) if wts_path.exists() else None

    game = GameData(data_dir, fast=fast)
    cache: dict[str, BaseTable] = {}
    recovered_files: dict[str, ObjectFile] = {}
    for kind, wefile in WE_FILES.items():
        path = folder / wefile
        if not path.exists():
            continue
        source = read_object_file(path.read_bytes(), is_level_file(wefile))
        if kind not in cache:
            cache[kind] = BaseTable.load(kind, game)
        base = cache[kind]
        recovered, stats_obj = recover_object_file(source, base, wts, BaseIndex(base))
        if kind == "abilities":
            _restore_ability_flags(recovered, cache, recovered_files, game, result)
        recovered_files[kind] = recovered
        path.write_bytes(write_object_file(recovered, is_level_file(wefile)))
        result.object_stats[wefile] = stats_obj.report()
        log(f"{wefile}: {stats_obj.report()}")

    w3i_path = folder / "war3map.w3i"
    info: MapInfo | None = None
    if w3i_path.exists():
        try:
            info = MapInfo.parse(w3i_path.read_bytes())
        except Exception as exc:  # noqa: BLE001 - битый файл пересобираем
            result.notes.append(f"w3i не разобран: {exc}")
    if info is None:
        info = _default_map_info(map_path.stem)
        result.notes.append("w3i пересобран с нуля")
    map_name = wts.resolve(info.name) if wts is not None else info.name
    if not map_name:
        map_name = map_path.stem
    w3i_path.write_bytes(info.to_bytes())

    if script:
        report = build_script_files(
            folder, rename=rename, split_functions=split_functions, names=names, fast=fast
        )
        if report is None:
            result.notes.append("скрипт: war3map.j не найден")
        else:
            result.notes.append(
                f"скрипт: функций {report.functions}, глобальных переменных {report.globals}, "
                f"блоков {report.blocks}, кодировка {report.encoding}"
            )
            if report.unknown:
                result.notes.append(f"скрипт: неизвестных ExecuteFunc {len(report.unknown)}")
            log(f"Скрипт разобран на {report.blocks} блоков -> war3map.wtg/wct")

    files = sorted(
        path.relative_to(folder).as_posix().replace("/", "\\")
        for path in folder.rglob("*")
        if path.is_file()
    )
    imp.make_import(files).save(folder / "war3map.imp")

    doo_path = folder / "war3mapUnits.doo"
    doo_ok = False
    if doo_path.exists() and doo_path.stat().st_size >= 16:
        raw = doo_path.read_bytes()
        if raw[:4] == b"W3do":
            version = int.from_bytes(raw[4:8], "little", signed=True)
            doo_ok = version in (7, 8)
    if not doo_ok:
        doo_path.write_bytes(make_units_doo(info))
        result.notes.append("war3mapUnits.doo пересобран")

    header = build_map_header(
        map_name,
        info.flags,
        max(1, sum(1 for player in info.players if getattr(player, "type", 1) == 1)),
    )
    packed = pack_folder(folder, out_path, header)
    log(f"Собрано: {packed['files']} файлов, {packed['size']} байт -> {out_path}")
    return result
