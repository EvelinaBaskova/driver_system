import calendar
import re
from datetime import datetime
from tkinter import ttk, filedialog
import tkinter.messagebox as messagebox
from typing import Any, Callable
import customtkinter as ctk

from utils.db_manager import (
    get_all_drivers,
    get_nights_map,
    set_nights,
    add_driver_to_db,
    delete_driver_from_db,
    update_shift,
    log_action,
    get_history,
    export_month_to_excel,
    get_month_norm_from_db,
    set_month_norm_in_db,
    import_month_from_excel,
    register_user,
)

predict_fatigue_fn: Callable[[float, int], float] | None = None
ai_model_obj: Any = None
ml_optimize_fn: Callable[..., list[str]] | None = None

for mod_name in ("src.ml_model", "ml_model"):
    try:
        mod = __import__(
            mod_name,
            fromlist=["predict_fatigue", "AI_MODEL", "ml_optimize_schedule"],
        )
        predict_fatigue_fn = getattr(mod, "predict_fatigue", None)
        ai_model_obj = getattr(mod, "AI_MODEL", None)
        ml_optimize_fn = getattr(mod, "ml_optimize_schedule", None)
        if callable(predict_fatigue_fn):
            break
    except ImportError:
        continue

DEFAULT_NORM_HOURS = 159
MAX_SHIFT_HOURS = 12.0
MAX_WORK_DAYS = 20
MAX_STREAK_DAYS = 3
APP_TITLE = "Учёт смен водителей"
FONT = "Trebuchet MS"
MONTHS = [
    "", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
]

CALENDAR_2026 = {
    1: (15, 0, 120.0),
    2: (19, 1, 151.0),
    3: (21, 0, 168.0),
    4: (22, 1, 175.0),
    5: (19, 1, 151.0),
    6: (21, 1, 167.0),
    7: (23, 0, 184.0),
    8: (21, 0, 168.0),
    9: (22, 0, 176.0),
    10: (22, 0, 176.0),
    11: (20, 1, 159.0),
    12: (22, 1, 175.0),
}

FIXED_HOLIDAYS_MD = {
    (1, 1), (1, 2), (1, 3), (1, 4), (1, 5), (1, 6), (1, 7), (1, 8),
    (2, 23), (3, 8), (5, 1), (5, 9), (6, 12), (11, 4),
}

PRE_HOLIDAYS_MD = {
    (2, 22), (3, 7), (4, 30), (5, 8), (6, 11), (11, 3), (12, 31),
}

TAB_ITEMS = [
    ("Табель", "Табель смен"),
    ("Утомляемость", "Индекс усталости"),
    ("Оптимизация", "Балансировка"),
    ("История", "Журнал действий"),
]


def _handle_ru_clipboard(widget, event):
    if not (event.state & 0x4):
        return None
    ch = (event.char or "").lower()
    keysym = (event.keysym or "").lower()
    if ch in ("с", "c") or keysym in ("cyrillic_es", "c"):
        widget.event_generate("<<Copy>>")
        return "break"
    if ch in ("м", "v") or keysym in ("cyrillic_em", "v"):
        widget.event_generate("<<Paste>>")
        return "break"
    if ch in ("ч", "x") or keysym in ("cyrillic_che", "x"):
        widget.event_generate("<<Cut>>")
        return "break"
    if ch in ("ф", "a") or keysym in ("cyrillic_ef", "a"):
        if hasattr(widget, "select_range"):
            widget.select_range(0, "end")
        elif hasattr(widget, "tag_add"):
            widget.tag_add("sel", "1.0", "end")
        return "break"
    return None


def bind_ru_clipboard(widget):
    if hasattr(widget, "bind"):
        widget.bind(
            "<Control-KeyPress>",
            lambda e, w=widget: _handle_ru_clipboard(w, e),
            add="+",
        )
    if hasattr(widget, "winfo_children"):
        for child in widget.winfo_children():
            bind_ru_clipboard(child)


class RuInputDialog(ctk.CTkToplevel):
    def __init__(self, master=None, text="Введите значение:", title="Ввод"):
        super().__init__(master)
        self._result = None
        self.title(title)
        self.geometry("360x185")
        self.resizable(False, False)
        self.grab_set()
        self.lift()

        ctk.CTkLabel(self, text=text, font=(FONT, 14)).pack(pady=(20, 10))
        self.entry = ctk.CTkEntry(self, width=280, height=34, font=(FONT, 13))
        self.entry.pack(pady=(0, 16))
        self.entry.focus_set()
        bind_ru_clipboard(self.entry)

        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(pady=(0, 14))
        ctk.CTkButton(btn_frame, text="ОК", width=120, height=34, command=self._on_ok).pack(
            side="left", padx=8
        )
        ctk.CTkButton(
            btn_frame,
            text="Отмена",
            width=120,
            height=34,
            fg_color="#64748b",
            hover_color="#475569",
            command=self._on_cancel,
        ).pack(side="left", padx=8)

        self.entry.bind("<Return>", lambda _e: self._on_ok())
        self.bind("<Escape>", lambda _e: self._on_cancel())
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

    def _on_ok(self):
        self._result = self.entry.get()
        self.destroy()

    def _on_cancel(self):
        self._result = None
        self.destroy()

    def get_input(self):
        self.master.wait_window(self)
        return self._result


def calc_default_month_norm(year, month, weekly_hours=40.0):
    daily_h = float(weekly_hours) / 5.0
    if year == 2026 and month in CALENDAR_2026 and float(weekly_hours) == 40.0:
        _, _pre_cut, norm_h = CALENDAR_2026[month]
        return float(norm_h)

    days_in_month = calendar.monthrange(year, month)[1]
    workdays = 0
    pre_cut_hours = 0.0
    for d in range(1, days_in_month + 1):
        wd = calendar.weekday(year, month, d)
        if wd < 5 and (month, d) not in FIXED_HOLIDAYS_MD:
            workdays += 1
            if (month, d) in PRE_HOLIDAYS_MD:
                pre_cut_hours += 1.0
    return round(max(0.0, workdays * daily_h - pre_cut_hours), 1)


