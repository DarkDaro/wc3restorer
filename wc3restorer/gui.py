"""Графическая оболочка для Restorer и Deprotector."""

from __future__ import annotations

import json
import os
import queue
import re
import threading
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
except Exception:  # tkinterdnd2 может отсутствовать на другой машине
    DND_FILES = None
    TkinterDnD = None

from .recover.map import restore_map
from .settings import CONFIG_PATH, load_config, save_config
from .xdep import xdep_map

APP_TITLE = "Warcraft III Toolkit"
MAP_TYPES = [("Карты Warcraft III", "*.w3x *.w3m"), ("Все файлы", "*.*")]


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value).expanduser() if value else None


def _first_existing(candidates: list[Path]) -> str:
    for path in candidates:
        if path.exists():
            return str(path)
    return ""


def _default_dictionary() -> str:
    env = _env_path("WC3_TOOLKIT_LISTFILE")
    project = Path(__file__).resolve().parent.parent
    candidates = [env] if env else []
    candidates.extend(
        [
            project / "listfile.txt",
            project / "ListFiles" / "listfile.txt",
            project / "data" / "listfile.txt",
        ]
    )
    return _first_existing(candidates)


def _default_data() -> str:
    env = _env_path("WC3_TOOLKIT_SLK_DATA")
    project = Path(__file__).resolve().parent.parent
    candidates = [env] if env else []
    candidates.extend(
        [
            project / "Data",
            project / "Wc3SLKOpt" / "Data",
            project / "data" / "Data",
        ]
    )
    return _first_existing(candidates)


def _load_names(path: str) -> dict[str, str] | None:
    if not path:
        return None
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("JSON имён должен быть объектом: исходное имя -> новое имя")
    return {str(key): str(value) for key, value in data.items()}


