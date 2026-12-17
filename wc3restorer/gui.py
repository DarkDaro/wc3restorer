"""Графическая оболочка для Restorer, Deprotector и настроек."""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import sys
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

from . import __version__
from .recover.map import restore_map
from .settings import CONFIG_PATH, load_config, save_config
from .xdep import xdep_map

APP_TITLE = "Warcraft III Toolkit"
MAP_TYPES = [("Карты Warcraft III", "*.w3x *.w3m"), ("Все файлы", "*.*")]

# Цвета в формате CustomTkinter: (светлая тема, тёмная тема).
COLORS = {
    "window": ("#ffffff", "#1e1e1e"),
    "sidebar": ("#f3f3f3", "#252526"),
    "panel_header": ("#f3f3f3", "#252526"),
    "input": ("#ffffff", "#3c3c3c"),
    "input_border": ("#8a8a8a", "#7a7a7a"),
    "border": ("#e0e0e0", "#333333"),
    "text": ("#333333", "#cccccc"),
    "text_strong": ("#1f1f1f", "#f3f3f3"),
    "muted": ("#616161", "#9d9d9d"),
    "accent": ("#005fb8", "#0e639c"),
    "accent_hover": ("#0258a8", "#1177bb"),
    "accent_text": ("#ffffff", "#ffffff"),
    "button": ("#e5e5e5", "#3a3d41"),
    "button_hover": ("#d5d5d5", "#45494e"),
    "button_text": ("#333333", "#cccccc"),
    "button_disabled": ("#d4d4d4", "#2d2f33"),
    "button_disabled_text": ("#474747", "#b0b0b0"),
    "nav_active": ("#e4e6f1", "#37373d"),
    "nav_hover": ("#e8e8e8", "#2a2d2e"),
    "focus": ("#005fb8", "#4daafc"),
    "status": ("#0066b8", "#0066b8"),
    "status_text": ("#ffffff", "#ffffff"),
    "status_hover": ("#1a74c7", "#1a74c7"),
    "status_track": ("#2b7bc4", "#2b7bc4"),
    "log": ("#ffffff", "#1e1e1e"),
    "scrollbar": ("#c1c1c1", "#4f4f4f"),
    "scrollbar_hover": ("#a8a8a8", "#686868"),
    "error": ("#b3261e", "#f14c4c"),
    "success": ("#1f6f43", "#4ec9b0"),
}

THEME_LABELS = {"dark": "Тёмная", "light": "Светлая", "system": "Системная"}
LABEL_THEMES = {label: code for code, label in THEME_LABELS.items()}

PAGE_INFO = {
    "Restorer": (
        "Restorer",
        "Восстановление карты по SLK-данным игры.",
    ),
    "Deprotector": (
        "Deprotector",
        "Депротекция карты по схеме X-deprotect.",
    ),
    "Настройки": (
        "Настройки",
        "Оформление, поведение, обслуживание и файл конфигурации.",
    ),
}

_FONT_CACHE: dict[tuple[str, int, str], ctk.CTkFont] = {}


class _Tooltip:
    """Всплывающая подсказка рядом с виджетом при наведении."""

    DELAY_MS = 350

    def __init__(self, text: str):
        self.text = text
        self._widget = None
        self._tip: tk.Toplevel | None = None
        self._after_id = None

    def attach(self, widget):
        self._widget = widget
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<Destroy>", self._on_destroy, add="+")
        return widget

    def _schedule(self, _event=None) -> None:
        self._cancel()
        widget = self._widget
        if widget is None:
            return
        try:
            if not widget.winfo_exists():
                return
            self._after_id = widget.after(self.DELAY_MS, self._show)
        except tk.TclError:
            pass

    def _cancel(self) -> None:
        if self._after_id is not None and self._widget is not None:
            try:
                self._widget.after_cancel(self._after_id)
            except tk.TclError:
                pass
        self._after_id = None

    def _show(self) -> None:
        self._after_id = None
        if self._tip is not None or self._widget is None:
            return
        widget = self._widget
        try:
            if not widget.winfo_exists():
                return
            x = widget.winfo_rootx() + 8
            y = widget.winfo_rooty() + widget.winfo_height() + 6
            tip = tk.Toplevel(widget)
            tip.wm_overrideredirect(True)
            try:
                tip.attributes("-topmost", True)
            except tk.TclError:
                pass
            tip.configure(bg=_resolve_color(COLORS["border"]))
            label = tk.Label(
                tip,
                text=self.text,
                justify="left",
                wraplength=340,
                bg=_resolve_color(COLORS["sidebar"]),
                fg=_resolve_color(COLORS["text"]),
                font=("Segoe UI", 9),
                padx=8,
                pady=5,
            )
            label.pack(padx=1, pady=1)
            tip.update_idletasks()
            width = tip.winfo_reqwidth()
            height = tip.winfo_reqheight()
            screen_w = widget.winfo_screenwidth()
            screen_h = widget.winfo_screenheight()
            x = max(4, min(x, screen_w - width - 4))
            if y + height > screen_h - 4:
                y = max(4, widget.winfo_rooty() - height - 6)
            tip.geometry(f"+{x}+{y}")
            self._tip = tip
        except tk.TclError:
            self._tip = None

    def _hide(self, _event=None) -> None:
        self._cancel()
        if self._tip is not None:
            try:
                self._tip.destroy()
            except tk.TclError:
                pass
            self._tip = None

    def _on_destroy(self, event) -> None:
        if event.widget is self._widget:
            self._hide()


def _tip(widget, text: str):
    if text:
        widget._tooltip = _Tooltip(text).attach(widget)
    return widget


def _font(size: int = 13, weight: str = "normal", family: str = "Segoe UI") -> ctk.CTkFont:
    key = (family, size, weight)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = ctk.CTkFont(family=family, size=size, weight=weight)
    return _FONT_CACHE[key]


def _mono(size: int = 12) -> ctk.CTkFont:
    return _font(size=size, family="Consolas")


def _button(
    parent,
    text: str,
    command,
    *,
    primary: bool = False,
    width: int = 100,
    height: int = 32,
    font=None,
    tooltip: str | None = None,
) -> ctk.CTkButton:
    normal_fg = COLORS["accent"] if primary else COLORS["button"]
    normal_hover = COLORS["accent_hover"] if primary else COLORS["button_hover"]
    button = ctk.CTkButton(
        parent,
        text=text,
        command=command,
        width=width,
        height=height,
        corner_radius=2,
        border_width=0,
        fg_color=normal_fg,
        hover_color=normal_hover,
        text_color=COLORS["accent_text"] if primary else COLORS["button_text"],
        text_color_disabled=COLORS["button_disabled_text"],
        font=font or _font(13),
    )
    button._normal_fg_color = normal_fg
    button._normal_hover_color = normal_hover
    if tooltip:
        _tip(button, tooltip)
    return button


def _resolve_color(color) -> str:
    if isinstance(color, tuple):
        return color[0] if ctk.get_appearance_mode().lower() == "light" else color[1]
    return color


def _drop_from_tab(widget) -> None:
    for child in widget.winfo_children():
        try:
            child.configure(takefocus=0)
        except Exception:
            pass
        _drop_from_tab(child)


