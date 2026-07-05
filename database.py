# -*- coding: utf-8 -*-
"""
لایه دیتابیس (SQLite) برای نگهداری کاربران، کیف پول، سفارش‌ها و سرویس‌ها.
"""

import sqlite3
import time
from contextlib import closing

from config import DB_PATH, DEFAULT_SETTINGS, OWNER_ID


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with closing(get_conn()) as conn, conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                balance INTEGER DEFAULT 0,
                joined_at INTEGER,
                last_test_at INTEGER DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                order_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                plan_title TEXT,
                price INTEGER,
                volume_gb REAL,
                days INTEGER,
                sub_link TEXT,
                service_uid TEXT,
                is_test INTEGER DEFAULT 0,
                created_at INTEGER
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS deposits (
                deposit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                amount INTEGER,
                receipt_file_id TEXT,
                status TEXT DEFAULT 'awaiting_receipt',
                created_at INTEGER,
                reviewed_by INTEGER,
                reviewed_at INTEGER
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS required_channels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id TEXT,
                title TEXT,
                invite_link TEXT,
                created_at INTEGER
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS custom_buttons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT,
                btn_type TEXT,
                content TEXT,
                created_at INTEGER
            )
            """
        )

    # مقداردهی اولیه تنظیمات پیش‌فرض (فقط اگر از قبل وجود نداشته باشند)
    with closing(get_conn()) as conn, conn:
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (key, str(value)),
            )


# ---------------------------- کاربران ----------------------------

def ensure_user(user_id: int, username: str, full_name: str):
    with closing(get_conn()) as conn, conn:
        conn.execute(
            """
            INSERT INTO users (user_id, username, full_name, balance, joined_at)
            VALUES (?, ?, ?, 0, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username=excluded.username,
                full_name=excluded.full_name
            """,
            (user_id, username, full_name, int(time.time())),
        )


def get_user(user_id: int):
    with closing(get_conn()) as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        return dict(row) if row else None


def get_balance(user_id: int) -> int:
    user = get_user(user_id)
    return user["balance"] if user else 0


def change_balance(user_id: int, delta: int):
    with closing(get_conn()) as conn, conn:
        conn.execute(
            "UPDATE users SET balance = balance + ? WHERE user_id = ?",
            (delta, user_id),
        )


def set_last_test(user_id: int):
    with closing(get_conn()) as conn, conn:
        conn.execute(
            "UPDATE users SET last_test_at = ? WHERE user_id = ?",
            (int(time.time()), user_id),
        )


def get_last_test(user_id: int) -> int:
    user = get_user(user_id)
    return user["last_test_at"] if user else 0


# ---------------------------- سفارش‌ها ----------------------------

def add_order(user_id, plan_title, price, volume_gb, days, sub_link, service_uid, is_test=0):
    with closing(get_conn()) as conn, conn:
        cur = conn.execute(
            """
            INSERT INTO orders
                (user_id, plan_title, price, volume_gb, days, sub_link, service_uid, is_test, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id, plan_title, price, volume_gb, days,
                sub_link, service_uid, is_test, int(time.time()),
            ),
        )
        return cur.lastrowid


def get_user_orders(user_id: int, only_active=True):
    with closing(get_conn()) as conn:
        rows = conn.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_user_order_count(user_id: int) -> int:
    with closing(get_conn()) as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM orders WHERE user_id = ? AND is_test = 0",
            (user_id,),
        ).fetchone()
        return row["c"] if row else 0


# ---------------------------- واریزی‌ها (کارت به کارت + رسید) ----------------------------

def add_deposit_request(user_id: int, amount: int) -> int:
    """ثبت درخواست شارژ با مبلغ اعلامی؛ در انتظار ارسال عکس رسید توسط کاربر."""
    with closing(get_conn()) as conn, conn:
        cur = conn.execute(
            """
            INSERT INTO deposits (user_id, amount, status, created_at)
            VALUES (?, ?, 'awaiting_receipt', ?)
            """,
            (user_id, amount, int(time.time())),
        )
        return cur.lastrowid


def attach_receipt(deposit_id: int, file_id: str):
    """ثبت فایل رسید ارسالی کاربر و تغییر وضعیت به 'در انتظار بررسی ادمین'."""
    with closing(get_conn()) as conn, conn:
        conn.execute(
            "UPDATE deposits SET receipt_file_id = ?, status = 'pending' WHERE deposit_id = ?",
            (file_id, deposit_id),
        )


def set_deposit_status(deposit_id: int, status: str, reviewed_by: int = None):
    with closing(get_conn()) as conn, conn:
        conn.execute(
            "UPDATE deposits SET status = ?, reviewed_by = ?, reviewed_at = ? WHERE deposit_id = ?",
            (status, reviewed_by, int(time.time()), deposit_id),
        )


def get_deposit(deposit_id: int):
    with closing(get_conn()) as conn:
        row = conn.execute(
            "SELECT * FROM deposits WHERE deposit_id = ?", (deposit_id,)
        ).fetchone()
        return dict(row) if row else None