def resolve_month_norm(year, month):
    saved = get_month_norm_from_db(year, month)
    if saved is not None and saved > 0:
        return float(saved), "задана для месяца"
    if year == 2026 and month in CALENDAR_2026:
        return calc_default_month_norm(year, month), "произв. календарь 2026"
    return calc_default_month_norm(year, month), "календарь с праздниками"


def make_date_key(day, month, year):
    return f"{int(day):02d}.{int(month):02d}.{int(year)}"


def fmt_date(date_key):
    parts = date_key.split(".")
    if len(parts) == 3:
        d, m, y = parts
        return f"{int(d):02d}.{int(m):02d}.{y}"
    return date_key


def _fatigue_index(hours, nights, norm_hours=DEFAULT_NORM_HOURS):
    fn = predict_fatigue_fn
    if fn is not None:
        base_pred = float(fn(hours, nights))
        if norm_hours and norm_hours > 0:
            ratio_delta = (hours / float(norm_hours)) - (hours / float(DEFAULT_NORM_HOURS))
            adjusted = base_pred + ratio_delta * 55.0
        else:
            adjusted = base_pred
        return int(max(0, min(100, round(adjusted))))
    norm_val = float(norm_hours) if norm_hours and norm_hours > 0 else float(DEFAULT_NORM_HOURS)
    return int(round(min(100, hours / norm_val * 70 + nights * 6)))



def get_optimization_suggestions(drivers, year, month, norm_hours=DEFAULT_NORM_HOURS):
    norm_val = float(norm_hours) if norm_hours and norm_hours > 0 else float(DEFAULT_NORM_HOURS)
    month_suffix = f".{month:02d}.{year}"
    overload, underload = [], []
    for drv in drivers:
        hours = sum(h for d, h in drv["shifts"].items() if d.endswith(month_suffix))
        if hours > norm_val:
            overload.append((drv, hours))
        elif hours < norm_val * 0.8:
            underload.append((drv, hours))

    if not overload:
        return [f"Переработок сверх нормы ({norm_val:g} ч) не обнаружено – график сбалансирован."]

    suggestions = []
    for drv, hours in overload:
        excess = hours - norm_val
        heavy_days = sorted(
            (d for d, h in drv["shifts"].items() if d.endswith(month_suffix) and h > 8),
            key=lambda s: int(s.split(".")[0]),
        )
        for date_key in heavy_days:
            if excess <= 0:
                break
            for i, (target, t_hours) in enumerate(underload):
                if date_key in target["shifts"]:
                    continue
                move = min(excess, drv["shifts"][date_key] - 8)
                if move <= 0:
                    break
                suggestions.append(
                    f"{drv['name']} – {fmt_date(date_key)}: передать {move:g} ч водителю "
                    f"{target['name']} (свободен в этот день, отработано: {t_hours:g} ч)"
                )
                underload[i] = (target, t_hours + move)
                excess -= move
                if excess <= 0:
                    break
        if excess > 0:
            suggestions.append(
                f"{drv['name']}: переработка {hours - norm_val:g} ч сверх нормы ({norm_val:g} ч) – "
                f"свободных водителей для передачи не найдено, рассмотрите найм или перенос смен."
            )
    return suggestions