class BaseTab(ctk.CTkFrame):
    title = ""
    output_suffix = "_out"

    def __init__(self, master, app: "ToolkitApp"):
        super().__init__(master)
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.body = ctk.CTkScrollableFrame(self)
        self.body.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)
        self.body.grid_columnconfigure(1, weight=1)
        self.row = 0
        self.options: dict[str, ctk.BooleanVar] = {}
        self.history_prefix = self.title.lower()
        self.map_var = ctk.StringVar()
        self.out_var = ctk.StringVar()
        self.workdir_var = ctk.StringVar()
        self.dictionary_var = ctk.StringVar(value=_default_dictionary())
        self._build_common()

    def _label(self, text: str) -> ctk.CTkLabel:
        return ctk.CTkLabel(self.body, text=text, anchor="w", width=150)

    def _add_section(self, text: str) -> None:
        label = ctk.CTkLabel(
            self.body,
            text=text,
            anchor="w",
            font=ctk.CTkFont(size=15, weight="bold"),
        )
        label.grid(row=self.row, column=0, columnspan=5, sticky="ew", pady=(14, 4))
        self.row += 1

    @staticmethod
    def _select_all(entry: ctk.CTkEntry) -> str:
        entry.select_range(0, "end")
        entry.icursor("end")
        return "break"

    @staticmethod
    def _copy(entry: ctk.CTkEntry) -> str:
        target = getattr(entry, "_entry", entry)
        text = target.selection_get() if target.selection_present() else target.get()
        target.clipboard_clear()
        target.clipboard_append(text)
        return "break"

    @staticmethod
    def _cut(entry: ctk.CTkEntry) -> str:
        target = getattr(entry, "_entry", entry)
        text = target.selection_get() if target.selection_present() else target.get()
        target.clipboard_clear()
        target.clipboard_append(text)
        if target.selection_present():
            target.delete("sel.first", "sel.last")
        else:
            target.delete(0, "end")
        return "break"

    @staticmethod
    def _paste(entry: ctk.CTkEntry) -> str:
        target = getattr(entry, "_entry", entry)
        try:
            text = target.clipboard_get()
        except tk.TclError:
            return "break"
        if target.selection_present():
            target.delete("sel.first", "sel.last")
        target.insert(target.index("insert"), text)
        return "break"

    @staticmethod
    def _delete_selection(entry: ctk.CTkEntry) -> str:
        target = getattr(entry, "_entry", entry)
        if target.selection_present():
            target.delete("sel.first", "sel.last")
        elif target.index("insert") < target.index("end"):
            target.delete(target.index("insert"))
        return "break"

    def _bind_editing(self, entry: ctk.CTkEntry) -> None:
        target = getattr(entry, "_entry", entry)
        target.bind("<Control-a>", lambda _event: self._select_all(entry))
        target.bind("<Control-A>", lambda _event: self._select_all(entry))
        target.bind("<Delete>", lambda _event: self._delete_selection(entry))
        target.bind("<Control-c>", lambda _event: self._copy(entry))
        target.bind("<Control-C>", lambda _event: self._copy(entry))
        target.bind("<Control-v>", lambda _event: self._paste(entry))
        target.bind("<Control-V>", lambda _event: self._paste(entry))
        target.bind("<Control-x>", lambda _event: self._cut(entry))
        target.bind("<Control-X>", lambda _event: self._cut(entry))

    def _add_path_row(
        self,
        text: str,
        var: ctk.StringVar,
        kind: str,
        history_key: str | None = None,
    ) -> ctk.CTkEntry:
        self._label(text).grid(row=self.row, column=0, sticky="w", pady=3)
        entry = ctk.CTkEntry(self.body, textvariable=var, state="normal")
        entry.grid(row=self.row, column=1, sticky="ew", padx=6, pady=3)
        self._bind_editing(entry)
        button = ctk.CTkButton(
            self.body,
            text="Обзор…",
            width=90,
            command=lambda: self._browse(var, kind, key),
        )
        button.grid(row=self.row, column=2, sticky="e", padx=(0, 4), pady=3)
        key = history_key or f"{self.history_prefix}.{kind}"
        history = ctk.CTkButton(
            self.body,
            text="▼",
            width=30,
            fg_color="gray30",
            hover_color="gray40",
            command=lambda: self._show_history(var, key),
        )
        history.grid(row=self.row, column=3, sticky="e", padx=(0, 4), pady=3)
        clear = ctk.CTkButton(
            self.body,
            text="×",
            width=32,
            fg_color="gray30",
            hover_color="gray40",
            command=lambda: var.set(""),
        )
        clear.grid(row=self.row, column=4, sticky="e", padx=(0, 4), pady=3)
        entry.bind("<FocusOut>", lambda _event: self._remember(var, key))
        entry.bind("<Return>", lambda _event: self._remember(var, key))
        self.row += 1
        return entry

    def _remember(self, var: ctk.StringVar, key: str) -> None:
        value = var.get().strip()
        if value and Path(value).exists():
            self.app.remember_path(key, value)

    def _show_history(self, var: ctk.StringVar, key: str) -> None:
        values = self.app.history(key)
        if not values:
            return
        menu = tk.Menu(self, tearoff=0)
        for value in values:
            menu.add_command(
                label=value,
                command=lambda selected=value: var.set(selected),
            )
        try:
            menu.tk_popup(self.winfo_pointerx(), self.winfo_pointery())
        finally:
            menu.grab_release()

    def _add_checkbox(self, key: str, text: str, default: bool = False) -> None:
        var = ctk.BooleanVar(value=default)
        self.options[key] = var
        box = ctk.CTkCheckBox(self.body, text=text, variable=var)
        box.grid(row=self.row, column=1, columnspan=4, sticky="w", padx=6, pady=2)
        self.row += 1

    def _build_common(self) -> None:
        self._add_section("Вход и выход")
        self.map_entry = self._add_path_row(
            "Карта .w3x", self.map_var, "map", f"{self.history_prefix}.map"
        )
        self._add_path_row("Результат", self.out_var, "save", f"{self.history_prefix}.out")
        self._add_path_row(
            "Рабочая папка", self.workdir_var, "dir", f"{self.history_prefix}.workdir"
        )
        self._add_path_row(
            "Словарь имён", self.dictionary_var, "open", f"{self.history_prefix}.dictionary"
        )

    def _browse(self, var: ctk.StringVar, kind: str, key: str) -> None:
        if kind == "map":
            path = filedialog.askopenfilename(title="Выберите карту", filetypes=MAP_TYPES)
            if path:
                var.set(path)
                self._remember(var, key)
                if not self.out_var.get().strip():
                    self.out_var.set(str(Path(path).with_name(Path(path).stem + self.output_suffix + ".w3x")))
        elif kind == "save":
            path = filedialog.asksaveasfilename(
                title="Куда сохранить карту",
                defaultextension=".w3x",
                filetypes=MAP_TYPES,
            )
            if path:
                var.set(path)
                self._remember(var, key)
        elif kind == "dir":
            path = filedialog.askdirectory(title="Выберите папку")
            if path:
                var.set(path)
                self._remember(var, key)
        elif kind == "open":
            path = filedialog.askopenfilename(
                title="Выберите файл",
                filetypes=[("Текст и JSON", "*.txt *.json"), ("Все файлы", "*.*")],
            )
            if path:
                var.set(path)
                self._remember(var, key)

    def set_map(self, path: str) -> None:
        self.map_var.set(path)
        self.app.remember_path(f"{self.history_prefix}.map", path)
        if not self.out_var.get().strip():
            self.out_var.set(str(Path(path).with_name(Path(path).stem + self.output_suffix + ".w3x")))

    def _check_common(self) -> bool:
        map_path = Path(self.map_var.get().strip())
        if not map_path.is_file():
            messagebox.showerror("Ошибка", "Выберите существующий файл карты .w3x или .w3m.")
            return False
        out_path = Path(self.out_var.get().strip())
        if not out_path.name:
            messagebox.showerror("Ошибка", "Укажите путь к результату.")
            return False
        dictionary = self.dictionary_var.get().strip()
        if dictionary and not Path(dictionary).is_file():
            messagebox.showerror("Ошибка", "Файл словаря не найден.")
            return False
        workdir = self.workdir_var.get().strip()
        if workdir and not Path(workdir).is_dir():
            messagebox.showerror("Ошибка", "Рабочая папка не найдена.")
            return False
        if out_path.exists() and not messagebox.askyesno(
            "Перезаписать?",
            f"Файл уже существует:\n{out_path}\n\nПерезаписать его?",
        ):
            return False
        return True

    def _dictionary(self) -> list[str] | None:
        path = self.dictionary_var.get().strip()
        return [path] if path else None

    def apply_state(self, state: dict) -> None:
        self.map_var.set(str(state.get("map") or ""))
        self.out_var.set(str(state.get("out") or ""))
        self.workdir_var.set(str(state.get("workdir") or ""))
        if "dictionary" in state:
            self.dictionary_var.set(str(state.get("dictionary") or ""))
        for key, var in self.options.items():
            if key in state:
                var.set(bool(state[key]))

    def state(self) -> dict:
        result = {
            "map": self.map_var.get().strip(),
            "out": self.out_var.get().strip(),
            "workdir": self.workdir_var.get().strip(),
            "dictionary": self.dictionary_var.get().strip(),
        }
        for key, var in self.options.items():
            result[key] = bool(var.get())
        return result

    def run(self) -> None:
        raise NotImplementedError


