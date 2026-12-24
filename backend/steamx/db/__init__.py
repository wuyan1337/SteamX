"""SQLite 连接与版本化迁移。新增迁移只能追加，不能改已发布的条目。"""
from __future__ import annotations

import fcntl
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

MIGRATIONS = [
    """
    CREATE TABLE profiles (
        steamid TEXT PRIMARY KEY,
        role TEXT NOT NULL CHECK (role IN ('target', 'friend')),
        active INTEGER NOT NULL DEFAULT 1,
        name TEXT, avatar TEXT, visibility INTEGER,
        friends_public INTEGER, playtime_public INTEGER,
        bans TEXT, last_seen_active REAL,
        added_at REAL NOT NULL
    );
    CREATE TABLE presence_spans (
        id INTEGER PRIMARY KEY,
        steamid TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE,
        state INTEGER NOT NULL, game_id TEXT, game_name TEXT, lobby TEXT, server TEXT,
        started_at REAL NOT NULL, ended_at REAL NOT NULL, is_open INTEGER NOT NULL DEFAULT 1
    );
    CREATE INDEX presence_by_profile ON presence_spans (steamid, started_at);
    CREATE UNIQUE INDEX presence_one_open ON presence_spans (steamid) WHERE is_open;
    CREATE TABLE games (appid INTEGER PRIMARY KEY, name TEXT NOT NULL);
    CREATE TABLE playtime_log (
        steamid TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE,
        appid INTEGER NOT NULL, at REAL NOT NULL, minutes INTEGER NOT NULL, last_played INTEGER,
        PRIMARY KEY (steamid, appid, at)
    ) WITHOUT ROWID;
    CREATE TABLE library_checks (
        steamid TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE, at REAL NOT NULL,
        PRIMARY KEY (steamid, at)
    ) WITHOUT ROWID;
    CREATE TABLE friend_edges (
        steamid TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE,
        friend TEXT NOT NULL, since INTEGER, first_seen REAL NOT NULL,
        misses INTEGER NOT NULL DEFAULT 0, removed_at REAL,
        PRIMARY KEY (steamid, friend)
    ) WITHOUT ROWID;
    CREATE INDEX friend_edges_reverse ON friend_edges (friend);
    CREATE TABLE events (
        id INTEGER PRIMARY KEY,
        steamid TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE,
        kind TEXT NOT NULL, at REAL NOT NULL, data TEXT NOT NULL
    );
    CREATE INDEX events_by_time ON events (at);
    CREATE INDEX events_by_profile ON events (steamid, at);
    CREATE TABLE jobs (
        steamid TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE,
        kind TEXT NOT NULL, due_at REAL NOT NULL, failures INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (steamid, kind)
    ) WITHOUT ROWID;
    CREATE INDEX jobs_due ON jobs (due_at);
    CREATE TABLE api_usage (
        day TEXT NOT NULL, method TEXT NOT NULL, calls INTEGER NOT NULL, PRIMARY KEY (day, method)
    ) WITHOUT ROWID;
    """,
    """
    ALTER TABLE profiles ADD COLUMN level INTEGER;
    ALTER TABLE profiles ADD COLUMN xp INTEGER;
    ALTER TABLE profiles ADD COLUMN summary TEXT;
    ALTER TABLE profiles ADD COLUMN custom_url TEXT;
    ALTER TABLE games ADD COLUMN icon TEXT;
    -- 评论、截图、评测、群组、徽章共用一张表，判断新增和消失的规则一致
    CREATE TABLE items (
        steamid TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE,
        kind TEXT NOT NULL, item_id TEXT NOT NULL, at REAL, data TEXT NOT NULL,
        first_seen REAL NOT NULL, misses INTEGER NOT NULL DEFAULT 0, removed_at REAL,
        PRIMARY KEY (steamid, kind, item_id)
    ) WITHOUT ROWID;
    CREATE TABLE item_syncs (
        steamid TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE,
        kind TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY (steamid, kind)
    ) WITHOUT ROWID;
    CREATE TABLE groups (gid TEXT PRIMARY KEY, name TEXT NOT NULL, url TEXT, avatar TEXT);
    CREATE TABLE achievements (
        steamid TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE,
        appid INTEGER NOT NULL, api TEXT NOT NULL, name TEXT NOT NULL, description TEXT, unlocked_at INTEGER NOT NULL,
        PRIMARY KEY (steamid, appid, api)
    ) WITHOUT ROWID;
    CREATE TABLE achievement_checks (
        steamid TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE,
        appid INTEGER NOT NULL, at REAL NOT NULL, total INTEGER NOT NULL, PRIMARY KEY (steamid, appid)
    ) WITHOUT ROWID;
    CREATE TABLE auth (id INTEGER PRIMARY KEY CHECK (id = 1), password TEXT NOT NULL, initial INTEGER NOT NULL);
    CREATE TABLE sessions (token TEXT PRIMARY KEY, expires_at REAL NOT NULL) WITHOUT ROWID;
    """,
    "CREATE TABLE pauses (source TEXT PRIMARY KEY, until REAL NOT NULL) WITHOUT ROWID;",
    """
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
    ALTER TABLE profiles ADD COLUMN note TEXT NOT NULL DEFAULT '';
    ALTER TABLE profiles ADD COLUMN tags TEXT NOT NULL DEFAULT '[]';
    ALTER TABLE profiles ADD COLUMN aliases TEXT;
    -- 只有用户改过的分组才存；没改过时每次按最新好友关系重算
    CREATE TABLE circles (
        id INTEGER PRIMARY KEY, target TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE, name TEXT, hub TEXT
    );
    CREATE TABLE circle_members (
        target TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE, friend TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE,
        circle INTEGER REFERENCES circles ON DELETE SET NULL, PRIMARY KEY (target, friend)
    ) WITHOUT ROWID;
    -- 带真实时间的旧内容补进动态
    INSERT INTO events (steamid, kind, at, data)
        SELECT steamid, 'friend_added', since, json_object('friend', friend, 'since', since, 'past', json('true')) FROM friend_edges e
        WHERE since > 0 AND removed_at IS NULL AND steamid IN (SELECT steamid FROM profiles WHERE role = 'target')
          AND NOT EXISTS (SELECT 1 FROM events v WHERE v.steamid = e.steamid AND v.kind = 'friend_added' AND json_extract(v.data, '$.friend') = e.friend);
    INSERT INTO events (steamid, kind, at, data)
        SELECT steamid, 'achievement', unlocked_at, json_object('appid', appid, 'name', name, 'description', description,
          'unlocked_at', unlocked_at, 'past', json('true')) FROM achievements a
        WHERE unlocked_at > 0 AND NOT EXISTS (SELECT 1 FROM events v WHERE v.steamid = a.steamid AND v.kind = 'achievement'
          AND json_extract(v.data, '$.appid') = a.appid AND json_extract(v.data, '$.name') = a.name);
    INSERT INTO events (steamid, kind, at, data)
        SELECT steamid, kind || '_added', at, json_set(data, '$.item', item_id, '$.past', json('true')) FROM items i
        WHERE at > 0 AND removed_at IS NULL AND kind IN ('badge', 'comment') AND NOT EXISTS (SELECT 1 FROM events v
          WHERE v.steamid = i.steamid AND v.kind = i.kind || '_added' AND json_extract(v.data, '$.item') = i.item_id);
    """,
    """
    -- 曾把“好友升为目标时原有的好友”误记成刚加的
    DELETE FROM events WHERE kind IN ('friend_added', 'friend_removed')
        AND steamid NOT IN (SELECT steamid FROM profiles WHERE role = 'target');
    UPDATE events SET at = json_extract(data, '$.since'), data = json_set(data, '$.past', json('true'))
        WHERE kind = 'friend_added' AND json_extract(data, '$.since') > 0 AND at - json_extract(data, '$.since') > 86400;
    INSERT OR IGNORE INTO item_syncs SELECT steamid, 'friend', added_at FROM profiles WHERE role = 'target' AND friends_public = 1;
    """,
    "DROP TABLE circle_members; DROP TABLE circles;",
    """
    -- 每日清理曾误删一年前的旧成就和徽章动态，从原始数据补回
    INSERT INTO events (steamid, kind, at, data)
        SELECT steamid, 'achievement', unlocked_at, json_object('appid', appid, 'name', name, 'description', description,
          'unlocked_at', unlocked_at, 'past', json('true')) FROM achievements a
        WHERE unlocked_at > 0 AND NOT EXISTS (SELECT 1 FROM events v WHERE v.steamid = a.steamid AND v.kind = 'achievement'
          AND json_extract(v.data, '$.appid') = a.appid AND json_extract(v.data, '$.name') = a.name);
    INSERT INTO events (steamid, kind, at, data)
        SELECT steamid, kind || '_added', at, json_set(data, '$.item', item_id, '$.past', json('true')) FROM items i
        WHERE at > 0 AND removed_at IS NULL AND kind IN ('badge', 'comment', 'screenshot', 'artwork', 'guide') AND NOT EXISTS (SELECT 1 FROM events v
          WHERE v.steamid = i.steamid AND v.kind = i.kind || '_added' AND json_extract(v.data, '$.item') = i.item_id);
    INSERT INTO events (steamid, kind, at, data)
        SELECT steamid, 'friend_added', since, json_object('friend', friend, 'since', since, 'past', json('true')) FROM friend_edges e
        WHERE since > 0 AND removed_at IS NULL AND steamid IN (SELECT steamid FROM profiles WHERE role = 'target')
          AND NOT EXISTS (SELECT 1 FROM events v WHERE v.steamid = e.steamid AND v.kind = 'friend_added' AND json_extract(v.data, '$.friend') = e.friend);
    """,
    """
    ALTER TABLE profiles ADD COLUMN look TEXT;
    CREATE TABLE cs2_log (
        steamid TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE, at REAL NOT NULL, stats TEXT NOT NULL,
        PRIMARY KEY (steamid, at)
    ) WITHOUT ROWID;
    """,
    "ALTER TABLE profiles ADD COLUMN cs2 TEXT;",
    """
    -- 打开好友页面时才读的内容，上次读完的时间
    CREATE TABLE views (
        steamid TEXT NOT NULL REFERENCES profiles ON DELETE CASCADE, kind TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY (steamid, kind)
    ) WITHOUT ROWID;
    """,
    """
    -- 最近 4 小时读时长的次数，未公开的也算
    CREATE TABLE library_calls (at REAL NOT NULL);
    INSERT INTO library_calls SELECT at FROM library_checks WHERE at > unixepoch() - 14400;
    """,
    """
    -- 学到的读取上限：被 Steam 拒绝就调低，一直没事再慢慢调回去
    CREATE TABLE budgets (name TEXT PRIMARY KEY, cap INTEGER NOT NULL, at REAL NOT NULL) WITHOUT ROWID;
    """,
]


