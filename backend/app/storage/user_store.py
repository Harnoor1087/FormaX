import hashlib
import hmac
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..config import settings

VALID_ROLES = ("operator", "reviewer", "admin")
USERNAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{2,39}$")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_now_iso() -> str:
    return _utc_now().isoformat()


def _hash_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    )
    return f"scrypt${salt.hex()}${digest.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=2**14,
            r=8,
            p=1,
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _normalize_username(username: str) -> str:
    cleaned = username.strip().lower()
    if not USERNAME_PATTERN.match(cleaned):
        raise ValueError(
            "Username must be 3-40 characters using lowercase letters, numbers, '.', '_', or '-'."
        )
    return cleaned


class UserStore:
    """SQLite-backed user accounts and revocable fxs_... session storage."""

    def __init__(self, database_path: Optional[str] = None):
        self.database_path = Path(database_path or settings.DATABASE_PATH)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('operator', 'reviewer', 'admin')),
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_login_at TEXT
                );

                CREATE TABLE IF NOT EXISTS user_sessions (
                    session_id TEXT PRIMARY KEY,
                    token_hash TEXT NOT NULL UNIQUE,
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    last_used_at TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_users_username
                    ON users(username);
                CREATE INDEX IF NOT EXISTS idx_users_role
                    ON users(role, is_active);
                CREATE INDEX IF NOT EXISTS idx_user_sessions_token_hash
                    ON user_sessions(token_hash) WHERE revoked = 0;
                """
            )
            user_cols = {
                row["name"] for row in connection.execute("PRAGMA table_info(users)")
            }
            if "last_login_at" not in user_cols:
                connection.execute("ALTER TABLE users ADD COLUMN last_login_at TEXT")

            sess_cols = {
                row["name"] for row in connection.execute("PRAGMA table_info(user_sessions)")
            }
            if "revoked" not in sess_cols:
                connection.execute(
                    "ALTER TABLE user_sessions ADD COLUMN revoked INTEGER NOT NULL DEFAULT 0"
                )
            if "last_used_at" not in sess_cols:
                connection.execute("ALTER TABLE user_sessions ADD COLUMN last_used_at TEXT")

    @staticmethod
    def _public_user(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "user_id": row["user_id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "role": row["role"],
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "last_login_at": row["last_login_at"] if "last_login_at" in row.keys() else None,
        }

    def has_users(self) -> bool:
        with self._connect() as connection:
            row = connection.execute("SELECT 1 FROM users LIMIT 1").fetchone()
        return row is not None

    def bootstrap_admin(
        self,
        username: str,
        display_name: str,
        password: str,
    ) -> Dict[str, Any]:
        clean_username = _normalize_username(username)
        clean_display = display_name.strip()
        if not clean_display:
            raise ValueError("Display name is required.")
        password_hash = _hash_password(password)
        user_id = f"usr_{uuid.uuid4().hex[:12]}"
        now = _utc_now_iso()

        with self._connect() as connection:
            connection.isolation_level = None
            connection.execute("BEGIN IMMEDIATE")
            try:
                existing = connection.execute("SELECT 1 FROM users LIMIT 1").fetchone()
                if existing is not None:
                    raise PermissionError("Initial admin account has already been claimed.")
                connection.execute(
                    """INSERT INTO users
                       (user_id, username, display_name, role, password_hash, is_active, created_at, updated_at)
                       VALUES (?, ?, ?, 'admin', ?, 1, ?, ?)""",
                    (user_id, clean_username, clean_display, password_hash, now, now),
                )
                row = connection.execute(
                    "SELECT * FROM users WHERE user_id = ?", (user_id,)
                ).fetchone()
                connection.execute("COMMIT")
            except Exception:
                connection.execute("ROLLBACK")
                raise

        return self._public_user(row)

    def create_user(
        self,
        username: str,
        display_name: str,
        password: str,
        role: str,
    ) -> Dict[str, Any]:
        clean_username = _normalize_username(username)
        clean_display = display_name.strip()
        if not clean_display:
            raise ValueError("Display name is required.")
        clean_role = role.strip().lower()
        if clean_role not in VALID_ROLES:
            raise ValueError("Role must be 'operator', 'reviewer', or 'admin'.")
        password_hash = _hash_password(password)
        user_id = f"usr_{uuid.uuid4().hex[:12]}"
        now = _utc_now_iso()

        with self._connect() as connection:
            existing = connection.execute(
                "SELECT 1 FROM users WHERE username = ?", (clean_username,)
            ).fetchone()
            if existing is not None:
                raise FileExistsError(f"Username '{clean_username}' already exists.")
            connection.execute(
                """INSERT INTO users
                   (user_id, username, display_name, role, password_hash, is_active, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, 1, ?, ?)""",
                (user_id, clean_username, clean_display, clean_role, password_hash, now, now),
            )
            row = connection.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
        return self._public_user(row)

    def authenticate(self, username: str, password: str) -> Optional[Dict[str, Any]]:
        cleaned = username.strip().lower()
        if not cleaned or not password:
            return None
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE username = ?", (cleaned,)
            ).fetchone()
            if row is None or not row["is_active"]:
                return None
            if not _verify_password(password, row["password_hash"]):
                return None
            now = _utc_now_iso()
            connection.execute(
                "UPDATE users SET last_login_at = ? WHERE user_id = ?",
                (now, row["user_id"]),
            )
            updated = connection.execute(
                "SELECT * FROM users WHERE user_id = ?", (row["user_id"],)
            ).fetchone()
        return self._public_user(updated)

    def create_session(self, user_id: str, ttl_hours: int = 12) -> tuple[str, Dict[str, Any]]:
        raw_token = f"fxs_{secrets.token_urlsafe(32)}"
        token_hash = _hash_session_token(raw_token)
        session_id = f"ses_{uuid.uuid4().hex[:12]}"
        now = _utc_now()
        expires_at = (now + timedelta(hours=ttl_hours)).isoformat()

        with self._connect() as connection:
            connection.execute(
                """INSERT INTO user_sessions
                   (session_id, token_hash, user_id, created_at, expires_at, revoked, last_used_at)
                   VALUES (?, ?, ?, ?, ?, 0, ?)""",
                (session_id, token_hash, user_id, now.isoformat(), expires_at, now.isoformat()),
            )
            user_row = connection.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
        if user_row is None:
            raise ValueError("User not found.")
        return raw_token, self._public_user(user_row)

    def validate_session(self, raw_token: str) -> Optional[Dict[str, Any]]:
        token_hash = _hash_session_token(raw_token)
        with self._connect() as connection:
            row = connection.execute(
                """SELECT s.session_id, s.expires_at, s.revoked,
                          u.user_id, u.username, u.display_name, u.role, u.is_active AS user_active
                   FROM user_sessions s
                   JOIN users u ON u.user_id = s.user_id
                   WHERE s.token_hash = ? AND s.revoked = 0""",
                (token_hash,),
            ).fetchone()
            if row is None or not row["user_active"]:
                return None
            try:
                expires_at = datetime.fromisoformat(row["expires_at"])
            except (ValueError, TypeError):
                return None
            if _utc_now() > expires_at:
                connection.execute(
                    "UPDATE user_sessions SET revoked = 1 WHERE session_id = ?",
                    (row["session_id"],),
                )
                return None
            connection.execute(
                "UPDATE user_sessions SET last_used_at = ? WHERE session_id = ?",
                (_utc_now_iso(), row["session_id"]),
            )
        return {
            "session_id": row["session_id"],
            "user_id": row["user_id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "role": row["role"],
        }

    def revoke_session_by_token(self, raw_token: str) -> bool:
        token_hash = _hash_session_token(raw_token)
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE user_sessions SET revoked = 1 WHERE token_hash = ? AND revoked = 0",
                (token_hash,),
            )
        return cursor.rowcount > 0

    def list_users(self) -> List[Dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM users ORDER BY created_at DESC, username ASC"
            ).fetchall()
        return [self._public_user(row) for row in rows]

    def get_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
        return self._public_user(row) if row else None

    def update_user(
        self,
        user_id: str,
        *,
        display_name: Optional[str] = None,
        role: Optional[str] = None,
        is_active: Optional[bool] = None,
        password: Optional[str] = None,
        actor_user_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        with self._connect() as connection:
            current = connection.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
            if current is None:
                return None

            next_display = (
                display_name.strip() if display_name is not None else current["display_name"]
            )
            if not next_display:
                raise ValueError("Display name cannot be empty.")

            next_role = role.strip().lower() if role is not None else current["role"]
            if next_role not in VALID_ROLES:
                raise ValueError("Role must be 'operator', 'reviewer', or 'admin'.")

            next_active = current["is_active"] if is_active is None else (1 if is_active else 0)

            if actor_user_id and actor_user_id == user_id:
                if not next_active:
                    raise ValueError("You cannot deactivate your own admin account.")
                if next_role != "admin":
                    raise ValueError("You cannot demote your own admin role.")

            if current["role"] == "admin" and current["is_active"] and (
                next_role != "admin" or not next_active
            ):
                active_admins = connection.execute(
                    "SELECT COUNT(*) AS count FROM users WHERE role = 'admin' AND is_active = 1"
                ).fetchone()["count"]
                if active_admins <= 1:
                    raise ValueError("At least one active admin account must remain.")

            next_hash = (
                _hash_password(password) if password is not None else current["password_hash"]
            )
            now = _utc_now_iso()
            connection.execute(
                """UPDATE users
                   SET display_name = ?, role = ?, is_active = ?, password_hash = ?, updated_at = ?
                   WHERE user_id = ?""",
                (next_display, next_role, next_active, next_hash, now, user_id),
            )
            if not next_active or next_role != current["role"]:
                connection.execute(
                    "UPDATE user_sessions SET revoked = 1 WHERE user_id = ?",
                    (user_id,),
                )
            updated = connection.execute(
                "SELECT * FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
        return self._public_user(updated)


user_store = UserStore()
