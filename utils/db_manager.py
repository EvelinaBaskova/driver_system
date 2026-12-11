import calendar
import hashlib
import os
import sqlite3
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.path.join(BASE_DIR, "database.db")


def _connect():
    conn = sqlite3.connect(DB_NAME)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def hash_password(password):
    salt = "driver_system_secret_salt_2026"
    return hashlib.sha256((password + salt).encode("utf-8")).hexdigest()


def init_db():
    conn = _connect()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        )
    """)

    cursor.execute("PRAGMA table_info(users)")
    cols = [info[1] for info in cursor.fetchall()]
    if "role" not in cols:
        cursor.execute("ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'dispatcher'")
    if "driver_id" not in cols:
        cursor.execute("ALTER TABLE users ADD COLUMN driver_id INTEGER")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS drivers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS shifts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            driver_id INTEGER,
            date TEXT,
            hours REAL,
            FOREIGN KEY(driver_id) REFERENCES drivers(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            time TEXT,
            user TEXT,
            action TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS nights (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            driver_id INTEGER,
            month TEXT,
            count INTEGER,
            UNIQUE(driver_id, month),
            FOREIGN KEY(driver_id) REFERENCES drivers(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS month_norms (
            month TEXT PRIMARY KEY,
            norm_hours REAL NOT NULL
        )
    """)

    conn.commit()
    conn.close()


def _month_key(year, month):
    return f"{int(month):02d}.{int(year)}"


def get_month_norm_from_db(year, month):
    conn = _connect()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT norm_hours FROM month_norms WHERE month = ?",
        (_month_key(year, month),),
    )
    row = cursor.fetchone()
    conn.close()
    return float(row[0]) if row else None


def set_month_norm_in_db(year, month, norm_hours):
    conn = _connect()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR REPLACE INTO month_norms (month, norm_hours) VALUES (?, ?)",
        (_month_key(year, month), float(norm_hours)),
    )
    conn.commit()
    conn.close()


def register_user(username, password, role='dispatcher', driver_id=None):
    conn = _connect()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO users (username, password_hash, role, driver_id) VALUES (?, ?, ?, ?)",
            (username, hash_password(password), role, driver_id),
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()


def check_login(username, password):
    conn = _connect()
    cursor = conn.cursor()
    cursor.execute("SELECT password_hash FROM users WHERE username = ?", (username,))
    result = cursor.fetchone()
    conn.close()
    return bool(result and result[0] == hash_password(password))


def get_user_info(username):
    conn = _connect()
    cursor = conn.cursor()
    cursor.execute("SELECT username, role, driver_id FROM users WHERE username = ?", (username,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return {"username": row[0], "role": row[1], "driver_id": row[2]}
    return None


def get_all_drivers():
    conn = _connect()
    cursor = conn.cursor()
    cursor.execute("SELECT id, name FROM drivers ORDER BY id ASC")
    drivers = [{"id": r[0], "name": r[1], "shifts": {}} for r in cursor.fetchall()]
    for d in drivers:
        cursor.execute("SELECT date, hours FROM shifts WHERE driver_id = ?", (d["id"],))
        for date, hours in cursor.fetchall():
            d["shifts"][date] = hours
    conn.close()
    return drivers


def get_nights_map(year, month):
    conn = _connect()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT driver_id, count FROM nights WHERE month = ?",
        (_month_key(year, month),),
    )
    result = {r[0]: r[1] for r in cursor.fetchall()}
    conn.close()
    return result


def set_nights(driver_id, year, month, count):
    conn = _connect()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR REPLACE INTO nights (driver_id, month, count) VALUES (?, ?, ?)",
        (driver_id, _month_key(year, month), count),
    )
    conn.commit()
    conn.close()


def add_driver_to_db(name):
    conn = _connect()
    cursor = conn.cursor()
    cursor.execute("INSERT INTO drivers (name) VALUES (?)", (name,))
    conn.commit()
    conn.close()


def delete_driver_from_db(driver_id):
    conn = _connect()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM shifts WHERE driver_id = ?", (driver_id,))
    cursor.execute("DELETE FROM nights WHERE driver_id = ?", (driver_id,))
    cursor.execute("DELETE FROM drivers WHERE id = ?", (driver_id,))
    conn.commit()
    conn.close()