def _bind_activation(widget, action, keys=("<Return>", "<space>")) -> None:
    tk.Frame.configure(widget, takefocus=1)
    _drop_from_tab(widget)

    def handler(_event=None):
        try:
            state = str(widget.cget("state")).lower()
        except Exception:
            state = "normal"
        if state != "disabled":
            action()
        return "break"

    for sequence in keys:
        tk.Misc.bind(widget, sequence, handler, add="+")


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent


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
    project = _project_root()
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
    project = _project_root()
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
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.body = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_button_color=COLORS["scrollbar"],
            scrollbar_button_hover_color=COLORS["scrollbar_hover"],
        )
        self.body.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.body.grid_columnconfigure(1, weight=1)
        self.row = 0
        self.options: dict[str, ctk.BooleanVar] = {}
        self.history_prefix = self.title.lower()
        self.map_var = ctk.StringVar()
        self.out_var = ctk.StringVar()
        self.workdir_var = ctk.StringVar()
        self.dictionary_var = ctk.StringVar(value=_default_dictionary())
        self._build_common()

    def _label(self, text: str, *, muted: bool = False) -> ctk.CTkLabel:
        return ctk.CTkLabel(
            self.body,
            text=text,
            anchor="w",
            width=150,
            text_color=COLORS["muted"] if muted else COLORS["text"],
            font=_font(13),
        )

    def _add_section(self, text: str, description: str = "") -> None:
        block = ctk.CTkFrame(self.body, fg_color="transparent", corner_radius=0)
        block.grid(row=self.row, column=0, columnspan=5, sticky="ew", pady=(18 if self.row else 0, 10))
        block.grid_columnconfigure(0, weight=1)
        title = ctk.CTkLabel(
            block,
            text=text,
            anchor="w",
            text_color=COLORS["text_strong"],
            font=_font(13, "bold"),
        )
        title.grid(row=0, column=0, sticky="w")
        if description:
            note = ctk.CTkLabel(
                block,
                text=description,
                anchor="w",
                justify="left",
                text_color=COLORS["muted"],
                font=_font(12),
            )
            note.grid(row=1, column=0, sticky="w", pady=(2, 0))
        line = ctk.CTkFrame(block, height=1, fg_color=COLORS["border"], corner_radius=0)
        line.grid(row=2, column=0, sticky="ew", pady=(8, 0))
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
        target.bind(
            "<FocusIn>",
            lambda _event: entry.configure(border_color=COLORS["focus"]),
            add="+",
        )
        target.bind(
            "<FocusOut>",
            lambda _event: entry.configure(border_color=COLORS["input_border"]),
            add="+",
        )

    def _add_path_row(
        self,
        text: str,
        var: ctk.StringVar,
        kind: str,
        history_key: str | None = None,
    ) -> ctk.CTkEntry:
        self._label(text).grid(row=self.row, column=0, sticky="w", pady=4, padx=(0, 10))
        entry = ctk.CTkEntry(
            self.body,
            textvariable=var,
            state="normal",
            height=32,
            corner_radius=2,
            border_width=1,
            fg_color=COLORS["input"],
            border_color=COLORS["input_border"],
            text_color=COLORS["text"],
            font=_font(13),
        )
        entry.grid(row=self.row, column=1, sticky="ew", padx=(0, 6), pady=4)
        self._bind_editing(entry)
        hints = {
            "map": "Путь к исходной карте .w3x или .w3m. Файл читается только для чтения.",
            "save": "Путь, куда сохранить готовую карту. Исходная карта не перезаписывается.",
            "dir": "Папка для распакованных файлов. Если поле пустое, используется временная папка.",
            "open": "Файл списка имён MPQ (listfile) или JSON с соответствиями имён.",
        }
        _tip(entry, hints.get(kind, "Путь к файлу или папке. Можно перетащить карту .w3x/.w3m в поле карты."))
        key = history_key or f"{self.history_prefix}.{kind}"

        def browse() -> None:
            self._browse(var, kind, key)

        def show_history() -> None:
            self._show_history(var, key)

        def clear_value() -> None:
            var.set("")

        button = _button(
            self.body,
            "Обзор…",
            browse,
            width=84,
            height=32,
            tooltip="Открыть диалог выбора файла или папки для этого поля.",
        )
        button.grid(row=self.row, column=2, sticky="e", padx=(0, 6), pady=4)
        self.app.register_focusable(button, action=browse, parent_bg=COLORS["window"])
        history = _button(
            self.body,
            "▼",
            show_history,
            width=32,
            height=32,
            tooltip="Показать недавние пути для этого поля.",
        )
        history.grid(row=self.row, column=3, sticky="e", padx=(0, 6), pady=4)
        self.app.register_focusable(history, action=show_history, parent_bg=COLORS["window"])
        clear = _button(
            self.body,
            "×",
            clear_value,
            width=32,
            height=32,
            tooltip="Очистить поле.",
        )
        clear.grid(row=self.row, column=4, sticky="e", padx=(0, 4), pady=4)
        self.app.register_focusable(clear, action=clear_value, parent_bg=COLORS["window"])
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
            self.app.show_toast("История путей для этого поля пока пуста.", "info")
            return
        dark = ctk.get_appearance_mode().lower() == "dark"
        menu = tk.Menu(
            self,
            tearoff=0,
            bg="#252526" if dark else "#ffffff",
            fg="#cccccc" if dark else "#333333",
            activebackground="#37373d" if dark else "#e4e6f1",
            activeforeground="#ffffff" if dark else "#1f1f1f",
            disabledforeground="#9d9d9d" if dark else "#616161",
            font=("Segoe UI", 10),
            borderwidth=1,
        )
        for value in values:
            menu.add_command(
                label=value,
                command=lambda selected=value: var.set(selected),
            )
        try:
            menu.tk_popup(self.winfo_pointerx(), self.winfo_pointery())
        finally:
            menu.grab_release()

    def _add_checkbox(
        self, key: str, text: str, default: bool = False, tooltip: str = ""
    ) -> None:
        var = ctk.BooleanVar(value=default)
        self.options[key] = var
        box = ctk.CTkCheckBox(
            self.body,
            text=text,
            variable=var,
            font=_font(13),
            text_color=COLORS["text"],
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            border_color=COLORS["input_border"],
            checkmark_color=COLORS["accent_text"],
            corner_radius=2,
            border_width=1,
            checkbox_width=20,
            checkbox_height=20,
        )
        box.grid(row=self.row, column=1, columnspan=4, sticky="w", padx=6, pady=4)
        if tooltip:
            _tip(box, tooltip)
        self.app.register_focusable(box, action=box.toggle, parent_bg=COLORS["window"])
        self.row += 1

    def _build_common(self) -> None:
        self._add_section(
            "Вход и выход",
            "Исходная карта открывается только для чтения, результат сохраняется отдельным файлом.",
        )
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
            self.app.report_error("Ошибка", "Выберите существующий файл карты .w3x или .w3m.")
            return False
        out_path = Path(self.out_var.get().strip())
        if not out_path.name:
            self.app.report_error("Ошибка", "Укажите путь к результату.")
            return False
        try:
            if map_path.resolve() == out_path.resolve():
                self.app.report_error("Ошибка", "Путь результата совпадает с исходной картой. Выберите другой файл.")
                return False
        except OSError as error:
            self.app.append_log(f"Не удалось сравнить пути: {error}")
        dictionary = self.dictionary_var.get().strip()
        if dictionary and not Path(dictionary).is_file():
            self.app.report_error("Ошибка", "Файл словаря не найден.")
            return False
        workdir = self.workdir_var.get().strip()
        if workdir and not Path(workdir).is_dir():
            self.app.report_error("Ошибка", "Рабочая папка не найдена.")
            return False
        if out_path.exists() and self.app.setting_bool("confirm_overwrite") and not messagebox.askyesno(
            "Перезаписать?",
            f"Файл уже существует:\n{out_path}\n\nПерезаписать его?",
        ):
            self.app.append_log("Операция отменена: файл результата не перезаписан.")
            self.app.status.configure(text="Отменено")
            self.app.show_toast("Операция отменена", "info")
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
        self._add_section(
            "Данные игры",
            "Нужны SLK-файлы Warcraft III и, при желании, JSON с соответствиями имён.",
        )
        self._add_path_row("Папка SLK", self.data_var, "dir", "restorer.data")
        self._add_path_row("JSON имён", self.names_var, "open", "restorer.names")
        self._add_section("Параметры восстановления")
        self._add_checkbox(
            "fast",
            "Быстрый режим (ускоренные скрипты и SLK)",
            tooltip="Ускоренная обработка таблиц SLK и скрипта. Результат тот же, что в стандартном режиме; снимите флажок, чтобы работать по-старому.",
        )
        self._add_checkbox(
            "script",
            "Восстанавливать скрипт в WTG/WCT",
            tooltip="Разобрать war3map.j и пересобрать war3map.wtg и war3map.wct. Без этого файлы триггеров остаются как в исходной карте.",
        )
        self._add_checkbox(
            "split_functions",
            "Разбивать функции на отдельные триггеры",
            tooltip="Каждая функция станет отдельным script-триггером. Дольше и больше блоков в WTG/WCT.",
        )
        self._add_checkbox(
            "no_rename",
            "Не переименовывать функции и переменные",
            tooltip="Оставить исходные имена функций и переменных в восстановленном скрипте.",
        )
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
        button = _button(
            self.body,
            "Восстановить карту",
            self.run,
            primary=True,
            height=38,
            width=220,
            font=_font(13, "bold"),
            tooltip="Проверить поля и запустить восстановление карты. Исходная карта не изменяется.",
        )
        button.grid(row=self.row, column=0, columnspan=5, sticky="ew", padx=4, pady=(22, 8))
        self.app.register_action_button(button)
        self.app.register_focusable(button, action=self.run, parent_bg=COLORS["window"])
        self.row += 1

    def run(self) -> None:
        if not self._check_common():
            return
        data = Path(self.data_var.get().strip())
        if not data.is_dir():
            self.app.report_error("Ошибка", "Для Restorer нужна папка SLK-данных игры.")
            return
        names_path = self.names_var.get().strip()
        try:
            names = _load_names(names_path)
        except Exception as error:
            self.app.report_error("Ошибка JSON", str(error))
            return
        map_path = Path(self.map_var.get().strip())
        out_path = Path(self.out_var.get().strip())
        workdir = Path(self.workdir_var.get().strip()) if self.workdir_var.get().strip() else None
        dictionaries = self._dictionary()
        script = self.options["script"].get()
        split_functions = self.options["split_functions"].get()
        rename = not self.options["no_rename"].get()
        fast = self.options["fast"].get()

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
                fast=fast,
                log=log,
            ),
        )


