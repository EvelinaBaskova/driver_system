import calendar
from datetime import datetime
from tkinter import ttk
import customtkinter as ctk

from utils.db_manager import (
    get_all_drivers,
    get_nights_map,
    get_month_norm_from_db,
    log_action,
)

try:
    from ui.main_window import resolve_month_norm
except ImportError:
    from main_window import resolve_month_norm

FONT = "Trebuchet MS"
MONTHS = [
    "", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
]


class DriverApp(ctk.CTk):
    def __init__(self, username, driver_id):
        super().__init__()
        self.username = username
        self.driver_id = driver_id
        self.title(f"Личный кабинет водителя — {username}")
        self.geometry("1160x680")
        self.minsize(920, 560)
        ctk.set_appearance_mode("light")
        self.configure(fg_color="#f8fafc")

        self.current_year = datetime.now().year
        self.current_month = datetime.now().month

        all_drivers = get_all_drivers()
        self.my_data = next((d for d in all_drivers if d["id"] == self.driver_id), None)
        if not self.my_data:
            self.my_data = {"name": "Неизвестно", "shifts": {}}

        self._configure_table_style()
        self.build_ui()

    def _configure_table_style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Driver.Treeview",
            font=(FONT, 11),
            rowheight=36,
            background="#ffffff",
            fieldbackground="#ffffff",
            foreground="#0f172a",
            borderwidth=0,
        )
        style.configure(
            "Driver.Treeview.Heading",
            font=(FONT, 11, "bold"),
            background="#f1f5f9",
            foreground="#0f172a",
            relief="flat",
            padding=(4, 8),
        )
        style.map("Driver.Treeview.Heading", background=[("active", "#e2e8f0")])

    def _make_stat_card(self, parent, title, value, accent="#0f172a", bg="#ffffff"):
        card = ctk.CTkFrame(
            parent,
            fg_color=bg,
            corner_radius=12,
            border_width=1,
            border_color="#dce3ec",
        )
        ctk.CTkLabel(
            card,
            text=title,
            font=(FONT, 12),
            text_color="#64748b",
            anchor="w",
        ).pack(anchor="w", padx=16, pady=(12, 2))
        lbl_val = ctk.CTkLabel(
            card,
            text=value,
            font=(FONT, 18, "bold"),
            text_color=accent,
            anchor="w",
        )
        lbl_val.pack(anchor="w", padx=16, pady=(0, 12))
        return card, lbl_val

    def build_ui(self):
        header = ctk.CTkFrame(
            self,
            fg_color="#ffffff",
            corner_radius=14,
            border_width=1,
            border_color="#dce3ec",
        )
        header.pack(fill="x", padx=20, pady=(16, 10))

        left_box = ctk.CTkFrame(header, fg_color="transparent")
        left_box.pack(side="left", padx=20, pady=14)

        driver_name = self.my_data.get("name") or "Неизвестно"
        initials = "".join(part[0].upper() for part in driver_name.split()[:2]) or "ВД"

        avatar = ctk.CTkLabel(
            left_box,
            text=initials,
            width=46,
            height=46,
            corner_radius=23,
            fg_color="#dbeafe",
            text_color="#1d4ed8",
            font=(FONT, 15, "bold"),
        )
        avatar.pack(side="left", padx=(0, 14))

        title_col = ctk.CTkFrame(left_box, fg_color="transparent")
        title_col.pack(side="left")

        ctk.CTkLabel(
            title_col,
            text=driver_name,
            font=(FONT, 19, "bold"),
            text_color="#0f172a",
            anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_col,
            text=f"Профиль водителя: {self.username}",
            font=(FONT, 12),
            text_color="#64748b",
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        ctk.CTkButton(
            header,
            text="Выйти",
            fg_color="#dc2626",
            hover_color="#b91c1c",
            text_color="#ffffff",
            width=104,
            height=36,
            corner_radius=10,
            font=(FONT, 13, "bold"),
            command=self.logout,
        ).pack(side="right", padx=20)

        nav = ctk.CTkFrame(self, fg_color="transparent")
        nav.pack(fill="x", padx=20, pady=(2, 8))

        ctk.CTkButton(
            nav,
            text="<",
            width=36,
            height=34,
            corner_radius=8,
            fg_color="#e2e8f0",
            text_color="#0f172a",
            hover_color="#cbd5e1",
            font=(FONT, 13, "bold"),
            command=lambda: self.change_month(-1),
        ).pack(side="left")

        self.month_label = ctk.CTkLabel(
            nav,
            text=f"{MONTHS[self.current_month]} {self.current_year}",
            font=(FONT, 16, "bold"),
            text_color="#0f172a",
            width=165,
            anchor="w",
        )
        self.month_label.pack(side="left", padx=12)

        ctk.CTkButton(
            nav,
            text=">",
            width=36,
            height=34,
            corner_radius=8,
            fg_color="#e2e8f0",
            text_color="#0f172a",
            hover_color="#cbd5e1",
            font=(FONT, 13, "bold"),
            command=lambda: self.change_month(1),
        ).pack(side="left")

        self.cards_row = ctk.CTkFrame(self, fg_color="transparent")
        self.cards_row.pack(fill="x", padx=20, pady=(0, 10))
        for col in range(4):
            self.cards_row.grid_columnconfigure(col, weight=1, uniform="stats")

        _, self.val_worked = self._make_stat_card(self.cards_row, "Отработано за месяц", "0 ч")
        _, self.val_norm = self._make_stat_card(self.cards_row, "Норма часов", "0 ч")
        _, self.val_nights = self._make_stat_card(self.cards_row, "Ночные смены", "0")
        _, self.val_status = self._make_stat_card(self.cards_row, "Состояние нагрузки", "В норме")

        self.val_worked.master.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.val_norm.master.grid(row=0, column=1, sticky="ew", padx=6)
        self.val_nights.master.grid(row=0, column=2, sticky="ew", padx=6)
        self.val_status.master.grid(row=0, column=3, sticky="ew", padx=(6, 0))

        self.tree_frame = ctk.CTkFrame(
            self,
            fg_color="#ffffff",
            corner_radius=12,
            border_width=1,
            border_color="#dce3ec",
        )
        self.tree_frame.pack(fill="both", expand=True, padx=20, pady=(0, 18))

        self.update_table()

    def change_month(self, step):
        self.current_month += step
        if self.current_month > 12:
            self.current_month, self.current_year = 1, self.current_year + 1
        elif self.current_month < 1:
            self.current_month, self.current_year = 12, self.current_year - 1
        self.month_label.configure(text=f"{MONTHS[self.current_month]} {self.current_year}")
        self.update_table()

    def update_table(self):
        for w in self.tree_frame.winfo_children():
            w.destroy()

        ctk.CTkLabel(
            self.tree_frame,
            text="Табель смен за выбранный месяц",
            font=(FONT, 14, "bold"),
            text_color="#0f172a",
            anchor="w",
        ).pack(anchor="w", padx=16, pady=(12, 6))

        table_wrap = ctk.CTkFrame(self.tree_frame, fg_color="transparent")
        table_wrap.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        table_wrap.grid_rowconfigure(0, weight=1)
        table_wrap.grid_columnconfigure(0, weight=1)

        days_in_month = calendar.monthrange(self.current_year, self.current_month)[1]
        day_cols = [str(d) for d in range(1, days_in_month + 1)]
        cols = ["day"] + day_cols + ["total"]

        tree = ttk.Treeview(
            table_wrap,
            style="Driver.Treeview",
            columns=cols,
            show="headings",
            height=2,
        )
        hsb = ttk.Scrollbar(table_wrap, orient="horizontal", command=tree.xview)
        tree.configure(xscrollcommand=hsb.set)

        tree.grid(row=0, column=0, sticky="nsew")
        hsb.grid(row=1, column=0, sticky="ew", pady=(4, 0))

        first_col_w = 155
        total_col_w = 72
        min_day_w = 34

        tree.heading("day", text="Показатель")
        tree.column("day", width=first_col_w, minwidth=first_col_w, anchor="w", stretch=False)

        total = 0.0
        for d in day_cols:
            tree.heading(d, text=d)
            tree.column(d, width=min_day_w, minwidth=min_day_w, anchor="center", stretch=False)

        tree.heading("total", text="Итого")
        tree.column("total", width=total_col_w, minwidth=total_col_w, anchor="center", stretch=False)

        def _fit_columns(event):
            avail = event.width - first_col_w - total_col_w - 4
            if avail > 0 and day_cols:
                per_day = max(min_day_w, avail // len(day_cols))
                for c in day_cols:
                    tree.column(c, width=per_day)

        tree.bind("<Configure>", _fit_columns)

        row_vals = ["Часы в смене"]
        for d in range(1, days_in_month + 1):
            date_key = f"{d:02d}.{self.current_month:02d}.{self.current_year}"
            h = self.my_data.get("shifts", {}).get(date_key)
            row_vals.append(f"{h:g}" if h else "–")
            if h:
                total += float(h)
        row_vals.append(f"{total:g}")

        tree.insert("", "end", values=row_vals)

        norm, _ = resolve_month_norm(self.current_year, self.current_month)
        nights = get_nights_map(self.current_year, self.current_month).get(self.driver_id, 0)

        is_over = total > float(norm)
        status_text = "Переработка" if is_over else "В норме"
        status_color = "#dc2626" if is_over else "#0f766e"
        card_bg = "#fef2f2" if is_over else "#f0fdf4"

        self.val_worked.configure(text=f"{total:g} ч")
        self.val_norm.configure(text=f"{float(norm):g} ч")
        self.val_nights.configure(text=str(nights))
        self.val_status.configure(text=status_text, text_color=status_color)
        self.val_status.master.configure(fg_color=card_bg)

    def logout(self):
        log_action(self.username, "Выход (водитель)")
        self.destroy()
        try:
            from ui.auth_window import AuthApp
        except ImportError:
            from auth_window import AuthApp
        AuthApp().mainloop()