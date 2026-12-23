"""单管理员登录：Argon2 密码、只存哈希的会话令牌、登录限流。"""
from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import time
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

COOKIE = "steamx_session"
TTL = 30 * 86400
MAX_FAILS, WINDOW = 8, 900
_hasher = PasswordHasher()


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Auth:
    def __init__(self, con: sqlite3.Connection, data_dir: Path) -> None:
        self.con, self.file = con, data_dir / "initial_password.txt"
        self.fails: list[float] = []
        if not con.execute("SELECT 1 FROM auth").fetchone():
            password = secrets.token_urlsafe(12)
            with os.fdopen(os.open(self.file, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600), "w") as f:
                f.write(password + "\n")
            con.execute("INSERT INTO auth VALUES (1, ?, 1)", (_hasher.hash(password),))

    def _verify(self, password: str) -> bool:
        try:
            return _hasher.verify(self.con.execute("SELECT password FROM auth").fetchone()[0], password)
        except VerifyMismatchError:
            return False

    def login(self, password: str) -> str | None:
        """成功返回令牌，密码错误返回 None，尝试过多抛 PermissionError。"""
        now = time.time()
        self.fails = [t for t in self.fails if t > now - WINDOW]
        if len(self.fails) >= MAX_FAILS:
            raise PermissionError
        if not self._verify(password):
            self.fails.append(now)
            return None
        token = secrets.token_urlsafe(32)
        self.con.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
        self.con.execute("INSERT INTO sessions VALUES (?, ?)", (_digest(token), now + TTL))
        return token

    def valid(self, token: str | None) -> bool:
        return bool(token) and self.con.execute(
            "SELECT 1 FROM sessions WHERE token = ? AND expires_at > ?", (_digest(token), time.time())).fetchone() is not None

    def logout(self, token: str | None) -> None:
        if token:
            self.con.execute("DELETE FROM sessions WHERE token = ?", (_digest(token),))

    def initial(self) -> bool:
        return bool(self.con.execute("SELECT initial FROM auth").fetchone()[0])

    def change(self, old: str, new: str, keep: str) -> bool:
        if not self._verify(old):
            return False
        self.con.execute("UPDATE auth SET password = ?, initial = 0", (_hasher.hash(new),))
        self.con.execute("DELETE FROM sessions WHERE token <> ?", (_digest(keep),))
        self.file.unlink(missing_ok=True)
        return True