class RestorerTab(BaseTab):
    title = "Restorer"
    output_suffix = "_restored"

    def __init__(self, master, app: "ToolkitApp"):
        self.data_var = ctk.StringVar(value=_default_data())
        self.names_var = ctk.StringVar()
        super().__init__(master, app)
        self._add_section("Данные игры")
        self._add_path_row("Папка SLK", self.data_var, "dir", "restorer.data")
        self._add_path_row("JSON имён", self.names_var, "open", "restorer.names")
        self._add_section("Параметры восстановления")
        self._add_checkbox("script", "Восстанавливать скрипт в WTG/WCT")
        self._add_checkbox("split_functions", "Разбивать функции на отдельные триггеры")
        self._add_checkbox("no_rename", "Не переименовывать функции и переменные")
        self._add_run_button()

    def apply_state(self, state: dict) -> None:
        super().apply_state(state)
        self.data_var.set(str(state.get("data") or ""))
        self.names_var.set(str(state.get("names") or ""))

    def state(self) -> dict:
        result = super().state()
        result["data"] = self.data_var.get().strip()
        result["names"] = self.names_var.get().strip()
        return result

    def _add_run_button(self) -> None:
        button = ctk.CTkButton(
            self.body,
            text="Восстановить карту",
            height=38,
            command=self.run,
        )
        button.grid(row=self.row, column=0, columnspan=5, sticky="ew", padx=4, pady=(18, 8))
        self.row += 1

    def run(self) -> None:
        if not self._check_common():
            return
        data = Path(self.data_var.get().strip())
        if not data.is_dir():
            messagebox.showerror("Ошибка", "Для Restorer нужна папка SLK-данных игры.")
            return
        names_path = self.names_var.get().strip()
        try:
            names = _load_names(names_path)
        except Exception as error:
            messagebox.showerror("Ошибка JSON", str(error))
            return
        map_path = Path(self.map_var.get().strip())
        out_path = Path(self.out_var.get().strip())
        workdir = Path(self.workdir_var.get().strip()) if self.workdir_var.get().strip() else None
        dictionaries = self._dictionary()
        script = self.options["script"].get()
        split_functions = self.options["split_functions"].get()
        rename = not self.options["no_rename"].get()

        self.app.start_job(
            "Restorer",
            lambda log: restore_map(
                map_path,
                out_path,
                data,
                workdir,
                dictionaries,
                script=script,
                rename=rename,
                split_functions=split_functions,
                names=names,
                log=log,
            ),
        )