def get_latest_open_deposit(user_id: int):
    """آخرین درخواست شارژ کاربر که هنوز رسید برایش ارسال نشده."""
    with closing(get_conn()) as conn:
        row = conn.execute(
            """
            SELECT * FROM deposits
            WHERE user_id = ? AND status = 'awaiting_receipt'
            ORDER BY created_at DESC LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        return dict(row) if row else None


# ---------------------------- تنظیمات پویا (Settings) ----------------------------

def get_setting(key: str, default: str = "") -> str:
    with closing(get_conn()) as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str):
    with closing(get_conn()) as conn, conn:
        conn.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, str(value)),
        )


def get_all_settings() -> dict:
    with closing(get_conn()) as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: r["value"] for r in rows}


# ---------------------------- مدیریت ادمین‌ها ----------------------------

def get_admin_ids() -> list:
    """مالک اصلی (owner) همیشه ادمین است + ادمین‌های اضافه‌شده در تنظیمات."""
    extra = get_setting("admin_ids", "")
    ids = {OWNER_ID} if OWNER_ID else set()
    for part in extra.split(","):
        part = part.strip()
        if part.isdigit():
            ids.add(int(part))
    ids.discard(0)
    return list(ids)


def is_admin(user_id: int) -> bool:
    return user_id == OWNER_ID or user_id in get_admin_ids()


def add_admin(user_id: int):
    ids = set(get_admin_ids())
    ids.add(user_id)
    ids.discard(OWNER_ID)
    set_setting("admin_ids", ",".join(str(i) for i in ids))


def remove_admin(user_id: int):
    ids = set(get_admin_ids())
    ids.discard(user_id)
    ids.discard(OWNER_ID)
    set_setting("admin_ids", ",".join(str(i) for i in ids))


# ---------------------------- عضویت اجباری در کانال ----------------------------

def add_required_channel(chat_id: str, title: str, invite_link: str) -> int:
    with closing(get_conn()) as conn, conn:
        cur = conn.execute(
            """
            INSERT INTO required_channels (chat_id, title, invite_link, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (chat_id, title, invite_link, int(time.time())),
        )
        return cur.lastrowid


def list_required_channels():
    with closing(get_conn()) as conn:
        rows = conn.execute(
            "SELECT * FROM required_channels ORDER BY created_at ASC"
        ).fetchall()
        return [dict(r) for r in rows]


def get_required_channel(channel_id: int):
    with closing(get_conn()) as conn:
        row = conn.execute(
            "SELECT * FROM required_channels WHERE id = ?", (channel_id,)
        ).fetchone()
        return dict(row) if row else None


def remove_required_channel(channel_id: int):
    with closing(get_conn()) as conn, conn:
        conn.execute("DELETE FROM required_channels WHERE id = ?", (channel_id,))


# ---------------------------- دکمه‌های سفارشی منو ----------------------------

def add_custom_button(title: str, btn_type: str, content: str) -> int:
    with closing(get_conn()) as conn, conn:
        cur = conn.execute(
            """
            INSERT INTO custom_buttons (title, btn_type, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (title, btn_type, content, int(time.time())),
        )
        return cur.lastrowid


def list_custom_buttons():
    with closing(get_conn()) as conn:
        rows = conn.execute(
            "SELECT * FROM custom_buttons ORDER BY created_at ASC"
        ).fetchall()
        return [dict(r) for r in rows]


def get_custom_button(button_id: int):
    with closing(get_conn()) as conn:
        row = conn.execute(
            "SELECT * FROM custom_buttons WHERE id = ?", (button_id,)
        ).fetchone()
        return dict(row) if row else None


def remove_custom_button(button_id: int):
    with closing(get_conn()) as conn, conn:
        conn.execute("DELETE FROM custom_buttons WHERE id = ?", (button_id,))


# ---------------------------- کاربران (برای پیام همگانی) ----------------------------

def get_all_user_ids() -> list:
    with closing(get_conn()) as conn:
        rows = conn.execute("SELECT user_id FROM users").fetchall()
        return [r["user_id"] for r in rows]


# ---------------------------- آمار ربات ----------------------------

def get_stats() -> dict:
    with closing(get_conn()) as conn:
        total_users = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]

        today_start = int(time.time()) - (int(time.time()) % 86400)
        users_today = conn.execute(
            "SELECT COUNT(*) AS c FROM users WHERE joined_at >= ?", (today_start,)
        ).fetchone()["c"]

        total_real_orders = conn.execute(
            "SELECT COUNT(*) AS c FROM orders WHERE is_test = 0"
        ).fetchone()["c"]

        total_revenue = conn.execute(
            "SELECT COALESCE(SUM(price), 0) AS s FROM orders WHERE is_test = 0"
        ).fetchone()["s"]

        total_test_usage = conn.execute(
            "SELECT COUNT(*) AS c FROM orders WHERE is_test = 1"
        ).fetchone()["c"]

        buyers_count = conn.execute(
            "SELECT COUNT(DISTINCT user_id) AS c FROM orders WHERE is_test = 0"
        ).fetchone()["c"]

        total_deposits_approved = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS s FROM deposits WHERE status = 'approved'"
        ).fetchone()["s"]

        pending_deposits = conn.execute(
            "SELECT COUNT(*) AS c FROM deposits WHERE status = 'pending'"
        ).fetchone()["c"]

        total_wallet_balance = conn.execute(
            "SELECT COALESCE(SUM(balance), 0) AS s FROM users"
        ).fetchone()["s"]

        return {
            "total_users": total_users,
            "users_today": users_today,
            "total_real_orders": total_real_orders,
            "total_revenue": total_revenue,
            "total_test_usage": total_test_usage,
            "buyers_count": buyers_count,
            "total_deposits_approved": total_deposits_approved,
            "pending_deposits": pending_deposits,
            "total_wallet_balance": total_wallet_balance,
        }