class MainApp(ctk.CTk):
    def __init__(self, username):
        super().__init__()
        self.username = username
        self.title(APP_TITLE)
        self.geometry("1360x760")
        self.minsize(1120, 650)
        ctk.set_appearance_mode("light")
        self.configure(fg_color="#f8fafc")

        self.current_year = datetime.now().year
        self.current_month = datetime.now().month
        self.search_query = ""
        self.all_drivers = get_all_drivers()
        self.nights_map = get_nights_map(self.current_year, self.current_month)
        self.norm_hours, self.norm_source = resolve_month_norm(
            self.current_year, self.current_month
        )
        self._last_transfer_plan = None

        self.month_label = None
        self.norm_btn = None
        self.search_entry = None
        self.summary_label = None
        self.tree_container = None
        self.day_cols = []
        self.calendar_tree = None
        self.fatigue_tree = None
        self.opt_text = None
        self.history_tree = None

        self._configure_treeview_style()

        self.nav_bar = ctk.CTkFrame(
            self,
            fg_color="#eef2f6",
            corner_radius=12,
            border_width=1,
            border_color="#d5dde6",
        )
        self.nav_bar.pack(fill="x", padx=14, pady=(12, 6))

        self.nav_buttons = {}
        self.page_frames = {}
        self.content_area = ctk.CTkFrame(self, fg_color="transparent")
        self.content_area.pack(fill="both", expand=True, padx=14, pady=(0, 14))

        for key, title in TAB_ITEMS:
            page = ctk.CTkFrame(
                self.content_area,
                fg_color="#ffffff",
                corner_radius=12,
                border_width=1,
                border_color="#dce3ec",
            )
            self.page_frames[key] = page

            btn = ctk.CTkButton(
                self.nav_bar,
                text=title,
                height=36,
                corner_radius=8,
                font=(FONT, 13, "bold"),
                border_width=1,
                command=lambda k=key: self.select_tab(k),
            )
            btn.pack(side="left", padx=5, pady=6)
            self.nav_buttons[key] = btn

        ctk.CTkLabel(
            self.nav_bar,
            text=f"Диспетчер: {self.username}",
            font=(FONT, 12),
            text_color="#475569",
        ).pack(side="right", padx=(6, 10))

        ctk.CTkButton(
            self.nav_bar,
            text="Выйти",
            height=36,
            width=96,
            corner_radius=8,
            font=(FONT, 12, "bold"),
            fg_color="#dc2626",
            hover_color="#b91c1c",
            text_color="#ffffff",
            command=self.logout,
        ).pack(side="right", padx=(4, 8), pady=6)

        self.active_tab = "Табель"
        self.build_calendar_tab()
        self.build_fatigue_tab()
        self.build_optimization_tab()
        self.build_history_tab()
        self.select_tab(self.active_tab)

    def logout(self):
        log_action(self.username, "Выход (диспетчер)")
        self.destroy()
        try:
            from ui.auth_window import AuthApp
        except ImportError:
            from auth_window import AuthApp
        AuthApp().mainloop()

    def _configure_treeview_style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Custom.Treeview",
            font=(FONT, 11),
            rowheight=28,
            background="#ffffff",
            fieldbackground="#ffffff",
            foreground="#1f2937",
            borderwidth=0,
        )
        style.configure(
            "Custom.Treeview.Heading",
            font=(FONT, 11, "bold"),
            background="#f1f5f9",
            foreground="#0f172a",
            relief="flat",
            padding=(4, 6),
        )
        style.map("Custom.Treeview.Heading", background=[("active", "#e2e8f0")])

    def select_tab(self, key):
        self.active_tab = key
        for k, btn in self.nav_buttons.items():
            if k == key:
                btn.configure(
                    fg_color="#1d4ed8",
                    hover_color="#1e40af",
                    text_color="#ffffff",
                    border_color="#1d4ed8",
                )
            else:
                btn.configure(
                    fg_color="#ffffff",
                    hover_color="#e6ecf2",
                    text_color="#334155",
                    border_color="#cbd5e1",
                )
        for k, page in self.page_frames.items():
            if k == key:
                page.pack(fill="both", expand=True)
            else:
                page.pack_forget()

    def _filtered_drivers(self):
        q = self.search_query.strip().lower()
        if not q:
            return self.all_drivers
        return [d for d in self.all_drivers if q in d["name"].lower()]

    def build_calendar_tab(self):
        tab = self.page_frames["Табель"]

        top = ctk.CTkFrame(tab, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(10, 4))

        ctk.CTkButton(
            top,
            text="<",
            width=34,
            height=32,
            corner_radius=8,
            fg_color="#e2e8f0",
            hover_color="#cbd5e1",
            text_color="#0f172a",
            command=lambda: self.change_month(-1),
        ).pack(side="left", padx=2)
        self.month_label = ctk.CTkLabel(
            top, text="", font=(FONT, 15, "bold"), width=145, anchor="w"
        )
        self.month_label.pack(side="left", padx=6)
        ctk.CTkButton(
            top,
            text=">",
            width=34,
            height=32,
            corner_radius=8,
            fg_color="#e2e8f0",
            hover_color="#cbd5e1",
            text_color="#0f172a",
            command=lambda: self.change_month(1),
        ).pack(side="left", padx=2)

        self.norm_btn = ctk.CTkButton(
            top,
            text="",
            height=32,
            corner_radius=8,
            command=self.edit_month_norm,
            width=180,
            fg_color="#2563eb",
            hover_color="#1d4ed8",
        )
        self.norm_btn.pack(side="left", padx=(10, 6))

        self.search_entry = ctk.CTkEntry(
            top, placeholder_text="Поиск по ФИО...", width=180, height=32
        )
        self.search_entry.pack(side="left", padx=(4, 6))
        self.search_entry.bind("<KeyRelease>", self._on_search_change)
        bind_ru_clipboard(self.search_entry)

        ctk.CTkButton(
            top,
            text="Обновить",
            height=32,
            corner_radius=8,
            fg_color="#475569",
            hover_color="#334155",
            command=self.refresh_data,
            width=92,
        ).pack(side="right", padx=3)
        ctk.CTkButton(
            top,
            text="Экспорт Excel",
            height=32,
            corner_radius=8,
            fg_color="#0f766e",
            hover_color="#115e59",
            command=self.export_excel,
            width=122,
        ).pack(side="right", padx=3)
        ctk.CTkButton(
            top,
            text="Импорт Excel",
            height=32,
            corner_radius=8,
            fg_color="#0369a1",
            hover_color="#0284c7",
            command=self.import_excel,
            width=122,
        ).pack(side="right", padx=3)

        actions = ctk.CTkFrame(tab, fg_color="transparent")
        actions.pack(fill="x", padx=12, pady=(2, 4))

        ctk.CTkButton(
            actions,
            text="Добавить водителя",
            height=32,
            corner_radius=8,
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            command=self.add_driver,
            width=145,
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            actions,
            text="Удалить водителя",
            height=32,
            corner_radius=8,
            command=self.delete_driver,
            width=138,
            fg_color="#dc2626",
            hover_color="#b91c1c",
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            actions,
            text="Автозаполнение",
            height=32,
            corner_radius=8,
            fg_color="#0284c7",
            hover_color="#0369a1",
            command=self.open_autofill_dialog,
            width=136,
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            actions,
            text="Создать ЛК",
            height=32,
            corner_radius=8,
            fg_color="#7c3aed",
            hover_color="#6d28d9",
            command=self.create_driver_account,
            width=112,
        ).pack(side="left", padx=(0, 6))

        self.summary_label = ctk.CTkLabel(
            tab, text="", font=(FONT, 12), text_color="#475569", anchor="w"
        )
        self.summary_label.pack(fill="x", padx=12, pady=(2, 6))

        self.tree_container = ctk.CTkFrame(tab, fg_color="#f8fafc", corner_radius=8)
        self.tree_container.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.update_calendar_view()

    def create_driver_account(self):
        if self.calendar_tree is None or not self.calendar_tree.selection():
            messagebox.showwarning("Внимание", "Выберите водителя в таблице!")
            return

        vals = self.calendar_tree.item(self.calendar_tree.selection()[0], "values")
        driver_id = int(vals[0])
        driver_name = vals[1]

        dialog = ctk.CTkToplevel(self)
        dialog.title(f"Аккаунт для {driver_name}")
        dialog.geometry("380x340")
        dialog.grab_set()
        dialog.lift()

        ctk.CTkLabel(
            dialog, text=f"Создание ЛК для:\n{driver_name}", font=(FONT, 14, "bold")
        ).pack(pady=(15, 10))

        entry_login = ctk.CTkEntry(dialog, placeholder_text="Логин (мин. 3 символа)", width=280)
        entry_login.pack(pady=5)

        pass_frame = ctk.CTkFrame(dialog, fg_color="transparent", width=280, height=34)
        pass_frame.pack(pady=5)
        pass_frame.pack_propagate(False)

        entry_pass = ctk.CTkEntry(pass_frame, placeholder_text="Пароль", show="•", width=240, height=34)
        entry_pass.pack(side="left", fill="both", expand=True)

        def toggle_password():
            if entry_pass.cget("show") == "•":
                entry_pass.configure(show="")
                btn_show.configure(text="🙈")
            else:
                entry_pass.configure(show="•")
                btn_show.configure(text="👁")

        btn_show = ctk.CTkButton(
            pass_frame, text="👁", width=34, height=34,
            fg_color="transparent", hover_color="#eef2f6",
            text_color="#475569", command=toggle_password
        )
        btn_show.pack(side="left", padx=(6, 0))

        ctk.CTkLabel(
            dialog, text="Требования: мин. 8 символов,\nзаглавная буква, цифра, спецсимвол (!@#$%)",
            text_color="#64748b", font=(FONT, 11)
        ).pack(pady=(0, 10))

        def save():
            login = entry_login.get().strip()
            password = entry_pass.get()

            if len(login) < 3:
                messagebox.showerror("Ошибка", "Логин должен быть не короче 3 символов!")
                return

            if (len(password) < 8 or not re.search(r"[A-Z]", password) or
                    not re.search(r"[0-9]", password) or
                    not re.search(r"[!@#$%^&*(),.?\":{}|<>]", password)):
                messagebox.showerror(
                    "Ошибка",
                    "Пароль не соответствует требованиям:\n"
                    "мин. 8 символов, заглавная буква, цифра и спецсимвол."
                )
                return

            if register_user(login, password, role="driver", driver_id=driver_id):
                log_action(
                    self.username,
                    f"Создал аккаунт для водителя {driver_name} (логин: {login})",
                )
                messagebox.showinfo("Успех", f"Аккаунт создан!\nЛогин: {login}")
                dialog.destroy()
            else:
                messagebox.showerror("Ошибка", "Логин уже занят!")

        ctk.CTkButton(dialog, text="Создать", width=200, height=36, command=save).pack(pady=10)


    def import_excel(self):
        chosen = filedialog.askopenfilename(
            title="Выберите файл для импорта табеля",
            filetypes=[("Таблицы Excel", "*.xlsx")],
        )
        if not chosen:
            return

        try:
            count = import_month_from_excel(chosen, self.current_year, self.current_month)
            log_action(self.username, f"Импорт табеля из Excel: {chosen}")
            self.refresh_data()
            messagebox.showinfo("Успех", f"Успешно импортировано водителей: {count}")
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось импортировать данные:\n{e}")

    @staticmethod
    def _is_work_day_by_template(year, month, day, template_name, offset=0):
        wd = calendar.weekday(year, month, day)
        if template_name == "5/2 (будни)":
            return wd < 5 and (month, day) not in FIXED_HOLIDAYS_MD
        if template_name == "2/2":
            return ((day - 1 + offset) % 4) < 2
        if template_name == "1/3 (сутки через трое)":
            return ((day - 1 + offset) % 4) == 0
        return wd < 5

    def open_autofill_dialog(self):
        target_driver = None
        if self.calendar_tree is not None and self.calendar_tree.selection():
            vals = self.calendar_tree.item(self.calendar_tree.selection()[0], "values")
            did = int(str(vals[0]))
            target_driver = next((d for d in self.all_drivers if d["id"] == did), None)

        top = ctk.CTkToplevel(self)
        top.title("Автозаполнение графика")
        top.geometry("410x330")
        top.grab_set()
        top.lift()

        month_name = f"{MONTHS[self.current_month]} {self.current_year}"
        ctk.CTkLabel(
            top, text=f"Автозаполнение – {month_name}", font=(FONT, 15, "bold")
        ).pack(pady=(12, 6))

        scope_var = ctk.StringVar(value="selected" if target_driver else "all")
        scope_row = ctk.CTkFrame(top, fg_color="transparent")
        scope_row.pack(pady=4)
        ctk.CTkRadioButton(
            scope_row, text="Все водители", variable=scope_var, value="all"
        ).pack(side="left", padx=10)
        sel_label = (
            f"Выбранный ({target_driver['name']})"
            if target_driver
            else "Выбранный водитель"
        )
        ctk.CTkRadioButton(
            scope_row,
            text=sel_label,
            variable=scope_var,
            value="selected",
            state="normal" if target_driver else "disabled",
        ).pack(side="left", padx=10)

        tpl_row = ctk.CTkFrame(top, fg_color="transparent")
        tpl_row.pack(pady=6)
        ctk.CTkLabel(tpl_row, text="Шаблон:").pack(side="left", padx=(0, 8))
        tpl_menu = ctk.CTkOptionMenu(
            tpl_row,
            values=["5/2 (будни)", "2/2", "1/3 (сутки через трое)"],
            width=210,
        )
        tpl_menu.pack(side="left")

        hours_row = ctk.CTkFrame(top, fg_color="transparent")
        hours_row.pack(pady=6)
        ctk.CTkLabel(hours_row, text="Часов в смену:").pack(side="left", padx=(0, 8))
        hours_entry = ctk.CTkEntry(hours_row, width=90, justify="center")
        hours_entry.pack(side="left")
        hours_entry.insert(0, "8")
        bind_ru_clipboard(hours_entry)

        overwrite_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            top, text="Перезаписывать уже заполненные дни", variable=overwrite_var
        ).pack(pady=6)

        def apply_template():
            raw_h = hours_entry.get().strip().replace(",", ".")
            try:
                shift_h = float(raw_h)
                if not (0 < shift_h <= 24):
                    raise ValueError
            except ValueError:
                messagebox.showerror("Ошибка", "Введите длительность смены от 0 до 24 ч")
                return

            tpl = tpl_menu.get()
            drivers_to_fill = (
                [target_driver]
                if scope_var.get() == "selected" and target_driver
                else self.all_drivers
            )
            if not drivers_to_fill:
                messagebox.showwarning("Внимание", "Нет водителей для заполнения")
                return

            days_in_month = calendar.monthrange(self.current_year, self.current_month)[1]
            updated_cells = 0
            for idx, drv in enumerate(drivers_to_fill):
                for d in range(1, days_in_month + 1):
                    if not self._is_work_day_by_template(
                            self.current_year, self.current_month, d, tpl, offset=idx
                    ):
                        continue
                    date_key = make_date_key(d, self.current_month, self.current_year)
                    if not overwrite_var.get() and date_key in drv["shifts"]:
                        continue
                    update_shift(drv["id"], date_key, shift_h)
                    updated_cells += 1

            log_action(
                self.username,
                f"Автозаполнение ({tpl}, {shift_h:g} ч) за {month_name.lower()}: обновлено смен – {updated_cells}",
            )
            self.refresh_data()
            top.destroy()
            messagebox.showinfo("Готово", f"Заполнено смен: {updated_cells}")

        ctk.CTkButton(top, text="Применить", width=160, height=36, command=apply_template).pack(
            pady=10
        )

    def edit_month_norm(self):
        top = ctk.CTkToplevel(self)
        top.title("Норма рабочих часов месяца")
        top.geometry("390x230")
        top.grab_set()
        top.lift()

        month_name = f"{MONTHS[self.current_month]} {self.current_year}"
        auto_norm = calc_default_month_norm(self.current_year, self.current_month)
        ctk.CTkLabel(
            top,
            text=f"{month_name}\nТекущая норма: {self.norm_hours:g} ч ({self.norm_source})",
            font=(FONT, 13, "bold"),
        ).pack(pady=(14, 8))

        entry = ctk.CTkEntry(top, width=160, justify="center")
        entry.pack(pady=6)
        entry.insert(0, f"{self.norm_hours:g}")
        entry.focus_set()
        bind_ru_clipboard(entry)

        def save_norm(_event=None):
            raw = entry.get().strip().replace(",", ".")
            try:
                val = float(raw)
                if not (20 <= val <= 400):
                    raise ValueError
            except ValueError:
                messagebox.showerror("Ошибка", "Введите норму часов от 20 до 400")
                return
            set_month_norm_in_db(self.current_year, self.current_month, val)
            log_action(
                self.username, f"Задана норма часов за {month_name.lower()} – {val:g} ч"
            )
            self.refresh_data()
            top.destroy()

        def reset_to_auto():
            set_month_norm_in_db(self.current_year, self.current_month, auto_norm)
            log_action(
                self.username,
                f"Норма за {month_name.lower()} установлена по календарю – {auto_norm:g} ч",
            )
            self.refresh_data()
            top.destroy()

        btn_row = ctk.CTkFrame(top, fg_color="transparent")
        btn_row.pack(pady=10)
        ctk.CTkButton(btn_row, text="Сохранить", width=120, command=save_norm).pack(
            side="left", padx=5
        )
        ctk.CTkButton(
            btn_row,
            text="По календарю",
            width=120,
            fg_color="#5c6f7b",
            hover_color="#45545e",
            command=reset_to_auto,
        ).pack(side="left", padx=5)
        entry.bind("<Return>", save_norm)

    def _on_search_change(self, _event=None):
        if self.search_entry is not None:
            self.search_query = self.search_entry.get()
        self.update_calendar_view()

    def update_calendar_view(self):
        if self.tree_container is None:
            return
        for widget in self.tree_container.winfo_children():
            widget.destroy()
        if self.month_label is not None:
            self.month_label.configure(text=f"{MONTHS[self.current_month]} {self.current_year}")
        if self.norm_btn is not None:
            self.norm_btn.configure(text=f"Норма месяца: {self.norm_hours:g} ч")

        days_in_month = calendar.monthrange(self.current_year, self.current_month)[1]
        self.day_cols = [str(d) for d in range(1, days_in_month + 1)]
        columns = ["id", "name", "nights"] + self.day_cols + ["total", "norm_col"]

        tree = ttk.Treeview(
            self.tree_container,
            style="Custom.Treeview",
            columns=columns,
            show="headings",
            height=18,
        )
        self.calendar_tree = tree
        vsb = ttk.Scrollbar(self.tree_container, orient="vertical", command=tree.yview)
        hsb = ttk.Scrollbar(self.tree_container, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        self.tree_container.grid_rowconfigure(0, weight=1)
        self.tree_container.grid_columnconfigure(0, weight=1)

        for col, width, title in [("id", 44, "ID"), ("name", 210, "ФИО"), ("nights", 66, "Ночн.")]:
            tree.heading(col, text=title)
            tree.column(col, width=width, anchor="center")
        for d in self.day_cols:
            tree.heading(d, text=d)
            tree.column(d, width=36, anchor="center")
        tree.heading("total", text="Итого")
        tree.column("total", width=66, anchor="center")
        tree.heading("norm_col", text="Норма")
        tree.column("norm_col", width=66, anchor="center")

        tree.tag_configure("danger", background="#fecaca")
        tree.tag_configure("warn", background="#fef08a")

        shown_drivers = self._filtered_drivers()
        overload_cnt = 0
        warn_cnt = 0
        total_month_hours = 0.0
        model = ai_model_obj

        for drv in shown_drivers:
            nights = self.nights_map.get(drv["id"], 0)
            cells, total = [], 0.0
            for d in self.day_cols:
                date_key = make_date_key(int(d), self.current_month, self.current_year)
                hours = drv["shifts"].get(date_key)
                cells.append(f"{hours:g}" if hours else "–")
                if hours:
                    total += hours
            total_month_hours += total

            ml_status = None
            if model is not None and hasattr(model, "evaluate_driver_norm"):
                ml_res = model.evaluate_driver_norm(
                    {**drv, "nights": nights},
                    self.current_year,
                    self.current_month,
                    self.norm_hours,
                )
                if isinstance(ml_res, dict):
                    ml_status = ml_res.get("status")

            if total > self.norm_hours or ml_status == "overload":
                tag = "danger"
                overload_cnt += 1
            elif total > self.norm_hours * 0.85:
                tag = "warn"
                warn_cnt += 1
            else:
                tag = ""
            tree.insert(
                "",
                "end",
                values=(drv["id"], drv["name"], nights, *cells, f"{total:g}", f"{self.norm_hours:g}"),
                tags=(tag,),
            )

        if self.summary_label is not None:
            self.summary_label.configure(
                text=(
                    f"Водителей: {len(shown_drivers)} (всего: {len(self.all_drivers)})  |  "
                    f"Отработано: {total_month_hours:g} ч  |  "
                    f"Норма месяца: {self.norm_hours:g} ч ({self.norm_source})  |  "
                    f"Переработка: {overload_cnt}  |  Близко к норме: {warn_cnt}"
                )
            )
        tree.bind("<Double-1>", self.on_cell_double_click)

    def on_cell_double_click(self, event):
        if self.calendar_tree is None:
            return
        row_id = self.calendar_tree.identify_row(event.y)
        col = self.calendar_tree.identify_column(event.x)
        if not row_id or not col:
            return
        col_num = int(col.replace("#", ""))
        values = self.calendar_tree.item(row_id, "values")
        driver_id, driver_name = int(str(values[0])), str(values[1])

        if col_num == 3:
            self.ask_nights(driver_id, driver_name, str(values[2]))
            return

        if col_num < 4 or col_num > 3 + len(self.day_cols):
            return
        day = col_num - 3
        date_key = make_date_key(day, self.current_month, self.current_year)
        self.ask_hours(driver_id, driver_name, date_key, str(values[2 + day]))

    def ask_hours(self, driver_id, driver_name, date_key, current):
        top = ctk.CTkToplevel(self)
        top.title("Редактирование смены")
        top.geometry("330x235")
        top.grab_set()
        top.lift()

        ctk.CTkLabel(top, text=f"{driver_name}\n{fmt_date(date_key)}", font=(FONT, 14, "bold")).pack(
            pady=(12, 8)
        )
        entry = ctk.CTkEntry(top, width=160, justify="center")
        entry.pack(pady=5)
        if current and current != "–":
            entry.insert(0, current)
        entry.focus_set()
        bind_ru_clipboard(entry)
        ctk.CTkLabel(top, text="Пустое поле – удалить смену (0..24 ч)", text_color="gray50").pack(
            pady=(2, 6)
        )

        def save_val(_event=None):
            new_val = entry.get().strip().replace(",", ".")
            try:
                hours = float(new_val) if new_val else None
                if hours is not None and not (0 < hours <= 24):
                    raise ValueError
            except ValueError:
                messagebox.showerror("Ошибка", "Введите число от 0 до 24 или оставьте поле пустым")
                return
            update_shift(driver_id, date_key, hours)
            log_action(
                self.username,
                f"{driver_name}: смена {fmt_date(date_key)} – "
                + (f"{hours:g} ч" if hours is not None else "удалена"),
            )
            self.refresh_data()
            top.destroy()

        entry.bind("<Return>", save_val)
        ctk.CTkButton(top, text="Сохранить", command=save_val).pack(pady=8)

    def ask_nights(self, driver_id, driver_name, current):
        top = ctk.CTkToplevel(self)
        top.title("Ночные смены")
        top.geometry("350x235")
        top.grab_set()
        top.lift()

        month_name = f"{MONTHS[self.current_month]} {self.current_year}"
        ctk.CTkLabel(top, text=f"{driver_name}\n{month_name}", font=(FONT, 14, "bold")).pack(
            pady=(12, 8)
        )
        entry = ctk.CTkEntry(top, width=160, justify="center")
        entry.pack(pady=5)
        entry.insert(0, str(current))
        entry.focus_set()
        bind_ru_clipboard(entry)
        ctk.CTkLabel(
            top, text="Количество ночных смен за месяц (0..31)", text_color="gray50"
        ).pack(pady=(2, 6))

        def save_val(_event=None):
            try:
                nights = int(entry.get().strip())
                if not (0 <= nights <= 31):
                    raise ValueError
            except ValueError:
                messagebox.showerror("Ошибка", "Введите целое число от 0 до 31")
                return
            set_nights(driver_id, self.current_year, self.current_month, nights)
            log_action(
                self.username, f"{driver_name}: ночных смен за {month_name.lower()} – {nights}"
            )
            self.refresh_data()
            top.destroy()

        entry.bind("<Return>", save_val)
        ctk.CTkButton(top, text="Сохранить", command=save_val).pack(pady=8)

    def change_month(self, step):
        self.current_month += step
        if self.current_month > 12:
            self.current_month, self.current_year = 1, self.current_year + 1
        elif self.current_month < 1:
            self.current_month, self.current_year = 12, self.current_year - 1
        self.refresh_data()

    def refresh_data(self):
        self._last_transfer_plan = None
        self.all_drivers = get_all_drivers()
        self.nights_map = get_nights_map(self.current_year, self.current_month)
        self.norm_hours, self.norm_source = resolve_month_norm(
            self.current_year, self.current_month
        )
        self.update_calendar_view()
        self.update_fatigue_view()

    def add_driver(self):
        dialog = RuInputDialog(self, text="Введите ФИО водителя:", title="Новый водитель")
        name = dialog.get_input()
        if not name or not name.strip():
            return
        add_driver_to_db(name.strip())
        log_action(self.username, f"Добавил водителя {name.strip()}")
        self.refresh_data()

    def delete_driver(self):
        if self.calendar_tree is None or not self.calendar_tree.selection():
            messagebox.showwarning("Внимание", "Выберите водителя в таблице!")
            return
        values = self.calendar_tree.item(self.calendar_tree.selection()[0], "values")
        driver_id, driver_name = int(str(values[0])), str(values[1])
        if messagebox.askyesno("Подтверждение", f"Удалить водителя {driver_name}?"):
            delete_driver_from_db(driver_id)
            log_action(self.username, f"Удалил водителя {driver_name}")
            self.refresh_data()

    def export_excel(self):
        default_name = f"report_{self.current_month:02d}_{self.current_year}.xlsx"
        chosen = filedialog.asksaveasfilename(
            title="Сохранить табель в Excel",
            initialfile=default_name,
            defaultextension=".xlsx",
            filetypes=[("Таблицы Excel", "*.xlsx")],
        )
        filename = chosen if chosen else default_name
        export_month_to_excel(
            self.all_drivers,
            self.current_year,
            self.current_month,
            self.nights_map,
            filename,
            norm_hours=self.norm_hours,
        )
        log_action(self.username, f"Экспорт табеля в Excel ({self.norm_hours:g} ч): {filename}")
        messagebox.showinfo("Успех", f"Отчёт сохранён:\n{filename}")

    def build_fatigue_tab(self):
        tab = self.page_frames["Утомляемость"]
        ctk.CTkLabel(tab, text="Индекс утомляемости за месяц", font=(FONT, 16, "bold")).pack(
            pady=(12, 8)
        )

        self.fatigue_tree = ttk.Treeview(
            tab,
            style="Custom.Treeview",
            columns=("name", "hours", "norm", "nights", "index", "status"),
            show="headings",
            height=15,
        )
        for col, width, title in [
            ("name", 240, "ФИО"),
            ("hours", 90, "Часы"),
            ("norm", 95, "Норма"),
            ("nights", 110, "Ночн. смен"),
            ("index", 110, "Индекс"),
            ("status", 150, "Статус"),
        ]:
            self.fatigue_tree.heading(col, text=title)
            self.fatigue_tree.column(col, width=width, anchor="center")
        self.fatigue_tree.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.fatigue_tree.tag_configure("danger", background="#fecaca")
        self.fatigue_tree.tag_configure("warn", background="#fef08a")
        self.update_fatigue_view()

    def update_fatigue_view(self):
        if self.fatigue_tree is None:
            return
        for item in self.fatigue_tree.get_children():
            self.fatigue_tree.delete(item)
        month_suffix = f".{self.current_month:02d}.{self.current_year}"
        for drv in self.all_drivers:
            hours = sum(h for d, h in drv["shifts"].items() if d.endswith(month_suffix))
            nights = self.nights_map.get(drv["id"], 0)
            index = _fatigue_index(hours, nights, norm_hours=self.norm_hours)
            if index >= 75:
                status, tag = "Критическая", "danger"
            elif index >= 50:
                status, tag = "Повышенная", "warn"
            else:
                status, tag = "Норма", ""
            self.fatigue_tree.insert(
                "",
                "end",
                values=(drv["name"], f"{hours:g}", f"{self.norm_hours:g}", nights, index, status),
                tags=(tag,),
            )

    def build_optimization_tab(self):
        tab = self.page_frames["Оптимизация"]
        btn_bar = ctk.CTkFrame(tab, fg_color="transparent")
        btn_bar.pack(pady=(12, 8))

        ctk.CTkButton(
            btn_bar,
            text="Проверить график текущего месяца",
            command=self.run_optimization,
            width=260,
            height=38,
            corner_radius=8,
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            font=(FONT, 13, "bold"),
        ).pack(side="left", padx=6)

        ctk.CTkButton(
            btn_bar,
            text="Применить рекомендации",
            command=self.apply_optimization_transfers,
            width=210,
            height=38,
            corner_radius=8,
            fg_color="#0f766e",
            hover_color="#115e59",
            font=(FONT, 13, "bold"),
        ).pack(side="left", padx=6)

        self.opt_text = ctk.CTkTextbox(tab, font=(FONT, 13), wrap="word")
        self.opt_text.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.opt_text.insert(
            "1.0",
            "Нажмите кнопку – система проанализирует график с учётом нормы месяца "
            "и предложит, кому передать лишние часы.",
        )
        self.opt_text.configure(state="disabled")
        bind_ru_clipboard(self.opt_text)

    def _compute_transfer_plan(self):
        norm_val = (
            float(self.norm_hours)
            if self.norm_hours and self.norm_hours > 0
            else float(DEFAULT_NORM_HOURS)
        )
        month_suffix = f".{self.current_month:02d}.{self.current_year}"

        sim_shifts = {
            drv["id"]: {
                str(k): float(v)
                for k, v in drv["shifts"].items()
                if str(k).endswith(month_suffix) and v
            }
            for drv in self.all_drivers
        }

        overload, underload = [], []
        for drv in self.all_drivers:
            m_shifts = sim_shifts[drv["id"]]
            hours = round(sum(m_shifts.values()), 1)
            if hours > norm_val:
                overload.append((drv, hours))
            elif hours < norm_val * 0.8:
                work_days = {
                    int(str(k).split(".")[0]) for k, h in m_shifts.items() if float(h) > 0
                }
                underload.append(
                    {"drv": drv, "hours": hours, "work_days": work_days, "shifts": m_shifts}
                )

        underload.sort(key=lambda x: (x["hours"], x["drv"]["id"]))

        def would_exceed_streak(work_days_set, target_day, max_streak=MAX_STREAK_DAYS):
            s = set(work_days_set) | {target_day}
            streak = 1
            d_left = target_day - 1
            while d_left in s:
                streak += 1
                d_left -= 1
            d_right = target_day + 1
            while d_right in s:
                streak += 1
                d_right += 1
            return streak > max_streak

        plan = []
        for drv, hours in overload:
            don_shifts = sim_shifts[drv["id"]]
            excess = round(hours - norm_val, 1)

            for floor_h in (8.0, 4.0):
                if excess <= 0:
                    break
                candidate_days = sorted(
                    (
                        d
                        for d, h in don_shifts.items()
                        if h and float(h) > floor_h
                    ),
                    key=lambda s: int(str(s).split(".")[0]),
                )
                for date_key in candidate_days:
                    if excess <= 0:
                        break
                    day_num = int(str(date_key).split(".")[0])

                    for allow_top_up in (False, True):
                        if excess <= 0:
                            break
                        for item in underload:
                            if excess <= 0:
                                break
                            target = item["drv"]
                            current_day_h = round(float(item["shifts"].get(date_key, 0.0)), 1)
                            is_free_day = current_day_h <= 0

                            if is_free_day:
                                if allow_top_up:
                                    continue
                                if len(item["work_days"]) >= MAX_WORK_DAYS:
                                    continue
                                if would_exceed_streak(item["work_days"], day_num, max_streak=MAX_STREAK_DAYS):
                                    continue
                                day_capacity = MAX_SHIFT_HOURS
                                mode = "new_shift"
                            else:
                                if not allow_top_up:
                                    continue
                                day_capacity = round(MAX_SHIFT_HOURS - current_day_h, 1)
                                if day_capacity <= 0:
                                    continue
                                mode = "top_up"

                            remaining_to_norm = round(norm_val - item["hours"], 1)
                            if remaining_to_norm <= 0:
                                continue
                            donor_surplus = round(float(don_shifts.get(date_key, 0.0)) - floor_h, 1)
                            move = round(min(excess, donor_surplus, remaining_to_norm, day_capacity), 1)
                            if move <= 0:
                                continue

                            plan.append((drv["id"], drv["name"], target["id"], target["name"], date_key, move, mode))
                            don_shifts[date_key] = round(float(don_shifts[date_key]) - move, 1)
                            item["hours"] = round(item["hours"] + move, 1)
                            if is_free_day:
                                item["work_days"].add(day_num)
                            item["shifts"][date_key] = round(current_day_h + move, 1)
                            excess = round(excess - move, 1)
        return plan

    def apply_optimization_transfers(self):
        plan = (
            self._last_transfer_plan
            if self._last_transfer_plan is not None
            else self._compute_transfer_plan()
        )
        if not plan:
            messagebox.showinfo(
                "Балансировка",
                "Нет безопасных передач часов с учётом лимита смены, выходных и нормы месяца.",
            )
            return

        if not messagebox.askyesno(
                "Применение рекомендаций",
                f"Перенести часы по {len(plan)} пунктам в табеле текущего месяца?",
        ):
            return

        by_id = {d["id"]: d for d in self.all_drivers}
        applied = 0
        for src_id, _src_name, dst_id, _dst_name, date_key, move, _mode in plan:
            src_drv = by_id.get(src_id)
            dst_drv = by_id.get(dst_id)
            if not src_drv or not dst_drv or date_key not in src_drv["shifts"]:
                continue
            if float(src_drv["shifts"][date_key]) < move:
                continue
            new_src_h = round(float(src_drv["shifts"][date_key]) - move, 1)
            new_dst_h = round(float(dst_drv["shifts"].get(date_key, 0.0)) + move, 1)
            update_shift(src_id, date_key, new_src_h if new_src_h > 0 else None)
            update_shift(dst_id, date_key, new_dst_h)
            src_drv["shifts"][date_key] = new_src_h
            dst_drv["shifts"][date_key] = new_dst_h
            applied += 1

        self._last_transfer_plan = None
        if applied:
            log_action(
                self.username,
                f"Применена балансировка графика: выполнено переносов – {applied}",
            )
            self.refresh_data()
            self.run_optimization()
            messagebox.showinfo("Готово", f"Применено переносов: {applied}")

    def run_optimization(self):
        plan = self._compute_transfer_plan()
        self._last_transfer_plan = plan
        if plan:
            suggestions = [
                f"{src_name} – {fmt_date(date_key)}: передать {move:g} ч водителю "
                f"{dst_name} "
                + (
                    "(в свободную смену, с учётом выходных и нормы месяца)"
                    if mode == "new_shift"
                    else f"(докинуть в существующую смену, не более {MAX_SHIFT_HOURS:g} ч/д)"
                )
                for _src_id, src_name, _dst_id, dst_name, date_key, move, mode in plan
            ]
        else:
            suggestions = [
                "Безопасных передач часов не найдено: проверьте, есть ли водители с загрузкой "
                "ниже 80% нормы, доноры со сменами длиннее 4 ч и свободный лимит смены (до 12 ч/д)."
            ]
        if self.opt_text is not None:
            self.opt_text.configure(state="normal")
            self.opt_text.delete("1.0", "end")
            self.opt_text.insert("1.0", "\n".join("• " + s for s in suggestions))
            self.opt_text.configure(state="disabled")
        log_action(self.username, f"Запуск оптимизации графика (норма {self.norm_hours:g} ч)")

    def build_history_tab(self):
        tab = self.page_frames["История"]
        ctk.CTkButton(
            tab,
            text="Обновить",
            height=34,
            corner_radius=8,
            fg_color="#475569",
            hover_color="#334155",
            command=self.update_history_view,
        ).pack(pady=(12, 8))
        self.history_tree = ttk.Treeview(
            tab,
            style="Custom.Treeview",
            columns=("time", "user", "action"),
            show="headings",
            height=15,
        )
        for col, width, title in [
            ("time", 150, "Время"),
            ("user", 150, "Диспетчер"),
            ("action", 520, "Действие"),
        ]:
            self.history_tree.heading(col, text=title)
            self.history_tree.column(col, width=width, anchor="w")
        self.history_tree.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.update_history_view()

    def update_history_view(self):
        if self.history_tree is None:
            return
        for item in self.history_tree.get_children():
            self.history_tree.delete(item)
        for log in get_history():
            self.history_tree.insert("", "end", values=log)