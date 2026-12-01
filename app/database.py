import json
import os
import time
import aiosqlite
from app.config import settings


async def init_db():
    folder = os.path.dirname(settings.sqlite_path) or "."
    os.makedirs(folder, exist_ok=True)
    json_folder = os.path.dirname(settings.json_db_path) or "."
    os.makedirs(json_folder, exist_ok=True)
    async with aiosqlite.connect(settings.sqlite_path) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phone TEXT UNIQUE NOT NULL,
                session_enc TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS sudoers (
                user_id INTEGER PRIMARY KEY,
                added_by INTEGER,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.commit()


async def list_accounts():
    async with aiosqlite.connect(settings.sqlite_path) as db:
        cur = await db.execute("SELECT id, phone, created_at FROM accounts ORDER BY id")
        return await cur.fetchall()


async def count_accounts():
    async with aiosqlite.connect(settings.sqlite_path) as db:
        cur = await db.execute("SELECT COUNT(*) FROM accounts")
        return (await cur.fetchone())[0]


async def save_account(phone: str, encrypted_session: str):
    async with aiosqlite.connect(settings.sqlite_path) as db:
        await db.execute(
            "INSERT OR REPLACE INTO accounts(phone, session_enc) VALUES(?, ?)",
            (phone, encrypted_session),
        )
        await db.commit()


async def get_account(account_id: int):
    async with aiosqlite.connect(settings.sqlite_path) as db:
        cur = await db.execute(
            "SELECT id, phone, session_enc FROM accounts WHERE id=?", (account_id,)
        )
        return await cur.fetchone()


async def delete_account(account_id: int):
    async with aiosqlite.connect(settings.sqlite_path) as db:
        await db.execute("DELETE FROM accounts WHERE id=?", (account_id,))
        await db.commit()


async def add_sudo_user(user_id: int, added_by: int):
    async with aiosqlite.connect(settings.sqlite_path) as db:
        await db.execute(
            "INSERT OR REPLACE INTO sudoers(user_id, added_by) VALUES(?, ?)",
            (user_id, added_by),
        )
        await db.commit()


async def remove_sudo_user(user_id: int):
    async with aiosqlite.connect(settings.sqlite_path) as db:
        await db.execute("DELETE FROM sudoers WHERE user_id=?", (user_id,))
        await db.commit()


async def list_sudo_users():
    async with aiosqlite.connect(settings.sqlite_path) as db:
        cur = await db.execute("SELECT user_id, added_by, created_at FROM sudoers ORDER BY user_id")
        return await cur.fetchall()


def load_json_sessions() -> list[str]:
    if not os.path.exists(settings.json_db_path):
        return []
    try:
        with open(settings.json_db_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        sessions = []
        if isinstance(data, list):
            for item in data:
                if isinstance(item, str) and len(item.strip()) > 20:
                    sessions.append(item.strip())
                elif isinstance(item, dict) and isinstance(item.get("session"), str) and len(item["session"].strip()) > 20:
                    sessions.append(item["session"].strip())
        return list(dict.fromkeys(sessions))
    except Exception:
        return []


def save_json_sessions(sessions: list[str], phone: str | None = None):
    folder = os.path.dirname(settings.json_db_path) or "."
    os.makedirs(folder, exist_ok=True)
    unique = list(dict.fromkeys(s.strip() for s in sessions if len(s.strip()) > 20))
    with open(settings.json_db_path, "w", encoding="utf-8") as f:
        json.dump(
            [
                {
                    "session": s,
                    "phone": phone if phone else None,
                    "added_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                }
                for s in unique
            ],
            f,
            indent=2,
            ensure_ascii=False,
        )