class DeprotectorTab(BaseTab):
    title = "Deprotector"
    output_suffix = "_deprotected"

    def __init__(self, master, app: "ToolkitApp"):
        super().__init__(master, app)
        self._add_section("Параметры депротекции")
        self._add_checkbox(
            "fast",
            "Быстрый режим (ускоренные скрипты и SLK)",
            tooltip="Ускоренное встраивание функций и переименование глобалов. Результат тот же, что в стандартном режиме; снимите флажок, чтобы работать по-старому.",
        )
        self._add_checkbox(
            "no_inline",
            "Не встраивать функции (для больших карт)",
            True,
            tooltip="Не встраивать короткие функции в места вызова. Включено по умолчанию для больших карт.",
        )
        self._add_checkbox(
            "no_scan",
            "Не сканировать модели и ассеты",
            tooltip="Не сканировать модели и ассеты для восстановления имён файлов MPQ.",
        )
        self._add_checkbox(
            "keep_als",
            "Оставить (attributes)/(listfile)/(signature)",
            tooltip="Не убирать служебные файлы (attributes), (listfile) и (signature) из результата.",
        )
        self._add_checkbox(
            "no_patch_w3i",
            "Не править последний 0xFF в w3i",
            tooltip="Не заменять завершающий маркер 0xFF в war3map.w3i.",
        )
        self._add_checkbox(
            "no_imp",
            "Не пересобирать war3map.imp",
            tooltip="Не пересобирать war3map.imp по фактическому составу карты.",
        )
        self._add_checkbox(
            "no_script",
            "Не пересобирать WTG/WCT",
            tooltip="Не пересобирать war3map.wtg и war3map.wct из скрипта.",
        )
        self._add_checkbox(
            "rename_reserved",
            "Переименовать reserved-функции",
            tooltip="Переименовать служебные функции, чтобы избежать конфликтов имён.",
        )
        self._add_checkbox(
            "rename_globals",
            "Переименовать глобалы в typeNN",
            tooltip="Переименовать глобальные переменные в имена вида typeNN.",
        )
        self._add_checkbox(
            "no_indent",
            "Не форматировать отступы в WCT",
            tooltip="Не добавлять отступы в текст скрипта в war3map.wct.",
        )
        self._add_checkbox(
            "no_doo",
            "Не пересобирать war3mapUnits.doo",
            tooltip="Не пересобирать war3mapUnits.doo из стартовых позиций скрипта.",
        )
        self._add_checkbox(
            "no_dummy_doo",
            "Не создавать пустой doo без позиций",
            tooltip="Не создавать пустой war3mapUnits.doo, если стартовых позиций нет.",
        )
        self._add_checkbox(
            "listfile",
            "Добавить (listfile) в архив",
            tooltip="Добавить служебный файл (listfile) в собранный архив MPQ.",
        )
        self._add_run_button()

    def _add_run_button(self) -> None:
        button = _button(
            self.body,
            "Депротектить карту",
            self.run,
            primary=True,
            height=38,
            width=220,
            font=_font(13, "bold"),
            tooltip="Проверить поля и запустить депротекцию карты по схеме X-deprotect.",
        )
        button.grid(row=self.row, column=0, columnspan=5, sticky="ew", padx=4, pady=(22, 8))
        self.app.register_action_button(button)
        self.app.register_focusable(button, action=self.run, parent_bg=COLORS["window"])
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
        fast = self.options["fast"].get()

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
                fast=fast,
                log=log,
            ),
        )