class DeprotectorTab(BaseTab):
    title = "Deprotector"
    output_suffix = "_deprotected"

    def __init__(self, master, app: "ToolkitApp"):
        super().__init__(master, app)
        self._add_section("Параметры депротекции")
        self._add_checkbox("no_inline", "Не встраивать функции (для больших карт)", True)
        self._add_checkbox("no_scan", "Не сканировать модели и ассеты")
        self._add_checkbox("keep_als", "Оставить (attributes)/(listfile)/(signature)")
        self._add_checkbox("no_patch_w3i", "Не править последний 0xFF в w3i")
        self._add_checkbox("no_imp", "Не пересобирать war3map.imp")
        self._add_checkbox("no_script", "Не пересобирать WTG/WCT")
        self._add_checkbox("rename_reserved", "Переименовать reserved-функции")
        self._add_checkbox("rename_globals", "Переименовать глобалы в typeNN")
        self._add_checkbox("no_indent", "Не форматировать отступы в WCT")
        self._add_checkbox("no_doo", "Не пересобирать war3mapUnits.doo")
        self._add_checkbox("no_dummy_doo", "Не создавать пустой doo без позиций")
        self._add_checkbox("listfile", "Добавить (listfile) в архив")
        self._add_run_button()

    def _add_run_button(self) -> None:
        button = ctk.CTkButton(
            self.body,
            text="Депротектить карту",
            height=38,
            command=self.run,
        )
        button.grid(row=self.row, column=0, columnspan=5, sticky="ew", padx=4, pady=(18, 8))
        self.row += 1

    def run(self) -> None:
        if not self._check_common():
            return
        map_path = Path(self.map_var.get().strip())
        out_path = Path(self.out_var.get().strip())
        workdir = Path(self.workdir_var.get().strip()) if self.workdir_var.get().strip() else None
        dictionaries = self._dictionary()
        scan = not self.options["no_scan"].get()
        delete_als = not self.options["keep_als"].get()
        patch_w3i = not self.options["no_patch_w3i"].get()
        build_imp = not self.options["no_imp"].get()
        recover_script = not self.options["no_script"].get()
        inline = not self.options["no_inline"].get()
        rename_reserved = self.options["rename_reserved"].get()
        rename_globals = self.options["rename_globals"].get()
        indent = not self.options["no_indent"].get()
        build_doo = not self.options["no_doo"].get()
        dummy_doo = not self.options["no_dummy_doo"].get()
        listfile = self.options["listfile"].get()

        self.app.start_job(
            "Deprotector",
            lambda log: xdep_map(
                map_path,
                out_path,
                workdir,
                dictionaries,
                scan=scan,
                delete_als=delete_als,
                patch_w3i=patch_w3i,
                build_imp=build_imp,
                recover_script=recover_script,
                inline=inline,
                rename_reserved=rename_reserved,
                rename_globals=rename_globals,
                indent=indent,
                build_doo=build_doo,
                dummy_doo=dummy_doo,
                listfile=listfile,
                log=log,
            ),
        )


if TkinterDnD is not None:
    class _Root(ctk.CTk, TkinterDnD.DnDWrapper):
        def __init__(self, *args, **kwargs):
            ctk.CTk.__init__(self, *args, **kwargs)
            self.TkdndVersion = TkinterDnD._require(self)
else:
    class _Root(ctk.CTk):
        pass


