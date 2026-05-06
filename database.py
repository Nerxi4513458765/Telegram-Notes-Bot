import sqlite3
from datetime import datetime
from typing import Optional
 
 
class Database:
    def __init__(self, db_path: str = "notes.db"):
        self.db_path = db_path
        self._init_db()
 
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn
 
    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id         INTEGER PRIMARY KEY,
                    created_at TEXT NOT NULL
                );
 
                CREATE TABLE IF NOT EXISTS notes (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id    INTEGER NOT NULL,
                    text       TEXT    NOT NULL,
                    created_at TEXT    NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id)
                );
 
                CREATE TABLE IF NOT EXISTS reminders (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id     INTEGER NOT NULL,
                    note_id     INTEGER NOT NULL,
                    remind_at   TEXT    NOT NULL,
                    is_sent     INTEGER NOT NULL DEFAULT 0,
                    created_at  TEXT    NOT NULL,
                    FOREIGN KEY (note_id) REFERENCES notes(id)
                );
 
                CREATE INDEX IF NOT EXISTS idx_notes_user ON notes(user_id);
                CREATE INDEX IF NOT EXISTS idx_reminders_chat ON reminders(chat_id);
                CREATE INDEX IF NOT EXISTS idx_reminders_sent ON reminders(is_sent);
            """)
 
    # ── Пользователи ──────────────────────────
 
    def ensure_user(self, user_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO users (id, created_at) VALUES (?, ?)",
                (user_id, _now())
            )
 
    def add_note(self, user_id: int, text: str) -> int:
        self.ensure_user(user_id)
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO notes (user_id, text, created_at) VALUES (?, ?, ?)",
                (user_id, text, _now())
            )
            return cursor.lastrowid
 
    def get_notes(self, user_id: int, limit: int = 20) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, text, created_at FROM notes "
                "WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, limit)
            ).fetchall()
        return [dict(r) for r in rows]
 
    def get_note(self, user_id: int, note_id: int) -> Optional[dict]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, text, created_at FROM notes WHERE id = ? AND user_id = ?",
                (note_id, user_id)
            ).fetchone()
        return dict(row) if row else None
 
    def update_note(self, user_id: int, note_id: int, new_text: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE notes SET text = ? WHERE id = ? AND user_id = ?",
                (new_text, note_id, user_id)
            )
        return cursor.rowcount > 0
 
    def delete_note(self, user_id: int, note_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM notes WHERE id = ? AND user_id = ?",
                (note_id, user_id)
            )
        return cursor.rowcount > 0
 
    def search_notes(self, user_id: int, query: str) -> list[dict]:
        pattern = f"%{query}%"
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, text, created_at FROM notes "
                "WHERE user_id = ? AND text LIKE ? ORDER BY id DESC",
                (user_id, pattern)
            ).fetchall()
        return [dict(r) for r in rows]
 
    def add_reminder(self, chat_id: int, note_id: int, remind_at: datetime) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO reminders (chat_id, note_id, remind_at, created_at) VALUES (?, ?, ?, ?)",
                (chat_id, note_id, remind_at.strftime("%Y-%m-%d %H:%M:%S"), _now())
            )
            return cursor.lastrowid
 
    def get_reminders(self, chat_id: int) -> list[dict]:
        """Активные напоминания пользователя."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT r.id, r.note_id, r.remind_at, n.text as note_text
                FROM reminders r
                JOIN notes n ON n.id = r.note_id
                WHERE r.chat_id = ? AND r.is_sent = 0
                ORDER BY r.remind_at ASC
                """,
                (chat_id,)
            ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            # Форматируем дату для отображения
            dt = datetime.strptime(d["remind_at"], "%Y-%m-%d %H:%M:%S")
            d["remind_at"] = dt.strftime("%d.%m.%Y в %H:%M")
            result.append(d)
        return result
 
    def get_due_reminders(self) -> list[dict]:
        """Напоминания, время которых наступило."""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT r.id, r.chat_id, r.note_id, n.text as note_text
                FROM reminders r
                JOIN notes n ON n.id = r.note_id
                WHERE r.is_sent = 0 AND r.remind_at <= ?
                """,
                (now,)
            ).fetchall()
        return [dict(r) for r in rows]
 
    def mark_reminder_sent(self, reminder_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE reminders SET is_sent = 1 WHERE id = ?",
                (reminder_id,)
            )
 
 
def _now() -> str:
    return datetime.now().strftime("%d.%m.%Y %H:%M")