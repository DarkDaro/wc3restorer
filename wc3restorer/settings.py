"""Настройки Warcraft III Toolkit.

Файл лежит рядом с проектом при запуске из исходников и рядом с exe при
сборке. Это позволяет переносить программу вместе с настройками, не
записывая их внутрь архива или установочного каталога Python.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import threading
from pathlib import Path

_CFG_LOCK = threading.RLock()


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


CONFIG_PATH = app_dir() / "wc3toolkit_config.json"


DEFAULT_CONFIG = {
    "gui": {
        "theme": "dark",
        "geometry": "",
        "last_tab": "Restorer",
        "show_log": True,
        "clear_log_on_run": True,
        "confirm_overwrite": True,
        "open_output_folder": False,
        "path_history": {},
    },
    "restorer": {
        "map": "",
        "out": "",
        "workdir": "",
        "data": "",
        "names": "",
        "script": False,
        "split_functions": False,
        "no_rename": False,
        "fast": False,
    },
    "deprotector": {
        "map": "",
        "out": "",
        "workdir": "",
        "no_inline": True,
        "no_scan": False,
        "keep_als": False,
        "no_patch_w3i": False,
        "no_imp": False,
        "no_script": False,
        "rename_reserved": False,
        "rename_globals": False,
        "no_indent": False,
        "no_doo": False,
        "no_dummy_doo": False,
        "listfile": False,
        "fast": False,
    },
}


def _merge(base: dict, extra: dict) -> dict:
    result = copy.deepcopy(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


def load_config(path: str | Path | None = None, on_error=None) -> dict:
    target = Path(path) if path else CONFIG_PATH
    if not target.exists():
        return copy.deepcopy(DEFAULT_CONFIG)
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception as error:
        if on_error is not None:
            on_error(f"Файл настроек не прочитан ({target}): {error}")
        return copy.deepcopy(DEFAULT_CONFIG)
    if not isinstance(data, dict):
        if on_error is not None:
            on_error(f"Файл настроек повреждён ({target}): ожидался объект JSON.")
        return copy.deepcopy(DEFAULT_CONFIG)
    return _merge(DEFAULT_CONFIG, data)


def save_config(config: dict, path: str | Path | None = None) -> Path:
    target = Path(path) if path else CONFIG_PATH
    payload = json.dumps(config, indent=2, ensure_ascii=False).encode("utf-8")
    tmp = str(target) + ".tmp"
    with _CFG_LOCK:
        old = None
        if target.exists():
            try:
                old = target.read_bytes()
            except OSError:
                old = None
        try:
            with open(tmp, "wb") as handle:
                handle.write(payload)
                handle.flush()
                try:
                    os.fsync(handle.fileno())
                except OSError:
                    pass
            os.replace(tmp, target)
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.replace(tmp, tmp + ".failed")
            except OSError:
                pass
            raise
        if old is not None:
            try:
                Path(str(target) + ".bak").write_bytes(old)
            except OSError:
                pass
    return target