def connect(path: Path | str) -> sqlite3.Connection:
    if path != ":memory:":
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
    con = sqlite3.connect(path, timeout=10, isolation_level=None, check_same_thread=False)  # 只在事件循环线程使用，测试客户端除外
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA synchronous = NORMAL")
    con.execute("PRAGMA foreign_keys = ON")
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if version > len(MIGRATIONS):
        raise RuntimeError("数据库来自更新版本的 SteamX，请先升级程序")
    for number, script in enumerate(MIGRATIONS[version:], version + 1):
        con.executescript(f"BEGIN; {script} PRAGMA user_version = {number}; COMMIT;")
    return con


class transaction:
    """with transaction(con): 全部成功才提交。"""

    def __init__(self, con: sqlite3.Connection) -> None:
        self.con = con

    def __enter__(self) -> sqlite3.Connection:
        self.con.execute("BEGIN IMMEDIATE")
        return self.con

    def __exit__(self, exc_type, *_: object) -> None:
        self.con.execute("ROLLBACK" if exc_type else "COMMIT")


@contextmanager
def exclusive(data_dir: Path) -> Iterator[None]:
    """同一个数据目录只允许一个采集程序。"""
    with open(data_dir / "collector.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("已有一个采集程序在使用这个数据库") from None
        yield
