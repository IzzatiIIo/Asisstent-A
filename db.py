"""SQLite ma'lumotlar bazasi qatlami.

Disk joyini tejash uchun audio fayllarning o'zi emas, balki faqat matn,
ovozli xabarlar transkripti va qisqa kontakt ma'lumotlari saqlanadi.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import threading
from typing import Any


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self):
        with self._lock:
            conn = sqlite3.connect(self.db_path, timeout=30)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS contacts (
                    chat_id INTEGER PRIMARY KEY,
                    full_name TEXT NOT NULL DEFAULT '',
                    username TEXT NOT NULL DEFAULT '',
                    is_paused INTEGER NOT NULL DEFAULT 0,
                    notes TEXT NOT NULL DEFAULT '',
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER NOT NULL,
                    telegram_msg_id INTEGER,
                    direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
                    msg_type TEXT NOT NULL DEFAULT 'text',
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (chat_id) REFERENCES contacts(chat_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_messages_chat_time
                    ON messages(chat_id, created_at DESC);

                CREATE INDEX IF NOT EXISTS idx_messages_time
                    ON messages(created_at DESC);
                """
            )

    def seed_defaults(self, defaults: dict[str, str]) -> None:
        now = _utc_now_iso()
        with self._connect() as conn:
            for key, value in defaults.items():
                conn.execute(
                    """
                    INSERT OR IGNORE INTO settings (key, value, updated_at)
                    VALUES (?, ?, ?)
                    """,
                    (key, value, now),
                )

    def get_setting(self, key: str, default: str = "") -> str:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = ?",
                (key,),
            ).fetchone()
            return row["value"] if row else default

    def get_bool_setting(self, key: str, default: bool = False) -> bool:
        val = self.get_setting(key, "1" if default else "0").strip().lower()
        return val in {"1", "true", "yes", "on"}

    def set_setting(self, key: str, value: str) -> None:
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (key, value, now),
            )

    def upsert_contact(
        self,
        chat_id: int,
        full_name: str = "",
        username: str = "",
    ) -> None:
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO contacts (chat_id, full_name, username, first_seen, last_seen)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    full_name = CASE WHEN excluded.full_name != '' THEN excluded.full_name ELSE contacts.full_name END,
                    username = CASE WHEN excluded.username != '' THEN excluded.username ELSE contacts.username END,
                    last_seen = excluded.last_seen
                """,
                (chat_id, full_name.strip(), username.strip(), now, now),
            )

    def is_chat_paused(self, chat_id: int) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT is_paused FROM contacts WHERE chat_id = ?",
                (chat_id,),
            ).fetchone()
            return bool(row["is_paused"]) if row else False

    def set_chat_paused(self, chat_id: int, paused: bool) -> None:
        self.upsert_contact(chat_id)
        with self._connect() as conn:
            conn.execute(
                "UPDATE contacts SET is_paused = ? WHERE chat_id = ?",
                (1 if paused else 0, chat_id),
            )

    def save_message(
        self,
        chat_id: int,
        direction: str,
        content: str,
        msg_type: str = "text",
        telegram_msg_id: int | None = None,
        full_name: str = "",
        username: str = "",
    ) -> int:
        now = _utc_now_iso()
        clean_content = content.strip()
        if not clean_content:
            clean_content = "[bo'sh xabar]"
        # Juda uzun matnlar bazani shishirib yubormasligi uchun cheklash
        if len(clean_content) > 4000:
            clean_content = clean_content[:4000] + "..."

        self.upsert_contact(chat_id, full_name=full_name, username=username)
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO messages (chat_id, telegram_msg_id, direction, msg_type, content, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (chat_id, telegram_msg_id, direction, msg_type, clean_content, now),
            )
            return int(cur.lastrowid)

    def get_recent_history(self, chat_id: int, limit: int = 12) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT direction, msg_type, content, created_at
                FROM messages
                WHERE chat_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (chat_id, limit),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def get_recent_dialogs(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    m.chat_id,
                    c.full_name,
                    c.username,
                    c.is_paused,
                    m.direction,
                    m.msg_type,
                    m.content,
                    m.created_at
                FROM messages m
                JOIN contacts c ON c.chat_id = m.chat_id
                ORDER BY m.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_stats(self) -> dict[str, Any]:
        today_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._connect() as conn:
            contacts_count = conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
            messages_count = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            voice_count = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE msg_type IN ('voice', 'audio') AND direction = 'in'"
            ).fetchone()[0]
            today_count = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE created_at LIKE ?",
                (f"{today_prefix}%",),
            ).fetchone()[0]
            paused_count = conn.execute(
                "SELECT COUNT(*) FROM contacts WHERE is_paused = 1"
            ).fetchone()[0]

        db_size_bytes = self.db_path.stat().st_size if self.db_path.exists() else 0
        return {
            "contacts": contacts_count,
            "messages": messages_count,
            "voice_messages": voice_count,
            "today_messages": today_count,
            "paused_chats": paused_count,
            "db_size_kb": round(db_size_bytes / 1024, 2),
        }

    def cleanup_old_messages(self, retention_days: int) -> int:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat(
            timespec="seconds"
        )
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM messages WHERE created_at < ?",
                (cutoff,),
            )
            deleted = cur.rowcount or 0
            conn.commit()
            conn.execute("VACUUM;")
        return deleted
