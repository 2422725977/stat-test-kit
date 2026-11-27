"""Lightweight SQLite WAL storage for users, OTPs, hashed API keys, and daily quotas.

Privacy invariant: statistical input payloads are NEVER written to this database.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_TZ_CN = timezone(timedelta(hours=8))


def today_cn() -> str:
    return datetime.now(_TZ_CN).strftime("%Y-%m-%d")


def seconds_until_midnight_cn() -> int:
    now = datetime.now(_TZ_CN)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((tomorrow - now).total_seconds()))


class Database:
    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=5.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL UNIQUE,
                    created_at INTEGER NOT NULL,
                    last_login_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS email_otps (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL,
                    code_hash TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    used INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_otps_email ON email_otps(email, created_at);

                CREATE TABLE IF NOT EXISTS api_keys (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    key_prefix TEXT NOT NULL,
                    key_hash TEXT NOT NULL UNIQUE,
                    created_at INTEGER NOT NULL,
                    last_used_at INTEGER,
                    revoked_at INTEGER
                );
                CREATE INDEX IF NOT EXISTS idx_api_keys_user ON api_keys(user_id);

                CREATE TABLE IF NOT EXISTS daily_usage (
                    subject_key TEXT NOT NULL,
                    day TEXT NOT NULL,
                    light_used INTEGER NOT NULL DEFAULT 0,
                    heavy_used INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (subject_key, day)
                );

                CREATE TABLE IF NOT EXISTS mail_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL,
                    ip TEXT NOT NULL,
                    day TEXT NOT NULL,
                    sent_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_mail_day ON mail_audit(day);
                CREATE INDEX IF NOT EXISTS idx_mail_email ON mail_audit(email, sent_at);
                CREATE INDEX IF NOT EXISTS idx_mail_ip ON mail_audit(ip, sent_at);
                """
            )

    # --- Users ---
    def get_or_create_user(self, email: str) -> int:
        norm = email.strip().lower()
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT id FROM users WHERE email = ?", (norm,)).fetchone()
            if row:
                conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, row["id"]))
                return int(row["id"])
            cur = conn.execute(
                "INSERT INTO users(email, created_at, last_login_at) VALUES (?, ?, ?)",
                (norm, now, now),
            )
            return int(cur.lastrowid)

    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT id, email, created_at, last_login_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            return dict(row) if row else None

    # --- Email OTPs ---
    def create_otp(self, email: str, code_hash: str, ttl_seconds: int = 600) -> None:
        norm = email.strip().lower()
        now = int(time.time())
        with self._lock, self._connect() as conn:
            # Lazily clean expired OTPs older than 1 day
            conn.execute("DELETE FROM email_otps WHERE expires_at < ?", (now - 86400,))
            # Invalidate previous unused codes for the same email
            conn.execute("UPDATE email_otps SET used = 1 WHERE email = ? AND used = 0", (norm,))
            conn.execute(
                "INSERT INTO email_otps(email, code_hash, expires_at, attempts, used, created_at) VALUES (?, ?, ?, 0, 0, ?)",
                (norm, code_hash, now + ttl_seconds, now),
            )

    def get_active_otp(self, email: str) -> dict[str, Any] | None:
        norm = email.strip().lower()
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, email, code_hash, expires_at, attempts, used
                FROM email_otps
                WHERE email = ? AND used = 0 AND expires_at >= ?
                ORDER BY id DESC LIMIT 1
                """,
                (norm, now),
            ).fetchone()
            return dict(row) if row else None

    def increment_otp_attempt(self, otp_id: int, max_attempts: int = 5) -> int:
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE email_otps SET attempts = attempts + 1 WHERE id = ?", (otp_id,))
            row = conn.execute("SELECT attempts FROM email_otps WHERE id = ?", (otp_id,)).fetchone()
            attempts = int(row["attempts"]) if row else max_attempts
            if attempts >= max_attempts:
                conn.execute("UPDATE email_otps SET used = 1 WHERE id = ?", (otp_id,))
            return attempts

    def mark_otp_used(self, otp_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE email_otps SET used = 1 WHERE id = ?", (otp_id,))

    # --- Mail audit & rate checks ---
    def mail_rate_counts(self, email: str, ip: str, day: str) -> dict[str, int]:
        norm = email.strip().lower()
        now = int(time.time())
        hour_ago = now - 3600
        with self._lock, self._connect() as conn:
            daily_total = int(
                conn.execute("SELECT COUNT(*) FROM mail_audit WHERE day = ?", (day,)).fetchone()[0]
            )
            email_hour = int(
                conn.execute(
                    "SELECT COUNT(*) FROM mail_audit WHERE email = ? AND sent_at >= ?",
                    (norm, hour_ago),
                ).fetchone()[0]
            )
            ip_hour = int(
                conn.execute(
                    "SELECT COUNT(*) FROM mail_audit WHERE ip = ? AND sent_at >= ?",
                    (ip, hour_ago),
                ).fetchone()[0]
            )
            last_row = conn.execute(
                "SELECT sent_at FROM mail_audit WHERE email = ? ORDER BY id DESC LIMIT 1",
                (norm,),
            ).fetchone()
            last_sent_at = int(last_row["sent_at"]) if last_row else 0
            return {
                "daily_total": daily_total,
                "email_hour": email_hour,
                "ip_hour": ip_hour,
                "last_sent_at": last_sent_at,
            }

    def record_mail_sent(self, email: str, ip: str, day: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO mail_audit(email, ip, day, sent_at) VALUES (?, ?, ?, ?)",
                (email.strip().lower(), ip, day, int(time.time())),
            )

    # --- API Keys ---
    def count_active_api_keys(self, user_id: int) -> int:
        with self._lock, self._connect() as conn:
            return int(
                conn.execute(
                    "SELECT COUNT(*) FROM api_keys WHERE user_id = ? AND revoked_at IS NULL",
                    (user_id,),
                ).fetchone()[0]
            )

    def create_api_key(self, user_id: int, name: str, key_prefix: str, key_hash: str) -> dict[str, Any]:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO api_keys(user_id, name, key_prefix, key_hash, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, name, key_prefix, key_hash, now),
            )
            return {
                "id": int(cur.lastrowid),
                "name": name,
                "key_prefix": key_prefix,
                "created_at": now,
                "last_used_at": None,
                "revoked_at": None,
            }

    def list_api_keys(self, user_id: int) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, name, key_prefix, created_at, last_used_at, revoked_at
                FROM api_keys
                WHERE user_id = ?
                ORDER BY id DESC
                """,
                (user_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def lookup_api_key_by_hash(self, key_hash: str) -> dict[str, Any] | None:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT k.id AS key_id, k.user_id, u.email
                FROM api_keys k
                JOIN users u ON u.id = k.user_id
                WHERE k.key_hash = ? AND k.revoked_at IS NULL
                """,
                (key_hash,),
            ).fetchone()
            if not row:
                return None
            conn.execute("UPDATE api_keys SET last_used_at = ? WHERE id = ?", (now, row["key_id"]))
            return dict(row)

    def revoke_api_key(self, user_id: int, key_id: int) -> bool:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE api_keys SET revoked_at = ? WHERE id = ? AND user_id = ? AND revoked_at IS NULL",
                (now, key_id, user_id),
            )
            return cur.rowcount > 0

    # --- Daily Usage ---
    def get_usage(self, subject_key: str, day: str | None = None) -> tuple[int, int]:
        d = day or today_cn()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT light_used, heavy_used FROM daily_usage WHERE subject_key = ? AND day = ?",
                (subject_key, d),
            ).fetchone()
            return (int(row["light_used"]), int(row["heavy_used"])) if row else (0, 0)

    def increment_usage(self, subject_key: str, kind: str, day: str | None = None) -> tuple[int, int]:
        d = day or today_cn()
        col = "light_used" if kind == "light" else "heavy_used"
        with self._lock, self._connect() as conn:
            conn.execute(
                f"""
                INSERT INTO daily_usage(subject_key, day, light_used, heavy_used)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(subject_key, day) DO UPDATE SET {col} = {col} + 1
                """,
                (subject_key, d, 1 if kind == "light" else 0, 1 if kind == "heavy" else 0),
            )
            row = conn.execute(
                "SELECT light_used, heavy_used FROM daily_usage WHERE subject_key = ? AND day = ?",
                (subject_key, d),
            ).fetchone()
            return int(row["light_used"]), int(row["heavy_used"])
