import os
import sqlite3
from pathlib import Path
from datetime import datetime, timedelta
from ngoab.utils.logger import logger

class AuthDatabase:
    def __init__(self, db_path: str | None = None):
        # Overridable via AUTH_DB_PATH so tests/CI can point this at a temp
        # file instead of writing to the real data/auth/auth.db.
        self.db_path = Path(db_path or os.getenv("AUTH_DB_PATH", "data/auth/auth.db"))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            # Users table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT DEFAULT 'admin',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Active tokens table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS tokens (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    token TEXT UNIQUE NOT NULL,
                    username TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                )
            """)
            conn.commit()
            logger.info("Auth database initialized successfully.")

    def get_user(self, username: str):
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT username, password_hash FROM users WHERE username = ?",
                (username,)
            ).fetchone()
            return row

    # --- unified-platform additions (roles / user management); schema unchanged ---------------
    def get_role(self, username: str) -> str | None:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute("SELECT role FROM users WHERE username = ?", (username,)).fetchone()
            return row[0] if row else None

    def list_users(self) -> list[dict]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute("SELECT username, role, created_at FROM users ORDER BY username").fetchall()
        return [{"username": r[0], "role": r[1], "created_at": r[2]} for r in rows]

    def upsert_user(self, username: str, password_hash: str, role: str) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)
                   ON CONFLICT(username) DO UPDATE SET password_hash = excluded.password_hash, role = excluded.role""",
                (username, password_hash, role),
            )
            conn.commit()

    def create_user_if_absent(self, username: str, password_hash: str, role: str) -> bool:
        """Insert without touching an existing account. Returns True when a row was created."""
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                (username, password_hash, role),
            )
            conn.commit()
            return cur.rowcount > 0

    def set_role(self, username: str, role: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute("UPDATE users SET role = ? WHERE username = ?", (role, username))
            conn.commit()
            return cur.rowcount > 0

    def delete_user(self, username: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute("DELETE FROM users WHERE username = ?", (username,))
            conn.execute("DELETE FROM tokens WHERE username = ?", (username,))
            conn.commit()
            return cur.rowcount > 0

    def count_users_with_role(self, role: str) -> int:
        with sqlite3.connect(self.db_path) as conn:
            return conn.execute("SELECT COUNT(*) FROM users WHERE role = ?", (role,)).fetchone()[0]

    def save_token(self, token: str, username: str, expires_in_minutes: int = 1440):  # 24 hours
        expires_at = (datetime.utcnow() + timedelta(minutes=expires_in_minutes)).isoformat()
        
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO tokens (token, username, created_at, expires_at)
                VALUES (?, ?, ?, ?)
            """, (token, username, datetime.utcnow().isoformat(), expires_at))
            conn.commit()

    def validate_token(self, token: str):
        """Returns username if token is valid, else None"""
        with sqlite3.connect(self.db_path) as conn:
            # FIX (unified platform): expires_at is stored as ISO-8601 with a 'T' separator, while
            # SQLite's datetime('now') uses a space. The string comparison therefore treated every
            # token as valid for the whole calendar day of its expiry. Compare like with like.
            row = conn.execute("""
                SELECT username, expires_at
                FROM tokens
                WHERE token = ? AND expires_at > ?
            """, (token, datetime.utcnow().isoformat())).fetchone()
            
            return row[0] if row else None

    def revoke_all_tokens(self, username: str):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM tokens WHERE username = ?", (username,))
            conn.commit()