class SettingsTab(ctk.CTkFrame):
    def __init__(self, master, app: "ToolkitApp"):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.body = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_button_color=COLORS["scrollbar"],
            scrollbar_button_hover_color=COLORS["scrollbar_hover"],
        )
        self.body.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.body.grid_columnconfigure(1, weight=1)
        self.row = 0

        self.theme_var = ctk.StringVar(value="Тёмная")
        self.log_visible_var = ctk.BooleanVar(value=True)
        self.clear_log_on_run_var = ctk.BooleanVar(value=True)
        self.confirm_overwrite_var = ctk.BooleanVar(value=True)
        self.open_output_folder_var = ctk.BooleanVar(value=False)
        self.checkboxes: dict[str, ctk.CTkCheckBox] = {}

        self._build_appearance()
        self._build_behavior()
        self._build_maintenance()
        self._build_config()

    def _add_section(self, text: str, description: str = "") -> None:
        block = ctk.CTkFrame(self.body, fg_color="transparent", corner_radius=0)
        block.grid(row=self.row, column=0, columnspan=2, sticky="ew", pady=(18 if self.row else 0, 10))
        block.grid_columnconfigure(0, weight=1)
        title = ctk.CTkLabel(
            block,
            text=text,
            anchor="w",
            text_color=COLORS["text_strong"],
            font=_font(13, "bold"),
        )
        title.grid(row=0, column=0, sticky="w")
        if description:
            note = ctk.CTkLabel(
                block,
                text=description,
                anchor="w",
                justify="left",
                text_color=COLORS["muted"],
                font=_font(12),
            )
            note.grid(row=1, column=0, sticky="w", pady=(2, 0))
        line = ctk.CTkFrame(block, height=1, fg_color=COLORS["border"], corner_radius=0)
        line.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self.row += 1

    def _row_label(self, title: str, description: str = "") -> None:
        block = ctk.CTkFrame(self.body, fg_color="transparent", corner_radius=0)
        block.grid(row=self.row, column=0, sticky="nw", pady=8, padx=(0, 16))
        block.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            block,
            text=title,
            anchor="w",
            justify="left",
            text_color=COLORS["text"],
            font=_font(13),
        ).grid(row=0, column=0, sticky="w")
        if description:
            ctk.CTkLabel(
                block,
                text=description,
                anchor="w",
                justify="left",
                wraplength=420,
                text_color=COLORS["muted"],
                font=_font(12),
            ).grid(row=1, column=0, sticky="w", pady=(2, 0))

    def _check(self, variable: ctk.BooleanVar, command=None) -> ctk.CTkCheckBox:
        return ctk.CTkCheckBox(
            self.body,
            text="",
            variable=variable,
            command=command,
            width=24,
            height=24,
            checkbox_width=20,
            checkbox_height=20,
            corner_radius=2,
            border_width=1,
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            border_color=COLORS["input_border"],
            checkmark_color=COLORS["accent_text"],
        )

    def _build_appearance(self) -> None:
        self._add_section("Оформление")
        self._row_label("Тема интерфейса", "Тёмная или светлая схема. «Системная» следует параметру Windows.")
        theme_frame = ctk.CTkFrame(
            self.body,
            fg_color=COLORS["input_border"],
            corner_radius=2,
            border_width=0,
        )
        theme_frame.grid(row=self.row, column=1, sticky="e", pady=8)
        self.theme_frame = theme_frame
        self.theme_box = ctk.CTkOptionMenu(
            theme_frame,
            values=list(THEME_LABELS.values()),
            variable=self.theme_var,
            command=self.app.change_theme,
            width=170,
            height=30,
            corner_radius=1,
            fg_color=COLORS["input"],
            button_color=COLORS["input"],
            button_hover_color=COLORS["button_hover"],
            text_color=COLORS["text"],
            dropdown_fg_color=COLORS["sidebar"],
            dropdown_hover_color=COLORS["nav_hover"],
            dropdown_text_color=COLORS["text"],
            font=_font(13),
            dropdown_font=_font(13),
        )
        self.theme_box.pack(padx=1, pady=1)
        _tip(self.theme_box, "Выберите тему оформления: тёмная, светлая или как в Windows.")
        self.app.register_focusable(
            self.theme_box,
            action=lambda: self._cycle_theme(1),
            keys=("<Return>", "<space>", "<Down>", "<Right>"),
        )
        for sequence, step in (("<Up>", -1), ("<Left>", -1)):
            tk.Misc.bind(
                self.theme_box,
                sequence,
                lambda _event, value=step: (self._cycle_theme(value), "break")[1],
                add="+",
            )
        tk.Misc.bind(
            self.theme_box,
            "<FocusIn>",
            lambda _event: theme_frame.configure(fg_color=COLORS["focus"]),
            add="+",
        )
        tk.Misc.bind(
            self.theme_box,
            "<FocusOut>",
            lambda _event: theme_frame.configure(fg_color=COLORS["input_border"]),
            add="+",
        )
        self.row += 1

    def _cycle_theme(self, step: int) -> str:
        values = [THEME_LABELS[code] for code in ("dark", "light", "system")]
        try:
            index = values.index(self.theme_var.get())
        except ValueError:
            index = 0
        box_path = str(self.theme_box._w)
        focus = self.focus_get()
        had_focus = focus is not None and (
            str(focus) == box_path or str(focus).startswith(box_path + ".")
        )
        self.theme_box._dropdown_callback(values[(index + step) % len(values)])
        if had_focus:
            self._theme_focus_token = getattr(self, "_theme_focus_token", 0) + 1
            token = self._theme_focus_token
            self.after(20, lambda: self._restore_theme_focus(token, 30))
        return "break"

    def _restore_theme_focus(self, token: int, attempts: int) -> None:
        if token != getattr(self, "_theme_focus_token", 0):
            return
        box = self.theme_box
        try:
            if not box.winfo_exists() or self.app.current_page != "Настройки":
                return
            if box.winfo_ismapped() and box.winfo_viewable():
                self.tk.call("focus", "-force", box._w)
                return
        except tk.TclError:
            return
        if attempts > 0:
            self.after(20, lambda: self._restore_theme_focus(token, attempts - 1))

    def _build_behavior(self) -> None:
        self._add_section("Поведение")
        options = [
            (
                "show_log",
                "Показывать журнал при запуске",
                "Панель вывода открывается вместе с окном. Переключать её можно в статус-баре.",
                self.log_visible_var,
                self.app.apply_behavior_settings,
            ),
            (
                "clear_log_on_run",
                "Очищать журнал перед новым запуском",
                "Перед стартом операции старый вывод убирается из панели.",
                self.clear_log_on_run_var,
                None,
            ),
            (
                "confirm_overwrite",
                "Спрашивать перед перезаписью результата",
                "Если итоговый файл уже существует, появится подтверждение.",
                self.confirm_overwrite_var,
                None,
            ),
            (
                "open_output_folder",
                "Открывать папку с результатом",
                "После успешного завершения откроется папка с готовой картой.",
                self.open_output_folder_var,
                None,
            ),
        ]
        for key, title, description, variable, command in options:
            self._row_label(title, description)
            box = self._check(variable, command)
            box.grid(row=self.row, column=1, sticky="e", pady=8, padx=(0, 4))
            _tip(box, f"{title}. {description}")
            self.app.register_focusable(box, action=box.toggle, parent_bg=COLORS["window"])
            self.checkboxes[key] = box
            self.row += 1

    def _build_maintenance(self) -> None:
        self._add_section(
            "Обслуживание",
            "Те же действия, что в батниках проекта, но без запуска отдельного окна консоли.",
        )
        actions = [
            (
                "Проверка целостности",
                "Сверка файлов приложения с manifest.sha256. Результат появится в журнале.",
                "Проверить целостность",
                self.app.run_integrity_check,
            ),
            (
                "Ярлык на рабочем столе",
                "Создаёт или обновляет ярлык Warcraft III Toolkit на основе Wc3Toolkit.bat.",
                "Создать ярлык",
                self.app.run_create_shortcut,
            ),
            (
                "Зависимости Python",
                "Устанавливает пакеты из requirements.txt в текущий интерпретатор Python.",
                "Установить зависимости",
                self.app.run_install_dependencies,
            ),
        ]
        for title, description, button_text, command in actions:
            self._row_label(title, description)
            button = _button(
                self.body,
                button_text,
                command,
                width=200,
                height=32,
                tooltip=f"{title}: {description}",
            )
            button.grid(row=self.row, column=1, sticky="e", pady=8)
            self.app.register_action_button(button)
            self.app.register_focusable(button, action=command, parent_bg=COLORS["window"])
            self.row += 1

    def _build_config(self) -> None:
        self._add_section(
            "Конфигурация",
            "Файл создаётся рядом с проектом. Запись атомарная, предыдущая версия сохраняется как .bak.",
        )
        self._row_label("Файл настроек")
        path_label = ctk.CTkLabel(
            self.body,
            text=str(CONFIG_PATH),
            anchor="e",
            justify="right",
            wraplength=420,
            text_color=COLORS["muted"],
            font=_mono(11),
        )
        path_label.grid(row=self.row, column=1, sticky="e", pady=8)
        self.row += 1

        self._row_label("Сохранить изменения", "Кнопка в шапке и Ctrl+S делают то же самое.")
        save_button = _button(
            self.body,
            "Сохранить настройки",
            self.app.save_settings,
            primary=True,
            width=200,
            height=32,
            tooltip="Записать текущие настройки в файл конфигурации. Работает и Ctrl+S.",
        )
        save_button.grid(row=self.row, column=1, sticky="e", pady=8)
        self.app.register_focusable(save_button, action=self.app.save_settings, parent_bg=COLORS["window"])
        self.row += 1

        self._row_label("Положение окна", "Возвращает размер и позицию по умолчанию.")
        reset_geometry = _button(
            self.body,
            "Сбросить положение окна",
            self.app.reset_geometry,
            width=200,
            height=32,
            tooltip="Вернуть окну размер 1180x800 и положение по умолчанию.",
        )
        reset_geometry.grid(row=self.row, column=1, sticky="e", pady=8)
        self.app.register_focusable(reset_geometry, action=self.app.reset_geometry, parent_bg=COLORS["window"])
        self.row += 1

        self._row_label("История путей", "Удаляет сохранённые пути в выпадающих списках полей.")
        clear_history = _button(
            self.body,
            "Очистить историю путей",
            self.app.clear_path_history,
            width=200,
            height=32,
            tooltip="Удалить сохранённые недавние пути из выпадающих списков полей.",
        )
        clear_history.grid(row=self.row, column=1, sticky="e", pady=8)
        self.app.register_focusable(clear_history, action=self.app.clear_path_history, parent_bg=COLORS["window"])
        self.row += 1

    def apply_state(self, gui: dict) -> None:
        theme = str(gui.get("theme") or "dark").lower()
        self.theme_var.set(THEME_LABELS.get(theme, "Тёмная"))
        self.log_visible_var.set(bool(gui.get("show_log", True)))
        self.clear_log_on_run_var.set(bool(gui.get("clear_log_on_run", True)))
        self.confirm_overwrite_var.set(bool(gui.get("confirm_overwrite", True)))
        self.open_output_folder_var.set(bool(gui.get("open_output_folder", False)))

    def state(self) -> dict:
        return {
            "theme": LABEL_THEMES.get(self.theme_var.get(), "dark"),
            "show_log": bool(self.log_visible_var.get()),
            "clear_log_on_run": bool(self.clear_log_on_run_var.get()),
            "confirm_overwrite": bool(self.confirm_overwrite_var.get()),
            "open_output_folder": bool(self.open_output_folder_var.get()),
        }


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
        self._startup_warnings: list[str] = []
        self.settings = load_config(on_error=self._startup_warnings.append)
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1180x800")
        self.minsize(940, 640)
        theme = str(self.settings.get("gui", {}).get("theme", "dark")).lower()
        if theme not in THEME_LABELS:
            theme = "dark"
        ctk.set_appearance_mode(theme)
        ctk.set_default_color_theme("blue")

        self._queue: queue.Queue = queue.Queue()
        self._busy = False
        self._last_output: Path | None = None
        self._dnd_ready = False
        self._action_buttons: list[ctk.CTkButton] = []
        self._focus_rings: list[tuple[tk.Widget, object, object]] = []
        self._toasts: list[ctk.CTkFrame] = []
        self._poll_id = None
        self._closing = False
        self._appearance_callback = self._refresh_focus_rings
        self._log_visible = True
        self.current_page = "Restorer"

        self.grid_columnconfigure(0, minsize=224)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=0)

        self._build_sidebar()
        self._build_main()
        self._build_statusbar()

        self._apply_settings()
        self._restore_geometry()
        ctk.AppearanceModeTracker.add(self._appearance_callback, self)
        self._refresh_focus_rings()
        self.bind_all("<Control-s>", lambda _event: self.save_settings())
        self.bind_all("<Control-Key-1>", lambda _event: self._goto_tab("Restorer"))
        self.bind_all("<Control-Key-2>", lambda _event: self._goto_tab("Deprotector"))
        self.bind_all("<Control-Key-3>", lambda _event: self._goto_tab("Настройки"))

        if TkinterDnD is not None and getattr(self, "TkdndVersion", None):
            try:
                self.drop_target_register(DND_FILES)
                self.dnd_bind("<<Drop>>", self._on_drop)
                self._dnd_ready = True
            except Exception as error:
                self._dnd_ready = False
                self._startup_warnings.append(f"Drag-and-drop недоступен: {error}")
        else:
            self._startup_warnings.append("Drag-and-drop недоступен: не установлен tkinterdnd2.")
        if self._dnd_ready:
            self._register_drop_targets()
        self._flush_startup_warnings()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_id = self.after(100, self._poll)

    def _flush_startup_warnings(self) -> None:
        if not self._startup_warnings:
            return
        warnings = list(self._startup_warnings)
        self._startup_warnings.clear()
        for warning in warnings:
            self.append_log(f"Предупреждение: {warning}")
        self.show_toast(warnings[-1], "warning", 6000)

    def _build_sidebar(self) -> None:
        sidebar = ctk.CTkFrame(self, fg_color=COLORS["sidebar"], corner_radius=0, width=224)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)
        sidebar.grid_columnconfigure(0, weight=1)
        sidebar.grid_rowconfigure(2, weight=1)
        self.sidebar = sidebar

        brand = ctk.CTkFrame(sidebar, fg_color="transparent", corner_radius=0)
        brand.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 12))
        brand.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            brand,
            text="WARCRAFT III",
            anchor="w",
            text_color=COLORS["muted"],
            font=_font(10, "bold"),
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            brand,
            text="Toolkit",
            anchor="w",
            text_color=COLORS["text_strong"],
            font=_font(18, "bold"),
        ).grid(row=1, column=0, sticky="w", pady=(1, 0))
        ctk.CTkFrame(sidebar, height=1, fg_color=COLORS["border"], corner_radius=0).grid(
            row=1, column=0, sticky="ew"
        )

        nav = ctk.CTkFrame(sidebar, fg_color="transparent", corner_radius=0)
        nav.grid(row=2, column=0, sticky="new", pady=(10, 0))
        nav.grid_columnconfigure(0, weight=1)
        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        for index, name in enumerate(("Restorer", "Deprotector", "Настройки")):
            button = ctk.CTkButton(
                nav,
                text=name,
                command=lambda page=name: self._goto_tab(page),
                anchor="w",
                height=38,
                corner_radius=0,
                border_width=0,
                border_spacing=12,
                fg_color="transparent",
                hover_color=COLORS["nav_hover"],
                text_color=COLORS["text"],
                font=_font(13),
            )
            button.grid(row=index, column=0, sticky="ew")
            page_title, page_subtitle = PAGE_INFO.get(name, (name, ""))
            _tip(button, f"{page_title}: {page_subtitle} (Ctrl+{index + 1})")
            self.register_focusable(
                button,
                action=lambda page=name: self._goto_tab(page),
                parent_bg=COLORS["sidebar"],
            )
            self.nav_buttons[name] = button

        footer = ctk.CTkFrame(sidebar, fg_color="transparent", corner_radius=0)
        footer.grid(row=3, column=0, sticky="sew", padx=16, pady=14)
        footer.grid_columnconfigure(0, weight=1)
        ctk.CTkFrame(footer, height=1, fg_color=COLORS["border"], corner_radius=0).grid(
            row=0, column=0, sticky="ew", pady=(0, 10)
        )
        ctk.CTkLabel(
            footer,
            text="Перетащите карту .w3x или .w3m в поле «Карта .w3x».",
            anchor="w",
            justify="left",
            wraplength=190,
            text_color=COLORS["muted"],
            font=_font(11),
        ).grid(row=1, column=0, sticky="w")
        ctk.CTkLabel(
            footer,
            text=f"Версия {__version__}",
            anchor="w",
            text_color=COLORS["muted"],
            font=_font(11),
        ).grid(row=2, column=0, sticky="w", pady=(8, 0))

    def _build_main(self) -> None:
        main = ctk.CTkFrame(self, fg_color=COLORS["window"], corner_radius=0)
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)
        self.main_area = main

        header = ctk.CTkFrame(main, fg_color="transparent", corner_radius=0)
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(16, 10))
        header.grid_columnconfigure(0, weight=1)
        self.page_title = ctk.CTkLabel(
            header,
            text="Restorer",
            anchor="w",
            text_color=COLORS["text_strong"],
            font=_font(20, "bold"),
        )
        self.page_title.grid(row=0, column=0, sticky="w")
        self.page_subtitle = ctk.CTkLabel(
            header,
            text="",
            anchor="w",
            text_color=COLORS["muted"],
            font=_font(12),
        )
        self.page_subtitle.grid(row=1, column=0, sticky="w", pady=(2, 0))
        save_button = _button(
            header,
            "Сохранить",
            self.save_settings,
            width=104,
            height=30,
            tooltip="Сохранить текущие настройки и пути в файл конфигурации (Ctrl+S).",
        )
        save_button.grid(row=0, column=1, rowspan=2, sticky="e")
        self.register_focusable(save_button, action=self.save_settings, parent_bg=COLORS["window"])

        content = ctk.CTkFrame(main, fg_color="transparent", corner_radius=0)
        content.grid(row=1, column=0, sticky="nsew", padx=24, pady=(0, 10))
        content.grid_columnconfigure(0, weight=1)
        content.grid_rowconfigure(0, weight=1)
        self.content = content

        self.tabs: dict[str, BaseTab] = {}
        self.pages: dict[str, ctk.CTkFrame] = {}
        for name, tab_class in (("Restorer", RestorerTab), ("Deprotector", DeprotectorTab)):
            tab = tab_class(content, self)
            tab.grid(row=0, column=0, sticky="nsew")
            self.tabs[name] = tab
            self.pages[name] = tab
        self.settings_tab = SettingsTab(content, self)
        self.settings_tab.grid(row=0, column=0, sticky="nsew")
        self.pages["Настройки"] = self.settings_tab
        for page in self.pages.values():
            page.grid_remove()

        self._build_panel(main)

    def _build_panel(self, main: ctk.CTkFrame) -> None:
        panel = ctk.CTkFrame(main, fg_color=COLORS["panel_header"], corner_radius=0)
        panel.grid(row=2, column=0, sticky="ew")
        panel.grid_columnconfigure(0, weight=1)
        self.panel = panel
        ctk.CTkFrame(panel, height=1, fg_color=COLORS["border"], corner_radius=0).grid(
            row=0, column=0, columnspan=2, sticky="ew"
        )
        panel_header = ctk.CTkFrame(panel, fg_color=COLORS["panel_header"], corner_radius=0)
        panel_header.grid(row=1, column=0, columnspan=2, sticky="ew", padx=12, pady=(4, 2))
        panel_header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            panel_header,
            text="ЖУРНАЛ",
            anchor="w",
            text_color=COLORS["muted"],
            font=_font(10, "bold"),
        ).grid(row=0, column=0, sticky="w")
        self.clear_button = ctk.CTkButton(
            panel_header,
            text="Очистить",
            command=self.clear_log,
            width=80,
            height=24,
            corner_radius=2,
            border_width=0,
            fg_color="transparent",
            hover_color=COLORS["button_hover"],
            text_color=COLORS["button_text"],
            font=_font(12),
        )
        self.clear_button.grid(row=0, column=1, sticky="e", padx=(0, 4))
        _tip(self.clear_button, "Очистить текст журнала. Настройки и файлы это не затрагивает.")
        self.register_focusable(self.clear_button, action=self.clear_log, parent_bg=COLORS["panel_header"])
        self.hide_panel_button = ctk.CTkButton(
            panel_header,
            text="Скрыть",
            command=self.hide_log_panel,
            width=70,
            height=24,
            corner_radius=2,
            border_width=0,
            fg_color="transparent",
            hover_color=COLORS["button_hover"],
            text_color=COLORS["button_text"],
            font=_font(12),
        )
        self.hide_panel_button.grid(row=0, column=2, sticky="e")
        _tip(self.hide_panel_button, "Скрыть панель журнала. Вернуть её можно кнопкой в статус-баре.")
        self.register_focusable(self.hide_panel_button, action=self.hide_log_panel, parent_bg=COLORS["panel_header"])

        self.log = ctk.CTkTextbox(
            panel,
            height=170,
            wrap="word",
            corner_radius=0,
            border_width=0,
            fg_color=COLORS["log"],
            text_color=COLORS["text"],
            scrollbar_button_color=COLORS["scrollbar"],
            scrollbar_button_hover_color=COLORS["scrollbar_hover"],
            font=_mono(12),
        )
        self.log.grid(row=2, column=0, columnspan=2, sticky="ew")
        self.log.configure(state="disabled")
        self.log_placeholder = ctk.CTkLabel(
            self.log,
            text="Журнал пуст. Запустите Restorer или Deprotector.",
            anchor="w",
            fg_color=COLORS["log"],
            text_color=COLORS["muted"],
            corner_radius=0,
            font=_mono(12),
        )
        self.log_placeholder.bind("<Button-1>", lambda _event: self.log._textbox.focus_set())
        self._update_log_placeholder()

    def _build_statusbar(self) -> None:
        statusbar = ctk.CTkFrame(self, fg_color=COLORS["status"], corner_radius=0, height=28)
        statusbar.grid(row=1, column=0, columnspan=2, sticky="ew")
        statusbar.grid_propagate(False)
        statusbar.grid_columnconfigure(0, weight=1)
        self.statusbar = statusbar
        self.status = ctk.CTkLabel(
            statusbar,
            text="Готово",
            anchor="w",
            text_color=COLORS["status_text"],
            font=_font(12),
        )
        self.status.grid(row=0, column=0, sticky="ew", padx=12, pady=4)
        self.progress = ctk.CTkProgressBar(
            statusbar,
            mode="indeterminate",
            width=120,
            height=6,
            corner_radius=3,
            fg_color=COLORS["status_track"],
            progress_color="#ffffff",
        )
        self.progress.grid(row=0, column=1, sticky="e", padx=(0, 12), pady=11)
        self.progress.set(0)
        self.progress.grid_remove()
        self.log_toggle_button = ctk.CTkButton(
            statusbar,
            text="Скрыть журнал",
            command=self.toggle_log_panel,
            width=112,
            height=22,
            corner_radius=2,
            border_width=0,
            fg_color="transparent",
            hover_color=COLORS["status_hover"],
            text_color=COLORS["status_text"],
            font=_font(12),
        )
        self.log_toggle_button.grid(row=0, column=2, sticky="e", padx=(0, 8), pady=1)
        _tip(self.log_toggle_button, "Показать или скрыть панель журнала операций.")
        self.register_focusable(
            self.log_toggle_button,
            action=self.toggle_log_panel,
            parent_bg=COLORS["status"],
            focus_color=COLORS["status_text"],
        )

    def register_action_button(self, button: ctk.CTkButton) -> None:
        self._action_buttons.append(button)

    def register_focusable(
        self,
        widget,
        *,
        action,
        keys=("<Return>", "<space>"),
        parent_bg=None,
        focus_color=None,
    ) -> None:
        _bind_activation(widget, action, keys=keys)
        if parent_bg is not None:
            ring = (widget, parent_bg, focus_color or COLORS["focus"])
            self._focus_rings.append(ring)
            self._style_focus_ring(*ring)

    def _style_focus_ring(self, widget, parent_bg, focus_color) -> None:
        try:
            tk.Frame.configure(
                widget,
                highlightthickness=2,
                highlightbackground=_resolve_color(parent_bg),
                highlightcolor=_resolve_color(focus_color),
            )
        except tk.TclError:
            pass

    def _refresh_focus_rings(self, _mode=None) -> None:
        for ring in list(getattr(self, "_focus_rings", [])):
            widget = ring[0]
            try:
                if widget.winfo_exists():
                    self._style_focus_ring(*ring)
            except tk.TclError:
                pass

    def _set_actions_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        for button in self._action_buttons:
            try:
                if enabled:
                    fg = getattr(button, "_normal_fg_color", COLORS["button"])
                    hover = getattr(button, "_normal_hover_color", COLORS["button_hover"])
                else:
                    fg = COLORS["button_disabled"]
                    hover = COLORS["button_disabled"]
                button.configure(state=state, fg_color=fg, hover_color=hover)
                tk.Frame.configure(button, takefocus=1 if enabled else 0)
            except Exception as error:
                if not self._closing:
                    self.append_log(f"Не удалось изменить состояние кнопки: {error}")

    def setting_bool(self, key: str, default: bool = False) -> bool:
        mapping = {
            "show_log": self.settings_tab.log_visible_var,
            "clear_log_on_run": self.settings_tab.clear_log_on_run_var,
            "confirm_overwrite": self.settings_tab.confirm_overwrite_var,
            "open_output_folder": self.settings_tab.open_output_folder_var,
        }
        variable = mapping.get(key)
        if variable is None:
            return default
        return bool(variable.get())

    def apply_behavior_settings(self) -> None:
        self._set_log_visible(self.settings_tab.log_visible_var.get(), sync_settings=False)

    def _set_log_visible(self, visible: bool, *, sync_settings: bool = True) -> None:
        self._log_visible = bool(visible)
        if self._log_visible:
            self.panel.grid()
        else:
            focus = self.focus_get()
            if focus is not None:
                try:
                    if str(focus).startswith(str(self.panel._w)):
                        self.tk.call("focus", "-force", self.log_toggle_button._w)
                except tk.TclError:
                    pass
            self.panel.grid_remove()
        if hasattr(self, "log_toggle_button"):
            self.log_toggle_button.configure(
                text="Скрыть журнал" if self._log_visible else "Показать журнал"
            )
        if sync_settings and hasattr(self, "settings_tab"):
            self.settings_tab.log_visible_var.set(self._log_visible)

    def toggle_log_panel(self) -> None:
        self._set_log_visible(not self._log_visible)

    def hide_log_panel(self) -> None:
        self._set_log_visible(False)

    def _change_theme(self, value: str) -> None:
        self.change_theme(value)

    def change_theme(self, value: str) -> None:
        code = LABEL_THEMES.get(value, "dark")
        ctk.set_appearance_mode(code)
        self._refresh_focus_rings()
        self.settings_tab.theme_var.set(THEME_LABELS.get(code, "Тёмная"))
        self.settings.setdefault("gui", {})["theme"] = code
        self.save_settings(show=False)

    def _apply_settings(self) -> None:
        gui = self.settings.get("gui", {})
        for name, tab in self.tabs.items():
            section = self.settings.get(name.lower(), {})
            if isinstance(section, dict):
                tab.apply_state(section)
        if isinstance(gui, dict):
            self.settings_tab.apply_state(gui)
        last_tab = str(gui.get("last_tab") or "Restorer") if isinstance(gui, dict) else "Restorer"
        if last_tab not in self.pages:
            last_tab = "Restorer"
        self._show_page(last_tab)
        self._set_log_visible(bool(self.settings_tab.log_visible_var.get()), sync_settings=False)

    def _show_page(self, name: str) -> None:
        if name not in self.pages:
            return
        self.current_page = name
        for page_name, page in self.pages.items():
            if page_name == name:
                page.grid()
            else:
                page.grid_remove()
        for button_name, button in self.nav_buttons.items():
            active = button_name == name
            button.configure(
                fg_color=COLORS["nav_active"] if active else "transparent",
                text_color=COLORS["text_strong"] if active else COLORS["text"],
            )
        focus = self.focus_get()
        if focus is not None:
            try:
                if not focus.winfo_viewable():
                    self.focus_set()
            except tk.TclError:
                pass
        title, subtitle = PAGE_INFO.get(name, (name, ""))
        self.page_title.configure(text=title)
        self.page_subtitle.configure(text=subtitle)

    def _collect_settings(self) -> None:
        gui = self.settings.setdefault("gui", {})
        gui["geometry"] = self.geometry()
        gui["last_tab"] = self.current_page
        gui.update(self.settings_tab.state())
        for name, tab in self.tabs.items():
            self.settings[name.lower()] = tab.state()

    def save_settings(self, show: bool = True) -> None:
        try:
            self._collect_settings()
            path = save_config(self.settings)
        except Exception as error:
            self.report_error(
                "Настройки",
                f"Не удалось сохранить настройки:\n{error}",
                modal=show,
            )
            return
        self.status.configure(text=f"Настройки сохранены: {path.name}")
        self.append_log(f"Настройки сохранены: {CONFIG_PATH}")
        if show:
            self.show_toast("Настройки сохранены", "success")

    def reset_geometry(self) -> None:
        self.settings.setdefault("gui", {})["geometry"] = ""
        self.geometry("1180x800")
        self.status.configure(text="Положение окна сброшено")
        self.append_log("Положение окна сброшено.")

    def clear_path_history(self) -> None:
        if not messagebox.askyesno(
            "Очистить историю?",
            "Удалить сохранённую историю путей? Поля вкладок останутся как есть.",
        ):
            return
        self.settings.setdefault("gui", {})["path_history"] = {}
        self.save_settings(show=False)
        self.status.configure(text="История путей очищена")
        self.append_log("История путей очищена.")
        self.show_toast("История путей очищена", "success")

    def _restore_geometry(self) -> None:
        geometry = str(self.settings.get("gui", {}).get("geometry") or "")
        match = re.fullmatch(r"(\d+)x(\d+)([+-]\d+)([+-]\d+)", geometry)
        if not match:
            return
        width, height, x, y = (int(value) for value in match.groups())
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()
        width = max(940, min(width, screen_w - 40))
        height = max(640, min(height, screen_h - 90))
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
        if name in self.pages:
            self._show_page(name)

    def _register_drop_targets(self) -> None:
        for tab in self.tabs.values():
            target = getattr(tab.map_entry, "_entry", tab.map_entry)
            try:
                self.tk.call("tkdnd::drop_target", "register", target._w, DND_FILES)
                target.bind("<<Drop>>", lambda event, t=tab: self._on_drop(event, t))
            except Exception as error:
                self.append_log(f"Drag-and-drop для вкладки {tab.title}: {error}")

    def _on_drop(self, event, tab: BaseTab | None = None) -> None:
        try:
            paths = self.tk.splitlist(event.data)
        except Exception as error:
            self.append_log(f"Не удалось разобрать перетаскиваемые файлы: {error}")
            paths = [event.data]
        for path in paths:
            candidate = Path(path.strip("{}"))
            if candidate.suffix.lower() in {".w3x", ".w3m"}:
                target = tab or self.tabs.get(self.current_page)
                if target is None:
                    target = self.tabs.get("Restorer")
                if target:
                    target.set_map(str(candidate))
                    self.append_log(f"Перетащена карта: {candidate}")
                return
        text = "Перетащите файл карты .w3x или .w3m."
        self.append_log(f"Файл не принят: {text}")
        self.show_toast(text, "warning")

    def _on_close(self) -> None:
        if self._busy and not messagebox.askyesno(
            "Идёт работа", "Операция ещё выполняется. Закрыть окно?"
        ):
            return
        self._closing = True
        if self._poll_id is not None:
            try:
                self.after_cancel(self._poll_id)
            except tk.TclError:
                pass
            self._poll_id = None
        for frame in list(self._toasts):
            after_id = getattr(frame, "_toast_after", None)
            if after_id is not None:
                try:
                    self.after_cancel(after_id)
                except tk.TclError:
                    pass
        self._toasts.clear()
        try:
            ctk.AppearanceModeTracker.remove(self._appearance_callback)
        except Exception:
            pass
        self.save_settings(show=False)
        self.destroy()

    def _update_log_placeholder(self) -> None:
        try:
            empty = not self.log.get("1.0", "end").strip()
            if empty:
                self.log_placeholder.place(x=12, y=8)
            else:
                self.log_placeholder.place_forget()
        except tk.TclError:
            pass

    def append_log(self, text: str) -> None:
        if self._closing:
            return
        try:
            self.log.configure(state="normal")
            self.log.insert("end", text.rstrip() + "\n")
            self.log.see("end")
            self.log.configure(state="disabled")
            self._update_log_placeholder()
        except tk.TclError:
            pass

    def clear_log(self) -> None:
        try:
            self.log.configure(state="normal")
            self.log.delete("1.0", "end")
            self.log.configure(state="disabled")
            self._update_log_placeholder()
        except tk.TclError:
            pass

    # --- тосты и ошибки ---

    def _toast_color(self, kind: str):
        return {
            "error": COLORS["error"],
            "success": COLORS["success"],
            "warning": ("#8a6d00", "#d7ba7d"),
            "info": COLORS["accent"],
        }.get(kind, COLORS["accent"])

    def _reposition_toasts(self) -> None:
        y = 16
        for frame in list(self._toasts):
            try:
                if not frame.winfo_exists():
                    self._toasts.remove(frame)
                    continue
                frame.place_configure(relx=1.0, x=-16, y=y, anchor="ne")
                y += max(frame.winfo_reqheight(), 34) + 8
            except tk.TclError:
                if frame in self._toasts:
                    self._toasts.remove(frame)

    def _dismiss_toast(self, frame) -> None:
        if frame in self._toasts:
            self._toasts.remove(frame)
        after_id = getattr(frame, "_toast_after", None)
        if after_id is not None:
            try:
                self.after_cancel(after_id)
            except tk.TclError:
                pass
        try:
            frame.destroy()
        except tk.TclError:
            pass
        self._reposition_toasts()

    def show_toast(self, text: str, kind: str = "info", duration: int | None = None) -> None:
        if self._closing:
            return
        text = str(text).strip()
        if not text:
            return
        try:
            frame = ctk.CTkFrame(
                self,
                fg_color=COLORS["sidebar"],
                border_width=1,
                border_color=self._toast_color(kind),
                corner_radius=4,
            )
            label = ctk.CTkLabel(
                frame,
                text=text,
                anchor="w",
                justify="left",
                wraplength=360,
                text_color=COLORS["text"],
                font=_font(12),
            )
            label.grid(row=0, column=0, sticky="w", padx=(12, 4), pady=8)
            close = ctk.CTkButton(
                frame,
                text="×",
                command=lambda: self._dismiss_toast(frame),
                width=24,
                height=24,
                corner_radius=2,
                border_width=0,
                fg_color="transparent",
                hover_color=COLORS["button_hover"],
                text_color=COLORS["button_text"],
                font=_font(13),
            )
            close.grid(row=0, column=1, sticky="ne", padx=(0, 4), pady=4)
            frame.grid_columnconfigure(0, weight=1)
            frame.place(relx=1.0, x=-16, y=16, anchor="ne")
            self._toasts.append(frame)
            self.update_idletasks()
            self._reposition_toasts()
            if duration is None:
                duration = 7000 if kind == "error" else 3500
            frame._toast_after = self.after(duration, lambda: self._dismiss_toast(frame))
        except tk.TclError:
            pass

    def report_error(
        self,
        title: str,
        message,
        details: str | None = None,
        *,
        modal: bool = True,
    ) -> None:
        """Показать ошибку в статусе, журнале, тосте и (по желанию) диалогом."""
        text = str(message)
        if self._closing:
            return
        try:
            self.status.configure(text=f"Ошибка: {text}")
        except tk.TclError:
            pass
        self.append_log(f"Ошибка ({title}): {text}" if title else f"Ошибка: {text}")
        if details:
            self.append_log(details.rstrip())
        self._set_log_visible(True)
        self.show_toast(text, "error", 7000)
        if modal:
            try:
                messagebox.showerror(title, text)
            except tk.TclError:
                pass

    def report_callback_exception(self, exc, val, tb) -> None:
        details = "".join(traceback.format_exception(exc, val, tb))
        try:
            self.report_error("Ошибка интерфейса", f"{exc.__name__}: {val}", details)
        except Exception:
            try:
                sys.stderr.write(details)
            except Exception:
                pass

    def _prepare_job(self, name: str) -> None:
        self._busy = True
        self._last_output = None
        self._set_actions_enabled(False)
        self.status.configure(text=f"{name}: выполняется…")
        self.progress.grid()
        self.progress.start()
        if self.setting_bool("clear_log_on_run", True):
            self.clear_log()
        self.append_log(f"=== {name} ===")

    def start_job(self, name: str, runner) -> None:
        if self._busy:
            text = "Сейчас уже выполняется другая операция."
            self.append_log(f"{name}: {text}")
            self.show_toast(text, "warning")
            messagebox.showinfo("Подождите", text)
            return
        self._prepare_job(name)
        thread = threading.Thread(target=self._worker, args=(runner,), daemon=True)
        thread.start()

    def _worker(self, runner) -> None:
        try:
            result = runner(lambda text: self._queue.put(("log", str(text))))
            self._queue.put(("done", result))
        except Exception as error:
            self._queue.put(("error", (error, traceback.format_exc())))

    def start_maintenance(self, title: str, command, success_text: str) -> None:
        if self._busy:
            text = "Сейчас уже выполняется другая операция."
            self.append_log(f"{title}: {text}")
            self.show_toast(text, "warning")
            messagebox.showinfo("Подождите", text)
            return
        self._prepare_job(title)
        thread = threading.Thread(
            target=self._maintenance_worker,
            args=(command, success_text),
            daemon=True,
        )
        thread.start()

    def _maintenance_worker(self, command, success_text: str) -> None:
        try:
            env = os.environ.copy()
            env["PYTHONUTF8"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            process = subprocess.Popen(
                command,
                cwd=str(_project_root()),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                creationflags=flags,
            )
            if process.stdout is not None:
                for line in process.stdout:
                    text = line.rstrip()
                    if text:
                        self._queue.put(("log", text))
            code = process.wait()
            self._queue.put(("maintenance_done", (code, success_text)))
        except Exception as error:
            self._queue.put(("error", (error, traceback.format_exc())))

    def run_integrity_check(self) -> None:
        script = _project_root() / "tools" / "integrity.py"
        if not script.is_file():
            self.report_error("Проверка целостности", f"Не найден файл проверки:\n{script}")
            return
        self.start_maintenance(
            "Проверка целостности",
            [sys.executable, "-u", str(script)],
            "Проверка целостности пройдена.",
        )

    def run_create_shortcut(self) -> None:
        batch = _project_root() / "Создать_ярлык.bat"
        if not batch.is_file():
            self.report_error("Создание ярлыка", f"Не найден файл:\n{batch}")
            return
        command = f'cmd /d /s /c ""{batch}" --no-pause"'
        self.start_maintenance(
            "Создание ярлыка",
            command,
            "Ярлык Warcraft III Toolkit создан на рабочем столе.",
        )

    def run_install_dependencies(self) -> None:
        requirements = _project_root() / "requirements.txt"
        if not requirements.is_file():
            self.report_error("Зависимости", f"Не найден файл:\n{requirements}")
            return
        self.start_maintenance(
            "Установка зависимостей",
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "-r",
                str(requirements),
            ],
            "Зависимости установлены.",
        )

    def _poll(self) -> None:
        self._poll_id = None
        if self._closing:
            return
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "log":
                    self.append_log(payload)
                elif kind == "done":
                    self._finish(payload)
                elif kind == "maintenance_done":
                    code, success_text = payload
                    self._finish_maintenance(code, success_text)
                elif kind == "error":
                    error, details = payload
                    self._fail(error, details)
        except queue.Empty:
            pass
        try:
            if not self._closing and self.winfo_exists():
                self._poll_id = self.after(100, self._poll)
        except tk.TclError:
            pass

    def _complete_job(self) -> None:
        self._busy = False
        self._set_actions_enabled(True)
        self.progress.stop()
        self.progress.set(0)
        self.progress.grid_remove()

    def _finish(self, result) -> None:
        self._complete_job()
        output = getattr(result, "output", None)
        if output is not None:
            self._last_output = Path(output)
            self.status.configure(text=f"Готово: {output}")
            self.append_log(f"Результат: {output}")
            if self.current_page in self.tabs:
                self.remember_path(f"{self.tabs[self.current_page].history_prefix}.out", str(output))
            if self.setting_bool("open_output_folder"):
                self._open_folder(Path(output).parent)
            self.show_toast(f"Готово: {Path(output).name}", "success")
        else:
            self.status.configure(text="Готово")
            self.append_log("Готово.")
            self.show_toast("Готово", "success")
        for note in getattr(result, "notes", []) or []:
            self.append_log(f"Примечание: {note}")

    def _finish_maintenance(self, code: int, success_text: str) -> None:
        self._complete_job()
        if code == 0:
            self.status.configure(text=success_text)
            self.append_log(success_text)
            self.show_toast(success_text, "success")
            return
        message = f"Операция завершилась с кодом {code}."
        self.status.configure(text=message)
        self.append_log(message)
        self._set_log_visible(True)
        self.show_toast(message, "error", 7000)
        messagebox.showerror("Обслуживание", message)

    def _open_folder(self, folder: Path) -> None:
        startfile = getattr(os, "startfile", None)
        if startfile is None:
            return
        try:
            startfile(str(folder))
        except OSError as error:
            self.append_log(f"Не удалось открыть папку {folder}: {error}")
            self.show_toast(f"Не удалось открыть папку: {error}", "error")

    def _fail(self, error: Exception, details: str) -> None:
        self._complete_job()
        self.report_error("Ошибка", str(error), details)


def main() -> int:
    app = ToolkitApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
