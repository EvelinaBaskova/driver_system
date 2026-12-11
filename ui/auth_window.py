import re
import tkinter.messagebox as messagebox
import customtkinter as ctk

try:
    from utils.db_manager import register_user, check_login, log_action, get_user_info
except ImportError:
    from utils.db_manager import register_user, check_login, log_action, get_user_info

APP_TITLE = "drivers system"
FONT_FAMILY = "Trebuchet MS"


def _make_entry(parent, placeholder, height=40, pady=6, show=""):
    entry = ctk.CTkEntry(
        parent,
        placeholder_text=placeholder,
        show=show,
        width=292,
        height=height,
        corner_radius=12,
        border_width=1.5,
        border_color="#cbd5e1",
        fg_color="#ffffff",
        text_color="#0f172a",
        font=(FONT_FAMILY, 13),
    )
    entry.pack(pady=pady)
    return entry


def _make_password_row(parent, placeholder, height=40, pady=6):
    row = ctk.CTkFrame(parent, fg_color="transparent", width=292, height=height)
    row.pack(pady=pady)
    row.pack_propagate(False)

    entry = ctk.CTkEntry(
        row,
        placeholder_text=placeholder,
        show="•",
        height=height,
        corner_radius=12,
        border_width=1.5,
        border_color="#cbd5e1",
        fg_color="#ffffff",
        text_color="#0f172a",
        font=(FONT_FAMILY, 13),
    )
    entry.pack(side="left", fill="both", expand=True)

    visible = {"val": False}

    def toggle():
        visible["val"] = not visible["val"]
        entry.configure(show="" if visible["val"] else "•")
        btn.configure(text="🙈" if visible["val"] else "👁")

    btn = ctk.CTkButton(
        row,
        text="👁",
        width=36,
        height=height,
        corner_radius=10,
        fg_color="transparent",
        hover_color="#eef2f6",
        text_color="#475569",
        font=(FONT_FAMILY, 16),
        command=toggle,
    )
    btn.pack(side="left", padx=(6, 0))
    return entry


def _password_error(password):
    if (
            len(password) < 8
            or not re.search(r"[A-Z]", password)
            or not re.search(r"[0-9]", password)
            or not re.search(r"[!@#$%^&*(),.?\":{}|<>]", password)
    ):
        return (
            "Пароль не соответствует требованиям: нужны минимум 8 символов, "
            "заглавная буква, цифра и спецсимвол."
        )
    return None


class AuthApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_TITLE} – Авторизация")
        self.geometry("450x570")
        self.resizable(False, False)
        ctk.set_appearance_mode("light")
        self.configure(fg_color="#f8fafc")

        self.e_login = None
        self.e_pass = None
        self.r_login = None
        self.r_pass = None
        self.r_pass2 = None

        ctk.CTkLabel(
            self,
            text=APP_TITLE,
            font=(FONT_FAMILY, 34, "bold"),
            text_color="#0f172a",
        ).pack(pady=(36, 4))
        ctk.CTkLabel(
            self,
            text="Учёт рабочего времени водителей",
            text_color="#64748b",
            font=(FONT_FAMILY, 13),
        ).pack(pady=(0, 24))

        self.container = ctk.CTkFrame(self, fg_color="transparent")
        self.container.pack(fill="both", expand=True)

        self.login_frame = self._build_login_frame()
        self.register_frame = self._build_register_frame()
        self.show_login()

    def _build_login_frame(self):
        frame = ctk.CTkFrame(self.container, fg_color="transparent")
        self.e_login = _make_entry(frame, "Логин", height=42, pady=8)
        self.e_pass = _make_password_row(frame, "Пароль", height=42, pady=8)
        self.e_pass.bind("<Return>", lambda _e: self.do_login())

        ctk.CTkButton(
            frame,
            text="Войти",
            width=292,
            height=44,
            corner_radius=12,
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            text_color="#ffffff",
            font=(FONT_FAMILY, 14, "bold"),
            command=self.do_login,
        ).pack(pady=(22, 10))

        ctk.CTkButton(
            frame,
            text="Зарегистрироваться",
            width=292,
            height=42,
            corner_radius=12,
            fg_color="#ffffff",
            hover_color="#eef2f6",
            border_width=1.5,
            border_color="#cbd5e1",
            text_color="#1e293b",
            font=(FONT_FAMILY, 13, "bold"),
            command=self.show_register,
        ).pack()
        return frame

    def _build_register_frame(self):
        frame = ctk.CTkFrame(self.container, fg_color="transparent")
        ctk.CTkLabel(
            frame,
            text="Создание аккаунта диспетчера",
            font=(FONT_FAMILY, 18, "bold"),
            text_color="#0f172a",
        ).pack(pady=(0, 12))

        self.r_login = _make_entry(frame, "Логин (мин. 3 символа)", height=40, pady=6)
        self.r_pass = _make_password_row(frame, "Пароль", height=40, pady=6)
        self.r_pass2 = _make_password_row(frame, "Повторите пароль", height=40, pady=6)

        ctk.CTkFrame(frame, height=1, width=292, fg_color="#e2e8f0").pack(pady=8)
        ctk.CTkLabel(
            frame,
            text="Требования к паролю: минимум 8 символов,\nзаглавная буква, цифра, спецсимвол (!@#$% и т.п.)",
            justify="left",
            text_color="#64748b",
            font=(FONT_FAMILY, 12),
        ).pack(pady=4)

        ctk.CTkButton(
            frame,
            text="Создать аккаунт",
            width=292,
            height=42,
            corner_radius=12,
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            text_color="#ffffff",
            font=(FONT_FAMILY, 14, "bold"),
            command=self.do_register,
        ).pack(pady=(12, 6))

        ctk.CTkButton(
            frame,
            text="Назад ко входу",
            width=292,
            height=38,
            corner_radius=12,
            fg_color="transparent",
            border_width=1.5,
            border_color="#cbd5e1",
            text_color="#475569",
            hover_color="#eef2f6",
            font=(FONT_FAMILY, 12, "bold"),
            command=self.show_login,
        ).pack()
        return frame

    def _switch_frame(self, hide, show):
        hide.pack_forget()
        show.pack(fill="both", expand=True)

    def show_login(self):
        self._switch_frame(self.register_frame, self.login_frame)
        self.e_login.focus_set()

    def show_register(self):
        self._switch_frame(self.login_frame, self.register_frame)
        self.r_login.focus_set()

    def do_login(self):
        login = self.e_login.get().strip()
        password = self.e_pass.get()
        if not login or not password:
            messagebox.showwarning("Внимание", "Заполните все поля!")
            return
        if not check_login(login, password):
            messagebox.showerror("Ошибка", "Неверный логин или пароль!")
            return

        log_action(login, "Вход в систему")
        user_info = get_user_info(login)

        self.destroy()

        if user_info and user_info["role"] == "driver":
            from ui.driver_window import DriverApp
            DriverApp(username=login, driver_id=user_info["driver_id"]).mainloop()
        else:
            from ui.main_window import MainApp
            MainApp(username=login).mainloop()

    def do_register(self):
        login = self.r_login.get().strip()
        password = self.r_pass.get()
        password2 = self.r_pass2.get()

        if len(login) < 3:
            messagebox.showerror("Ошибка", "Логин должен быть не короче 3 символов!")
            return
        if password != password2:
            messagebox.showerror("Ошибка", "Пароли не совпадают!")
            return

        err = _password_error(password)
        if err:
            messagebox.showerror("Ошибка", err)
            return

        if register_user(login, password, role='dispatcher'):
            log_action(login, "Регистрация аккаунта диспетчера")
            messagebox.showinfo("Успех", "Аккаунт создан! Теперь войдите.")
            self.show_login()
        else:
            messagebox.showerror("Ошибка", "Такой логин уже занят!")