class ToolkitApp(_Root):
    def __init__(self):
        self.settings = load_config()
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1100x820")
        self.minsize(900, 650)
        theme = str(self.settings.get("gui", {}).get("theme", "dark")).lower()
        if theme not in {"dark", "light"}:
            theme = "dark"
        ctk.set_appearance_mode(theme)
        ctk.set_default_color_theme("blue")

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self.grid_rowconfigure(3, weight=0)

        header = ctk.CTkFrame(self, corner_radius=0)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(0, weight=1)
        title = ctk.CTkLabel(
            header,
            text="Warcraft III Toolkit",
            font=ctk.CTkFont(size=22, weight="bold"),
        )
        title.grid(row=0, column=0, sticky="w", padx=16, pady=(12, 0))
        subtitle = ctk.CTkLabel(
            header,
            text="Restorer и Deprotector в одном окне. Карту можно перетащить в приложение.",
            text_color="gray70",
        )
        subtitle.grid(row=1, column=0, sticky="w", padx=16, pady=(0, 12))
        right = ctk.CTkFrame(header, fg_color="transparent")
        right.grid(row=0, column=1, rowspan=2, sticky="e", padx=16, pady=10)
        self.theme_box = ctk.CTkOptionMenu(
            right,
            values=["Тёмная", "Светлая"],
            width=120,
            command=self._change_theme,
        )
        self.theme_box.pack(side="left", padx=(0, 8))
        self.theme_box.set("Светлая" if theme == "light" else "Тёмная")
        ctk.CTkButton(
            right,
            text="Сохранить",
            width=100,
            command=self.save_settings,
        ).pack(side="left")

        self.tabview = ctk.CTkTabview(self)
        self.tabview.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 6))
        self.tabs: dict[str, BaseTab] = {}
        for name, tab_class in (("Restorer", RestorerTab), ("Deprotector", DeprotectorTab)):
            frame = self.tabview.add(name)
            frame.grid_rowconfigure(0, weight=1)
            frame.grid_columnconfigure(0, weight=1)
            tab = tab_class(frame, self)
            tab.grid(row=0, column=0, sticky="nsew")
            self.tabs[name] = tab

        controls = ctk.CTkFrame(self)
        controls.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 4))
        controls.grid_columnconfigure(0, weight=1)
        self.status = ctk.CTkLabel(controls, text="Готово", anchor="w")
        self.status.grid(row=0, column=0, sticky="ew", padx=8, pady=(6, 2))
        self.progress = ctk.CTkProgressBar(controls, mode="indeterminate")
        self.progress.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 6))
        self.progress.set(0)
        self.clear_button = ctk.CTkButton(
            controls, text="Очистить журнал", width=130, command=self.clear_log
        )
        self.clear_button.grid(row=0, column=1, rowspan=2, padx=8, pady=6)

        self.log = ctk.CTkTextbox(self, height=150, wrap="word")
        self.log.grid(row=3, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self.log.configure(state="disabled")

        self._apply_settings()
        self._restore_geometry()
        self.bind_all("<Control-s>", lambda _event: self.save_settings())
        self.bind_all("<Control-Key-1>", lambda _event: self._goto_tab("Restorer"))
        self.bind_all("<Control-Key-2>", lambda _event: self._goto_tab("Deprotector"))

        self._queue: queue.Queue = queue.Queue()
        self._busy = False
        self._last_output: Path | None = None
        self._dnd_ready = False
        if TkinterDnD is not None and getattr(self, "TkdndVersion", None):
            try:
                self.drop_target_register(DND_FILES)
                self.dnd_bind("<<Drop>>", self._on_drop)
                self._dnd_ready = True
            except Exception:
                self._dnd_ready = False
        if self._dnd_ready:
            self._register_drop_targets()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._poll)

    def _change_theme(self, value: str) -> None:
        theme = "light" if value == "Светлая" else "dark"
        ctk.set_appearance_mode(theme)
        self.settings.setdefault("gui", {})["theme"] = theme
        self.save_settings(show=False)

    def _apply_settings(self) -> None:
        for name, tab in self.tabs.items():
            section = self.settings.get(name.lower(), {})
            if isinstance(section, dict):
                tab.apply_state(section)
        last_tab = str(self.settings.get("gui", {}).get("last_tab") or "Restorer")
        if last_tab in self.tabs:
            self.tabview.set(last_tab)

    def _collect_settings(self) -> None:
        gui = self.settings.setdefault("gui", {})
        gui["geometry"] = self.geometry()
        gui["last_tab"] = self.tabview.get()
        for name, tab in self.tabs.items():
            self.settings[name.lower()] = tab.state()

    def save_settings(self, show: bool = True) -> None:
        try:
            self._collect_settings()
            path = save_config(self.settings)
        except Exception as error:
            self.append_log(f"Настройки не сохранены: {error}")
            if show:
                messagebox.showerror("Настройки", f"Не удалось сохранить настройки:\n{error}")
            return
        self.status.configure(text=f"Настройки сохранены: {path.name}")
        if show:
            self.append_log(f"Настройки сохранены: {CONFIG_PATH}")

    def _restore_geometry(self) -> None:
        geometry = str(self.settings.get("gui", {}).get("geometry") or "")
        match = re.fullmatch(r"(\d+)x(\d+)([+-]\d+)([+-]\d+)", geometry)
        if not match:
            return
        width, height, x, y = (int(value) for value in match.groups())
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()
        width = max(900, min(width, screen_w - 40))
        height = max(650, min(height, screen_h - 90))
        x = max(0, min(x, screen_w - width))
        y = max(0, min(y, screen_h - height))
        self.geometry(f"{width}x{height}+{x}+{y}")

    def history(self, key: str) -> list[str]:
        values = self.settings.get("gui", {}).get("path_history", {}).get(key, [])
        if not isinstance(values, list):
            return []
        return [str(value) for value in values if str(value).strip()]

    def remember_path(self, key: str, value: str) -> None:
        value = value.strip()
        if not value or not Path(value).exists():
            return
        history = self.settings.setdefault("gui", {}).setdefault("path_history", {})
        values = [item for item in history.get(key, []) if str(item).strip()]
        values = [item for item in values if os.path.normcase(item) != os.path.normcase(value)]
        history[key] = [value] + values[:9]

    def _goto_tab(self, name: str) -> None:
        if name in self.tabs:
            self.tabview.set(name)

    def _register_drop_targets(self) -> None:
        for tab in self.tabs.values():
            target = getattr(tab.map_entry, "_entry", tab.map_entry)
            try:
                self.tk.call("tkdnd::drop_target", "register", target._w, DND_FILES)
                target.bind("<<Drop>>", lambda event, t=tab: self._on_drop(event, t))
            except Exception:
                continue

    def _on_drop(self, event, tab: BaseTab | None = None) -> None:
        try:
            paths = self.tk.splitlist(event.data)
        except Exception:
            paths = [event.data]
        for path in paths:
            candidate = Path(path.strip("{}"))
            if candidate.suffix.lower() in {".w3x", ".w3m"}:
                target = tab or self.tabs.get(self.tabview.get())
                if target:
                    target.set_map(str(candidate))
                return

    def _on_close(self) -> None:
        if self._busy and not messagebox.askyesno(
            "Идёт работа", "Операция ещё выполняется. Закрыть окно?"
        ):
            return
        self.save_settings(show=False)
        self.destroy()

    def append_log(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text.rstrip() + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def clear_log(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def start_job(self, name: str, runner) -> None:
        if self._busy:
            messagebox.showinfo("Подождите", "Сейчас уже выполняется другая операция.")
            return
        self._busy = True
        self._last_output = None
        self.status.configure(text=f"{name}: выполняется…")
        self.progress.start()
        self.append_log(f"=== {name} ===")
        thread = threading.Thread(target=self._worker, args=(runner,), daemon=True)
        thread.start()

    def _worker(self, runner) -> None:
        try:
            result = runner(lambda text: self._queue.put(("log", str(text))))
            self._queue.put(("done", result))
        except Exception as error:
            self._queue.put(("error", (error, traceback.format_exc())))

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "log":
                    self.append_log(payload)
                elif kind == "done":
                    self._finish(payload)
                elif kind == "error":
                    error, details = payload
                    self._fail(error, details)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(100, self._poll)

    def _finish(self, result) -> None:
        self._busy = False
        self.progress.stop()
        self.progress.set(0)
        output = getattr(result, "output", None)
        if output is not None:
            self._last_output = Path(output)
            self.status.configure(text=f"Готово: {output}")
            self.append_log(f"Результат: {output}")
            tab = self.tabs.get(self.tabview.get())
            if tab is not None:
                self.remember_path(f"{tab.history_prefix}.out", str(output))
        else:
            self.status.configure(text="Готово")
            self.append_log("Готово.")
        for note in getattr(result, "notes", []) or []:
            self.append_log(f"Примечание: {note}")

    def _fail(self, error: Exception, details: str) -> None:
        self._busy = False
        self.progress.stop()
        self.progress.set(0)
        self.status.configure(text=f"Ошибка: {error}")
        self.append_log(details)
        messagebox.showerror("Ошибка", str(error))


def main() -> int:
    app = ToolkitApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
