"""每日维护：备份数据库、按保留期限清理明细。"""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from pathlib import Path

from .db import transaction

KEEP_BACKUPS = 7
DAY = 86400


def get_setting(con: sqlite3.Connection, key: str, default: str) -> str:
    row = con.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def set_setting(con: sqlite3.Connection, key: str, value: str) -> None:
    con.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))


def snapshot(source: Path, dest: Path, *, strip_login: bool = False) -> None:
    """用 SQLite 自带的备份接口复制，采集中也能得到一致的副本。在单独线程里运行。"""
    tmp = dest.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    os.close(os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600))
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30)
    out = sqlite3.connect(tmp)
    try:
        src.backup(out, pages=2000, sleep=0.01)
        out.execute("PRAGMA journal_mode = DELETE")
        if strip_login:
            out.executescript("DELETE FROM auth; DELETE FROM sessions; VACUUM;")
        if out.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("备份校验失败")
    finally:
        out.close()
        src.close()
    tmp.replace(dest)


def backup(db_path: Path) -> Path:
    folder = db_path.parent / "backups"
    folder.mkdir(mode=0o700, exist_ok=True)
    dest = folder / f"steamx-{datetime.now():%Y%m%d}.sqlite3"
    snapshot(db_path, dest)
    for old in sorted(folder.glob("steamx-*.sqlite3"))[:-KEEP_BACKUPS]:
        old.unlink()
    return dest


def prune(con: sqlite3.Connection, now: float, days: int) -> None:
    """清掉过期明细。时长记录保留每个游戏在期限前的最后一条，否则算不出之后的增长。"""
    if days <= 0:
        return
    old = now - days * DAY
    with transaction(con):
        con.execute("DELETE FROM presence_spans WHERE ended_at < ? AND NOT is_open", (old,))
        # past 是 Steam 给出真实日期的旧内容（成就、徽章等），不是程序记录的明细，不清
        con.execute("DELETE FROM events WHERE at < ? AND json_extract(data, '$.past') IS NULL", (old,))
        con.execute(
            """DELETE FROM playtime_log WHERE at < ?1 AND at < (SELECT MAX(at) FROM playtime_log x
                 WHERE x.steamid = playtime_log.steamid AND x.appid = playtime_log.appid AND x.at < ?1)""", (old,))
        con.execute("DELETE FROM cs2_log WHERE at < ?1 AND at < (SELECT MAX(at) FROM cs2_log x WHERE x.steamid = cs2_log.steamid)", (old,))
        con.execute("DELETE FROM library_checks WHERE at < ?", (old,))
        con.execute("DELETE FROM api_usage WHERE day < date(?, 'unixepoch')", (now - 30 * DAY,))
