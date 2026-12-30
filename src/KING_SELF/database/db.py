"""
TREXY SELF - Database Manager (Multi-user)
"""

import json
import aiosqlite
from pathlib import Path
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
from loguru import logger

from config import settings
from database.models import SCHEMA


class Database:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = Path(db_path or settings.database_url)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._connection: Optional[aiosqlite.Connection] = None

    async def connect(self):
        if self._connection:
            return
        self._connection = await aiosqlite.connect(self.db_path)
        self._connection.row_factory = aiosqlite.Row
        await self._connection.execute("PRAGMA journal_mode=WAL;")
        await self._connection.execute("PRAGMA foreign_keys=ON;")
        await self._connection.executescript(SCHEMA)
        # Migrations for new columns on existing DBs
        for col, decl in (
            ("always_online", "INTEGER DEFAULT 0"),
            ("fake_activity", "INTEGER DEFAULT 0"),
            ("ttl_save_enabled", "INTEGER DEFAULT 0"),
            ("ttl_save_scope", "TEXT DEFAULT 'private'"),
            ("piu_text", "TEXT DEFAULT 'پیو پیو'"),
            ("meow_text", "TEXT DEFAULT 'میو'"),
            ("original_about", "TEXT DEFAULT ''"),
            ("dog_food_enabled", "INTEGER DEFAULT 0"),
            ("dog_food_last", "TEXT DEFAULT '{}'"),
            ("msg_style_bold", "INTEGER DEFAULT 0"),
            ("msg_style_italic", "INTEGER DEFAULT 0"),
            ("msg_style_underline", "INTEGER DEFAULT 0"),
            ("msg_style_strike", "INTEGER DEFAULT 0"),
            ("msg_style_spoiler", "INTEGER DEFAULT 0"),
            ("msg_style_quote", "INTEGER DEFAULT 0"),
            ("piu_revenge", "INTEGER DEFAULT 0"),
            ("chico_love_enabled", "INTEGER DEFAULT 0"),
            ("chico_love_text", "TEXT DEFAULT 'بوس'"),
            ("chico_spouse_id", "INTEGER DEFAULT 0"),
            ("chico_spouse_name", "TEXT DEFAULT ''"),
            ("chico_spouse_enabled", "INTEGER DEFAULT 0"),
            ("chico_love_last", "TEXT DEFAULT '{}'"),
            ("catcher_qualities", "TEXT DEFAULT '{}'"),  # filled with all-on JSON after add if empty
            ("catcher_qualities_second", "TEXT DEFAULT '{}'"),  # ربات دوم: فیلتر کیفیت جداگانه
            ("catcher_second_bot", "INTEGER DEFAULT 1"),
            ("delchat_private", "INTEGER DEFAULT 0"),
            ("delchat_group", "INTEGER DEFAULT 0"),
            ("delchat_channel", "INTEGER DEFAULT 0"),
            ("comment_enabled", "INTEGER DEFAULT 0"),
            ("comment_channel", "TEXT DEFAULT ''"),
            ("comment_channel_title", "TEXT DEFAULT ''"),
            ("comment_text", "TEXT DEFAULT ''"),
            ("quick_replies", "TEXT DEFAULT '[]'"),
            ("spam_text", "TEXT DEFAULT ''"),
            ("spam_count", "INTEGER DEFAULT 5"),
            ("meowie_pishi_enabled", "INTEGER DEFAULT 0"),
            ("meowie_pishi_last", "TEXT DEFAULT '{}'"),
            ("meowie_fish_enabled", "INTEGER DEFAULT 0"),
            ("meowie_fish_last", "TEXT DEFAULT '{}'"),
            ("meowie_miniapp_enabled", "INTEGER DEFAULT 0"),
            ("meowie_fish_priority", "TEXT DEFAULT '[\"یخچال\",\"بده بچه بخوره\",\"بده پیشی بخوره\",\"فروش\"]'"),
            ("meowie_fridge_priority", "TEXT DEFAULT '[\"بده پیشی بخوره\",\"بده بچه بخوره\",\"فروش\",\"بپوخش\"]'"),
            ("meowie_fridge_state", "TEXT DEFAULT '{}'"),
            ("chico_machine_enabled", "INTEGER DEFAULT 0"),
            ("chico_machine_last", "TEXT DEFAULT '{}'"),
            ("chico_smuggle_enabled", "INTEGER DEFAULT 0"),
            ("chico_work_enabled", "INTEGER DEFAULT 0"),
            ("chico_work_last", "TEXT DEFAULT '{}'"),
            ("chico_lesson_enabled", "INTEGER DEFAULT 0"),
            ("chico_lesson_last", "TEXT DEFAULT '{}'"),
            ("chico_fail_counts", "TEXT DEFAULT '{}'"),
            ("chico_profit_enabled", "INTEGER DEFAULT 1"),
        ):
            try:
                await self._connection.execute(
                    f"ALTER TABLE session_settings ADD COLUMN {col} {decl}"
                )
            except Exception:
                pass  # already exists

        # users.diamonds column
        try:
            await self._connection.execute(
                "ALTER TABLE users ADD COLUMN diamonds INTEGER DEFAULT 0"
            )
        except Exception:
            pass
        try:
            await self._connection.execute(
                "ALTER TABLE session_settings ADD COLUMN last_diamond_charge TEXT DEFAULT ''"
            )
        except Exception:
            pass
        try:
            await self._connection.execute(
                """CREATE TABLE IF NOT EXISTS referral_rewards (
                    referred_id INTEGER PRIMARY KEY,
                    referrer_id INTEGER NOT NULL,
                    diamonds INTEGER DEFAULT 50,
                    rewarded_at TEXT DEFAULT (datetime('now'))
                )"""
            )
        except Exception:
            pass



        try:
            import json as _json
            _cq = _json.dumps({
                "Divine": 1, "Mystical": 1, "Legendary": 1, "Rare": 1,
                "Common": 1, "Uncommon": 1, "Cataphract": 1, "SUPREME": 1,
            })
            await self._connection.execute(
                "UPDATE session_settings SET catcher_qualities = ? "
                "WHERE catcher_qualities IS NULL OR catcher_qualities = '' OR catcher_qualities = '{}'",
                (_cq,),
            )
            await self._connection.commit()
        except Exception:
            pass
        try:
            await self._connection.execute("ALTER TABLE game_tasks ADD COLUMN next_run_at TEXT")
        except Exception:
            pass  # Existing databases already have this column.
        await self._connection.commit()
        logger.info(f"Database connected: {self.db_path}")

    async def close(self):
        if self._connection:
            await self._connection.close()
            self._connection = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if not self._connection:
            raise RuntimeError("Database not connected")
        return self._connection

    # ========== Users ==========

    async def get_default_sub_days(self) -> int:
        """Default free days for new users. 666 = unlimited."""
        raw = await self.get_global("default_sub_days", "7")
        try:
            return int(raw)
        except Exception:
            return 7

    async def set_default_sub_days(self, days: int):
        await self.set_global("default_sub_days", str(int(days)))

    async def get_or_create_user(self, user_id: int, username: str = None, full_name: str = None, referrer_id: int = None) -> dict:
        cursor = await self.conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        row = await cursor.fetchone()
        if row:
            return dict(row)

        # New user → configurable free days (666 = unlimited)
        days = await self.get_default_sub_days()
        if days == 666:
            sub_until = (datetime.utcnow() + timedelta(days=36500)).isoformat()  # ~100 years
        else:
            sub_until = (datetime.utcnow() + timedelta(days=max(0, days))).isoformat()
        await self.conn.execute(
            """INSERT INTO users (user_id, username, full_name, subscription_until, referrer_id)
               VALUES (?, ?, ?, ?, ?)""",
            (user_id, username, full_name, sub_until, referrer_id)
        )
        if referrer_id:
            # Record referral; diamond reward granted after forced-join verification
            await self.conn.execute(
                "INSERT OR IGNORE INTO referrals (referrer_id, referred_id) VALUES (?, ?)",
                (referrer_id, user_id)
            )
        await self.conn.commit()
        cursor = await self.conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        return dict(await cursor.fetchone())

    async def get_user(self, user_id: int) -> Optional[dict]:
        cursor = await self.conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def is_subscription_active(self, user_id: int) -> bool:
        user = await self.get_user(user_id)
        if not user or not user.get("subscription_until"):
            return False
        try:
            until = datetime.fromisoformat(user["subscription_until"])
            return until > datetime.utcnow()
        except Exception:
            return False

    async def add_subscription_days(self, user_id: int, days: int):
        user = await self.get_user(user_id)
        if not user:
            return
        # 666 = set unlimited (~100 years)
        if days == 666:
            new_until = (datetime.utcnow() + timedelta(days=36500)).isoformat()
            await self.conn.execute(
                "UPDATE users SET subscription_until = ? WHERE user_id = ?",
                (new_until, user_id)
            )
            await self.conn.commit()
            return
        current = user.get("subscription_until")
        try:
            base = datetime.fromisoformat(current) if current else datetime.utcnow()
            if base < datetime.utcnow():
                base = datetime.utcnow()
        except Exception:
            base = datetime.utcnow()
        new_until = (base + timedelta(days=days)).isoformat()
        await self.conn.execute(
            "UPDATE users SET subscription_until = ? WHERE user_id = ?",
            (new_until, user_id)
        )
        await self.conn.commit()

    async def get_subscription_days_left(self, user_id: int) -> int:
        """Return remaining days. Values >= 10000 mean unlimited."""
        user = await self.get_user(user_id)
        if not user or not user.get("subscription_until"):
            return 0
        try:
            until = datetime.fromisoformat(user["subscription_until"])
            delta = until - datetime.utcnow()
            days = max(0, delta.days)
            return days
        except Exception:
            return 0

    async def format_subscription_left(self, user_id: int) -> str:
        """Human readable remaining subscription."""
        days = await self.get_subscription_days_left(user_id)
        if days >= 10000:
            return "نامحدود"
        return f"{days} روز"

    # ========== Sessions ==========


    async def get_diamonds(self, user_id: int) -> int:
        user = await self.get_user(user_id)
        if not user:
            return 0
        try:
            return int(user.get("diamonds") or 0)
        except Exception:
            return 0

    async def set_diamonds(self, user_id: int, amount: int):
        amount = max(0, int(amount))
        await self.conn.execute(
            "UPDATE users SET diamonds = ? WHERE user_id = ?", (amount, user_id)
        )
        await self.conn.commit()

    async def add_diamonds(self, user_id: int, amount: int) -> int:
        """Add (or subtract if negative) diamonds. Returns new balance."""
        cur = await self.get_diamonds(user_id)
        new = max(0, cur + int(amount))
        await self.set_diamonds(user_id, new)
        return new

    async def diamonds_to_toman(self, diamonds: int) -> int:
        # 1440 diamonds = 100_000 toman
        return int(round(int(diamonds) * (100_000 / 1440)))

    async def get_diamond_support_id(self) -> int | None:
        val = await self.get_global("diamond_support_id")
        if not val:
            return None
        try:
            return int(val)
        except Exception:
            return None

    async def set_diamond_support_id(self, user_id: int):
        await self.set_global("diamond_support_id", str(int(user_id)))

    async def has_referral_reward(self, referred_id: int) -> bool:
        cur = await self.conn.execute(
            "SELECT 1 FROM referral_rewards WHERE referred_id = ?", (referred_id,)
        )
        return bool(await cur.fetchone())

    async def grant_referral_reward(self, referrer_id: int, referred_id: int, diamonds: int = 50) -> bool:
        if await self.has_referral_reward(referred_id):
            return False
        try:
            await self.conn.execute(
                "INSERT INTO referral_rewards (referred_id, referrer_id, diamonds) VALUES (?, ?, ?)",
                (referred_id, referrer_id, diamonds),
            )
            await self.add_diamonds(referrer_id, diamonds)
            await self.conn.commit()
            return True
        except Exception:
            return False

    async def list_users_by_diamonds(self, limit: int = 50):
        cur = await self.conn.execute(
            "SELECT user_id, username, full_name, diamonds FROM users "
            "ORDER BY diamonds DESC, user_id ASC LIMIT ?",
            (limit,),
        )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def search_user_by_username(self, username: str):
        username = (username or "").lstrip("@").strip().lower()
        cur = await self.conn.execute(
            "SELECT * FROM users WHERE lower(username) = ? LIMIT 1", (username,)
        )
        row = await cur.fetchone()
        return dict(row) if row else None

    async def get_user_session(self, owner_id: int) -> Optional[dict]:
        cursor = await self.conn.execute(
            "SELECT * FROM user_sessions WHERE owner_id = ? AND is_active = 1 ORDER BY id DESC LIMIT 1",
            (owner_id,)
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def get_session_by_tg_user_id(self, tg_user_id: int) -> Optional[dict]:
        """Find active session by the connected Telegram account id."""
        cursor = await self.conn.execute(
            "SELECT * FROM user_sessions WHERE tg_user_id = ? AND is_active = 1 ORDER BY id DESC LIMIT 1",
            (tg_user_id,)
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def resolve_owner_id(self, telegram_user_id: int) -> int:
        """
        Map Telegram user id → bot owner id in DB.
        When panel is opened via self (.پنل), callbacks come from the connected account id.
        """
        sess = await self.get_user_session(telegram_user_id)
        if sess:
            return int(telegram_user_id)
        sess = await self.get_session_by_tg_user_id(telegram_user_id)
        if sess:
            return int(sess["owner_id"])
        return int(telegram_user_id)

    async def create_session(self, owner_id: int, session_string: str, phone: str = None,
                             tg_user_id: int = None, tg_username: str = None, tg_first_name: str = None,
                             keep_previous: bool = False) -> int:
        # Normal users: only one active session. Admin can keep multiple (keep_previous=True).
        if not keep_previous:
            await self.conn.execute(
                "UPDATE user_sessions SET is_active = 0 WHERE owner_id = ?", (owner_id,)
            )
        cursor = await self.conn.execute(
            """INSERT INTO user_sessions 
               (owner_id, phone, session_string, tg_user_id, tg_username, tg_first_name)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (owner_id, phone, session_string, tg_user_id, tg_username, tg_first_name)
        )
        session_id = cursor.lastrowid
        await self.conn.execute(
            "INSERT OR IGNORE INTO session_settings (session_id) VALUES (?)", (session_id,)
        )
        await self.conn.commit()
        return session_id

    async def get_session_by_id(self, session_id: int) -> Optional[dict]:
        cursor = await self.conn.execute("SELECT * FROM user_sessions WHERE id = ?", (session_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def get_all_active_sessions(self) -> List[dict]:
        cursor = await self.conn.execute("SELECT * FROM user_sessions WHERE is_active = 1")
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def deactivate_session(self, session_id: int):
        await self.conn.execute("UPDATE user_sessions SET is_active = 0 WHERE id = ?", (session_id,))
        await self.conn.commit()

    async def update_session_check(self, session_id: int):
        await self.conn.execute(
            "UPDATE user_sessions SET last_check = datetime('now') WHERE id = ?", (session_id,)
        )
        await self.conn.commit()

    # ========== Session Settings ==========

    async def get_session_settings(self, session_id: int) -> dict:
        cursor = await self.conn.execute("SELECT * FROM session_settings WHERE session_id = ?", (session_id,))
        row = await cursor.fetchone()
        if row:
            return dict(row)
        await self.conn.execute("INSERT INTO session_settings (session_id) VALUES (?)", (session_id,))
        await self.conn.commit()
        return await self.get_session_settings(session_id)

    async def update_session_settings(self, session_id: int, **kwargs):
        if not kwargs:
            return
        fields = ", ".join(f"{k} = ?" for k in kwargs)
        values = list(kwargs.values()) + [session_id]
        await self.conn.execute(
            f"UPDATE session_settings SET {fields} WHERE session_id = ?", values
        )
        await self.conn.commit()

    # ========== Game Tasks ==========

    async def add_game_task(self, session_id: int, game_type: str, chat_id: int, chat_title: str = None, interval: int = 300) -> int:
        await self.conn.execute(
            """INSERT INTO game_tasks (session_id, game_type, chat_id, chat_title, interval_seconds, is_active)
               VALUES (?, ?, ?, ?, ?, 1)
               ON CONFLICT(session_id, game_type, chat_id) DO UPDATE SET
               is_active = 1, interval_seconds = excluded.interval_seconds, chat_title = excluded.chat_title""",
            (session_id, game_type, chat_id, chat_title, interval)
        )
        await self.conn.commit()
        cursor = await self.conn.execute(
            "SELECT id FROM game_tasks WHERE session_id = ? AND game_type = ? AND chat_id = ?",
            (session_id, game_type, chat_id)
        )
        row = await cursor.fetchone()
        return row["id"] if row else 0

    async def get_active_game_tasks(self, session_id: int = None) -> List[dict]:
        if session_id:
            cursor = await self.conn.execute(
                "SELECT * FROM game_tasks WHERE session_id = ? AND is_active = 1", (session_id,)
            )
        else:
            cursor = await self.conn.execute("SELECT * FROM game_tasks WHERE is_active = 1")
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def set_game_task_active(self, task_id: int, active: bool):
        await self.conn.execute(
            "UPDATE game_tasks SET is_active = ? WHERE id = ?", (int(active), task_id)
        )
        await self.conn.commit()

    async def update_game_task_last_run(self, task_id: int):
        await self.conn.execute(
            "UPDATE game_tasks SET last_run = datetime('now') WHERE id = ?", (task_id,)
        )
        await self.conn.commit()

    async def set_game_task_next_run(self, task_id: int, next_run_at: str):
        await self.conn.execute(
            "UPDATE game_tasks SET next_run_at = ? WHERE id = ?",
            (next_run_at, task_id),
        )
        await self.conn.commit()

    async def update_game_task_schedule(self, task_id: int, last_run: str, next_run_at: str):
        await self.conn.execute(
            "UPDATE game_tasks SET last_run = ?, next_run_at = ? WHERE id = ?",
            (last_run, next_run_at, task_id),
        )
        await self.conn.commit()

    async def update_game_interval(self, session_id: int, game_type: str, interval_seconds: int):
        """Update interval for ALL tasks of this game type for the session."""
        interval_seconds = max(300, min(3600, int(interval_seconds)))  # min 5 minutes
        await self.conn.execute(
            """UPDATE game_tasks SET interval_seconds = ?, next_run_at = NULL
               WHERE session_id = ? AND game_type = ?""",
            (interval_seconds, session_id, game_type)
        )
        await self.conn.commit()

    async def get_game_interval(self, session_id: int, game_type: str) -> int:
        """Get current interval for a game type (active preferred, else last known, else default)."""
        default = 1800 if game_type == "chico" else 300
        cursor = await self.conn.execute(
            """SELECT interval_seconds FROM game_tasks
               WHERE session_id = ? AND game_type = ? AND is_active = 1
               LIMIT 1""",
            (session_id, game_type)
        )
        row = await cursor.fetchone()
        if row:
            return int(row["interval_seconds"] or default)
        cursor = await self.conn.execute(
            """SELECT interval_seconds FROM game_tasks
               WHERE session_id = ? AND game_type = ?
               ORDER BY id DESC LIMIT 1""",
            (session_id, game_type)
        )
        row = await cursor.fetchone()
        return int(row["interval_seconds"] or default) if row else default

    async def remove_game_task(self, session_id: int, game_type: str, chat_id: int):
        await self.conn.execute(
            "UPDATE game_tasks SET is_active = 0 WHERE session_id = ? AND game_type = ? AND chat_id = ?",
            (session_id, game_type, chat_id)
        )
        await self.conn.commit()

    # ========== Forced Joins ==========

    async def add_forced_join(self, chat_id: int, title: str = None, username: str = None, link: str = None):
        await self.conn.execute(
            """INSERT INTO forced_joins (chat_id, chat_title, chat_username, invite_link)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(chat_id) DO UPDATE SET
               chat_title = excluded.chat_title, chat_username = excluded.chat_username,
               invite_link = excluded.invite_link, is_active = 1""",
            (chat_id, title, username, link)
        )
        await self.conn.commit()

    async def get_forced_joins(self) -> List[dict]:
        cursor = await self.conn.execute("SELECT * FROM forced_joins WHERE is_active = 1")
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def remove_forced_join(self, chat_id: int):
        await self.conn.execute("UPDATE forced_joins SET is_active = 0 WHERE chat_id = ?", (chat_id,))
        await self.conn.commit()

    # ========== Helpers ==========

    async def log_activity(self, action: str, user_id: int = None, details: str = None):
        await self.conn.execute(
            "INSERT INTO activity_log (user_id, action, details) VALUES (?, ?, ?)",
            (user_id, action, details)
        )
        await self.conn.commit()

    async def get_global(self, key: str, default=None):
        cursor = await self.conn.execute("SELECT value FROM global_settings WHERE key = ?", (key,))
        row = await cursor.fetchone()
        return row["value"] if row else default

    async def set_global(self, key: str, value: str):
        await self.conn.execute(
            "INSERT INTO global_settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value)
        )
        await self.conn.commit()


    # ========== Game switches (master on/off without losing chats) ==========

    async def get_game_switch(self, session_id: int, game_type: str) -> bool:
        cursor = await self.conn.execute(
            "SELECT is_enabled FROM game_switches WHERE session_id = ? AND game_type = ?",
            (session_id, game_type),
        )
        row = await cursor.fetchone()
        if row is None:
            return True  # default on
        return bool(row["is_enabled"])

    async def set_game_switch(self, session_id: int, game_type: str, enabled: bool):
        await self.conn.execute(
            """INSERT INTO game_switches (session_id, game_type, is_enabled)
               VALUES (?, ?, ?)
               ON CONFLICT(session_id, game_type) DO UPDATE SET is_enabled = excluded.is_enabled""",
            (session_id, game_type, 1 if enabled else 0),
        )
        await self.conn.commit()

    # ========== NFT access & orders ==========

    async def has_nft_access(self, user_id: int) -> bool:
        cursor = await self.conn.execute(
            "SELECT is_active FROM nft_access WHERE user_id = ? AND is_active = 1",
            (user_id,),
        )
        row = await cursor.fetchone()
        return bool(row)

    async def set_nft_access(self, user_id: int, active: bool, granted_by: int = None):
        if active:
            await self.conn.execute(
                """INSERT INTO nft_access (user_id, granted_by, is_active)
                   VALUES (?, ?, 1)
                   ON CONFLICT(user_id) DO UPDATE SET is_active = 1, granted_by = excluded.granted_by,
                   granted_at = datetime('now')""",
                (user_id, granted_by),
            )
        else:
            await self.conn.execute(
                "UPDATE nft_access SET is_active = 0 WHERE user_id = ?",
                (user_id,),
            )
        await self.conn.commit()

    async def add_nft_order(self, session_id: int, owner_id: int, gift_name: str, gift_id: str,
                            max_stars: int, recipient_id: int, quantity: int) -> int:
        cursor = await self.conn.execute(
            """INSERT INTO nft_orders
               (session_id, owner_id, gift_name, gift_id, max_stars, recipient_id, quantity, bought_count, is_active)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0, 1)""",
            (session_id, owner_id, gift_name, gift_id, max_stars, recipient_id, quantity),
        )
        await self.conn.commit()
        return cursor.lastrowid

    
    async def get_nft_orders(self, session_id: int, active_only: bool = True):
        if active_only:
            cursor = await self.conn.execute(
                "SELECT * FROM nft_orders WHERE session_id = ? AND is_active = 1 ORDER BY id DESC",
                (session_id,),
            )
        else:
            cursor = await self.conn.execute(
                "SELECT * FROM nft_orders WHERE session_id = ? ORDER BY id DESC",
                (session_id,),
            )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def get_active_nft_orders(self, session_id: int = None):
        if session_id:
            cursor = await self.conn.execute(
                "SELECT * FROM nft_orders WHERE session_id = ? AND is_active = 1",
                (session_id,),
            )
        else:
            cursor = await self.conn.execute("SELECT * FROM nft_orders WHERE is_active = 1")
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def update_nft_order(self, order_id: int, **kwargs):
        if not kwargs:
            return
        fields = ", ".join(f"{k} = ?" for k in kwargs)
        values = list(kwargs.values()) + [order_id]
        await self.conn.execute(f"UPDATE nft_orders SET {fields} WHERE id = ?", values)
        await self.conn.commit()

    # ---------- Tabchi ----------
    async def create_tabchi(
        self,
        session_id: int,
        owner_id: int,
        name: str,
        message_text: str,
        target_chat_id,
        target_link: str,
        target_title: str,
        interval_seconds: int,
    ) -> int:
        interval_seconds = max(300, int(interval_seconds))
        cursor = await self.conn.execute(
            """INSERT INTO tabchi
               (session_id, owner_id, name, message_text, target_chat_id,
                target_link, target_title, interval_seconds, is_active)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)""",
            (
                session_id,
                owner_id,
                (name or "")[:64],
                message_text or "",
                target_chat_id,
                target_link or "",
                (target_title or "")[:128],
                interval_seconds,
            ),
        )
        await self.conn.commit()
        return int(cursor.lastrowid)

    async def get_tabchi(self, tabchi_id: int):
        cursor = await self.conn.execute("SELECT * FROM tabchi WHERE id = ?", (tabchi_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def list_tabchi(self, session_id: int):
        cursor = await self.conn.execute(
            "SELECT * FROM tabchi WHERE session_id = ? ORDER BY id DESC",
            (session_id,),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def count_active_tabchi(self, session_id: int) -> int:
        cursor = await self.conn.execute(
            "SELECT COUNT(*) AS c FROM tabchi WHERE session_id = ? AND is_active = 1",
            (session_id,),
        )
        row = await cursor.fetchone()
        return int(row["c"] if row else 0)

    async def update_tabchi(self, tabchi_id: int, **kwargs):
        if not kwargs:
            return
        if "interval_seconds" in kwargs:
            kwargs["interval_seconds"] = max(300, int(kwargs["interval_seconds"]))
        fields = ", ".join(f"{k} = ?" for k in kwargs)
        values = list(kwargs.values()) + [tabchi_id]
        await self.conn.execute(f"UPDATE tabchi SET {fields} WHERE id = ?", values)
        await self.conn.commit()

    async def delete_tabchi(self, tabchi_id: int):
        await self.conn.execute("DELETE FROM tabchi WHERE id = ?", (tabchi_id,))
        await self.conn.commit()

    async def get_active_tabchi_all(self):
        cursor = await self.conn.execute("SELECT * FROM tabchi WHERE is_active = 1")
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]


db = Database()