def update_shift(driver_id, date, hours):
    conn = _connect()
    cursor = conn.cursor()
    if hours is None:
        cursor.execute(
            "DELETE FROM shifts WHERE driver_id = ? AND date = ?",
            (driver_id, date),
        )
    else:
        cursor.execute(
            "SELECT id FROM shifts WHERE driver_id = ? AND date = ?",
            (driver_id, date),
        )
        existing = cursor.fetchone()
        if existing:
            cursor.execute("UPDATE shifts SET hours = ? WHERE id = ?", (hours, existing[0]))
        else:
            cursor.execute(
                "INSERT INTO shifts (driver_id, date, hours) VALUES (?, ?, ?)",
                (driver_id, date, hours),
            )
    conn.commit()
    conn.close()


def clear_month_shifts(year, month):
    conn = _connect()
    cursor = conn.cursor()
    suffix = f".{int(month):02d}.{int(year)}"
    cursor.execute("DELETE FROM shifts WHERE date LIKE ?", (f"%{suffix}",))
    deleted = cursor.rowcount
    conn.commit()
    conn.close()
    return deleted


def log_action(user, action):
    conn = _connect()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO history (time, user, action) VALUES (?, ?, ?)",
        (datetime.now().strftime("%d.%m.%Y %H:%M"), user, action),
    )
    conn.commit()
    conn.close()


def get_history(limit=500):
    conn = _connect()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT time, user, action FROM history ORDER BY id DESC LIMIT ?",
        (int(limit),),
    )
    logs = cursor.fetchall()
    conn.close()
    return logs


def export_month_to_excel(drivers, year, month, nights_map, filepath="report.xlsx", norm_hours=159):
    import pandas as pd

    months_ru = [
        "", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
        "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
    ]

    suffix = f".{month:02d}.{year}"
    days = calendar.monthrange(year, month)[1]
    rows = []
    for drv in drivers:
        row = {
            "ID": drv["id"],
            "ФИО": drv["name"],
            "Ночные смены": nights_map.get(drv["id"], 0),
        }
        total = 0.0
        for d in range(1, days + 1):
            key = f"{d:02d}{suffix}"
            h = drv["shifts"].get(key)
            row[f"{d:02d}"] = h if h else ""
            total += h or 0.0
        total_rounded = round(total, 1)
        row["Итого"] = total_rounded
        row["Норма (ч)"] = round(float(norm_hours), 1)
        row["Отклонение (ч)"] = round(total_rounded - float(norm_hours), 1)
        rows.append(row)

    df = pd.DataFrame(rows)
    sheet_title = f"{months_ru[month]} {year}"
    with pd.ExcelWriter(filepath, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name=sheet_title, index=False)
        ws = writer.sheets[sheet_title]
        ws.freeze_panes = "C2"
        for col_cells in ws.columns:
            col_letter = col_cells[0].column_letter
            header_val = str(col_cells[0].value or "")
            if header_val == "ФИО":
                ws.column_dimensions[col_letter].width = 30
            elif header_val in ("ID", "Ночные смены", "Итого", "Норма (ч)", "Отклонение (ч)"):
                ws.column_dimensions[col_letter].width = 16
            else:
                ws.column_dimensions[col_letter].width = 6
    return filepath


def import_month_from_excel(filepath, year, month):
    import pandas as pd

    if not os.path.exists(filepath):
        raise FileNotFoundError("Файл не найден")

    df = pd.read_excel(filepath)
    days = calendar.monthrange(year, month)[1]
    imported_count = 0

    for index, row in df.iterrows():
        name = str(row.get("ФИО", "")).strip()
        if not name or name == "nan":
            continue

        conn = _connect()
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM drivers WHERE name = ?", (name,))
        res = cursor.fetchone()

        if res:
            driver_id = res[0]
        else:
            cursor.execute("INSERT INTO drivers (name) VALUES (?)", (name,))
            driver_id = cursor.lastrowid
            conn.commit()
        conn.close()

        nights_val = row.get("Ночные смены", 0)
        if pd.notna(nights_val) and str(nights_val).strip() != "":
            try:
                set_nights(driver_id, year, month, int(nights_val))
            except ValueError:
                pass

        for d in range(1, days + 1):
            col_name = f"{d:02d}"
            if col_name in df.columns:
                val = row[col_name]
                if pd.notna(val) and str(val).strip() != "":
                    try:
                        hours = float(val)
                        date_key = f"{d:02d}.{month:02d}.{year}"
                        update_shift(driver_id, date_key, hours)
                    except ValueError:
                        pass
        imported_count += 1

    return imported_count