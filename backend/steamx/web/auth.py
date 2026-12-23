"""单管理员登录：Argon2 密码、只存哈希的会话令牌、登录限流。"""
from __future__ import annotations

import hashlib
import secrets
import sqlite3
import time
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from ..config import write_secret

COOKIE = "steamx_session"
TTL = 30 * 86400
MAX_FAILS, MAX_TOTAL, WINDOW = 8, 200, 900  # 每个地址、所有地址合计、多少秒内
_hasher = PasswordHasher()


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Auth:
    def __init__(self, con: sqlite3.Connection, data_dir: Path) -> None:
        self.con, self.file = con, data_dir / "initial_password.txt"
        self.fails: list[tuple[float, str]] = []
        if not con.execute("SELECT 1 FROM auth").fetchone():
            self.reset()

    def reset(self) -> str:
        """生成新的随机密码并让所有设备退出登录。"""
        password = secrets.token_hex(8)  # 只有数字和小写字母，方便手抄
        write_secret(self.file, password)
        self.con.execute("INSERT OR REPLACE INTO auth VALUES (1, ?, 1)", (_hasher.hash(password),))
        self.con.execute("DELETE FROM sessions")
        return password

    def _verify(self, password: str) -> bool:
        try:
            return _hasher.verify(self.con.execute("SELECT password FROM auth").fetchone()[0], password)
        except VerifyMismatchError:
            return False

    def login(self, password: str, ip: str = "") -> str | None:
        """成功返回令牌，密码错误返回 None，尝试过多抛 PermissionError。"""
        now = time.time()
        self.fails = [f for f in self.fails if f[0] > now - WINDOW]
        if len(self.fails) >= MAX_TOTAL or sum(f[1] == ip for f in self.fails) >= MAX_FAILS:
            raise PermissionError
        if not self._verify(password):
            self.fails.append((now, ip))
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
