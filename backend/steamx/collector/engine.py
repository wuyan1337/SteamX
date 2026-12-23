"""采集引擎：状态轮询 + 持久化的到期任务队列。

原则：请求失败、资料未公开、程序没在运行，都是“未知”，绝不记成离线或删除。
任务到期时间存在数据库里，重启后接着跑，也便于用虚拟时钟测试。
"""
from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import time
import zlib
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from ..config import Settings
from ..db import transaction
from ..steam.api import InvalidKey, RateLimited, SteamClient, SteamError

log = logging.getLogger(__name__)
SYNC_LAG = 2 * 3600  # Steam 上报时长可能延迟
BAN_FIELDS = ("CommunityBanned", "VACBanned", "NumberOfVACBans", "NumberOfGameBans", "EconomyBan")


class Collector:
    def __init__(
        self, con: sqlite3.Connection, client: SteamClient, settings: Settings, clock: Callable[[], float] = time.time
    ) -> None:
        self.con, self.client, self.cfg, self.clock = con, client, settings, clock
        self.paused_until = 0.0
        client.on_call = self._count_call

    # ---- 额度 ------------------------------------------------------------
    def _day(self) -> str:
        return datetime.fromtimestamp(self.clock(), UTC).strftime("%Y-%m-%d")

    def _count_call(self, method: str) -> None:
        self.con.execute(
            "INSERT INTO api_usage VALUES (?, ?, 1) ON CONFLICT DO UPDATE SET calls = calls + 1", (self._day(), method)
        )

    def calls_today(self) -> int:
        return self.con.execute("SELECT COALESCE(SUM(calls), 0) FROM api_usage WHERE day = ?", (self._day(),)).fetchone()[0]

    # ---- 名单 ------------------------------------------------------------
    def add_target(self, steamid: str) -> None:
        with transaction(self.con):
            self._ensure_profile(steamid, "target")

    def remove_target(self, steamid: str) -> None:
        """取消目标：仍是其他目标好友的降为好友，其余连同数据一起删除。"""
        with transaction(self.con):
            self.con.execute("UPDATE profiles SET role = 'friend' WHERE steamid = ?", (steamid,))
            self.con.execute(
                """DELETE FROM profiles WHERE role = 'friend' AND NOT EXISTS (
                     SELECT 1 FROM friend_edges e JOIN profiles t ON t.steamid = e.steamid
                     WHERE t.role = 'target' AND e.friend = profiles.steamid)"""
            )
            self.con.execute("DELETE FROM friend_edges WHERE friend NOT IN (SELECT steamid FROM profiles)")
            self._refresh_active()

    def _ensure_profile(self, steamid: str, role: str) -> None:
        now = self.clock()
        old = self.con.execute("SELECT role, active FROM profiles WHERE steamid = ?", (steamid,)).fetchone()
        self.con.execute(
            """INSERT INTO profiles (steamid, role, added_at) VALUES (?, ?, ?)
               ON CONFLICT DO UPDATE SET active = 1,
                 role = CASE WHEN excluded.role = 'target' THEN 'target' ELSE role END""",
            (steamid, role, now),
        )
        if old and old["active"] and (role == "friend" or old["role"] == "target"):
            return
        for kind in ("library", "friends", "bans"):
            # 目标立即采集；好友按 ID 打散到一个周期内，避免同时到期
            due = now if role == "target" else now + zlib.crc32(f"{kind}{steamid}".encode()) % int(self.cfg.friend_library)
            self.con.execute(
                """INSERT INTO jobs (steamid, kind, due_at) VALUES (?, ?, ?)
                   ON CONFLICT DO UPDATE SET due_at = MIN(due_at, excluded.due_at), failures = 0""",
                (steamid, kind, due),
            )

    def _refresh_active(self) -> None:
        """不再是任何目标好友的人停止采集，但保留历史。"""
        self.con.execute(
            """UPDATE profiles SET active = (role = 'target' OR EXISTS (
                 SELECT 1 FROM friend_edges e JOIN profiles t ON t.steamid = e.steamid
                 WHERE t.role = 'target' AND e.friend = profiles.steamid AND e.removed_at IS NULL))"""
        )
        self.con.execute("UPDATE presence_spans SET is_open = 0 WHERE is_open AND steamid IN "
                         "(SELECT steamid FROM profiles WHERE NOT active)")

    def _event(self, steamid: str, kind: str, **data: Any) -> None:
        self.con.execute(
            "INSERT INTO events (steamid, kind, at, data) VALUES (?, ?, ?, ?)",
            (steamid, kind, self.clock(), json.dumps(data, ensure_ascii=False)),
        )

    # ---- 状态 ------------------------------------------------------------
    async def poll_presence(self) -> None:
        ids = [r[0] for r in self.con.execute("SELECT steamid FROM profiles WHERE active")]
        if not ids:
            return
        players = await self.client.summaries(ids)
        with transaction(self.con):
            for steamid in ids:
                if steamid in players:
                    self._record_presence(steamid, players[steamid])

    def _record_presence(self, steamid: str, p: dict[str, Any]) -> None:
        now = self.clock()
        old = self.con.execute("SELECT * FROM profiles WHERE steamid = ?", (steamid,)).fetchone()
        if old is None:  # 请求期间被删除
            return
        name, avatar = p.get("personaname"), p.get("avatarfull")
        visibility = int(p.get("communityvisibilitystate", 1))
        for field, new in (("name", name), ("avatar", avatar), ("visibility", visibility)):
            if old[field] is not None and old[field] != new:
                self._event(steamid, "profile", field=field, old=old[field], new=new)
        state = int(p.get("personastate", 0))
        self.con.execute(
            """UPDATE profiles SET name = ?, avatar = ?, visibility = ?,
                 last_seen_active = CASE WHEN ? THEN ? ELSE last_seen_active END WHERE steamid = ?""",
            (name, avatar, visibility, state != 0, now, steamid),
        )
        span = self.con.execute("SELECT * FROM presence_spans WHERE steamid = ? AND is_open", (steamid,)).fetchone()
        if visibility != 3:  # 未公开的资料永远显示离线，不能采信
            if span:
                self.con.execute("UPDATE presence_spans SET is_open = 0 WHERE id = ?", (span["id"],))
            return
        key = (state, p.get("gameid"), p.get("gameextrainfo"), p.get("lobbysteamid"), p.get("gameserversteamid") or p.get("gameserverip"))
        continuous = span and now - span["ended_at"] <= max(180, 2.5 * self.cfg.presence_interval)
        old_key = tuple(span[k] for k in ("state", "game_id", "game_name", "lobby", "server")) if span else None
        if continuous and old_key == key:
            self.con.execute("UPDATE presence_spans SET ended_at = ? WHERE id = ?", (now, span["id"]))
            return
        if span:
            end = now if continuous else span["ended_at"]
            self.con.execute("UPDATE presence_spans SET is_open = 0, ended_at = ? WHERE id = ?", (end, span["id"]))
        self.con.execute(
            """INSERT INTO presence_spans (steamid, state, game_id, game_name, lobby, server, started_at, ended_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (steamid, *key, now, now),
        )
        if continuous:
            if old_key[1] != key[1]:
                self._event(steamid, "game", old=old_key[2], new=key[2], old_id=old_key[1], new_id=key[1])
            if (old_key[0] == 0) != (state == 0):
                self._event(steamid, "online" if state else "offline")

    # ---- 深度任务 --------------------------------------------------------
    def _interval(self, kind: str, profile: sqlite3.Row, calls: int) -> float:
        c = self.cfg
        if profile["role"] == "target":
            return {"library": c.target_library, "friends": c.target_friends, "bans": c.target_bans}[kind]
        value = {"library": c.friend_library, "friends": c.friend_friends, "bans": c.friend_bans}[kind]
        if kind == "library" and self.clock() - (profile["last_seen_active"] or profile["added_at"]) > c.idle_after:
            value = c.idle_library
        return value * 4 if calls >= c.soft_limit else value

    async def run_due_jobs(self, limit: int = 50) -> int:
        """跑到期任务，返回处理数量。限流时整体暂停，单个任务失败则指数退避。"""
        calls = self.calls_today()
        if calls >= self.cfg.hard_limit or self.clock() < self.paused_until:
            return 0
        rows = self.con.execute(
            """SELECT j.kind, j.failures, p.* FROM jobs j JOIN profiles p USING (steamid)
               WHERE j.due_at <= ? AND p.active ORDER BY p.role = 'target' DESC, j.due_at LIMIT ?""",
            (self.clock(), limit),
        ).fetchall()
        done = 0
        bans = [r for r in rows if r["kind"] == "bans"]
        batches = [("bans", bans)] if bans else []
        batches += [(r["kind"], [r]) for r in rows if r["kind"] != "bans"]
        for kind, group in batches:
            try:
                if kind == "bans":
                    await self._bans([r["steamid"] for r in group])
                elif kind == "library":
                    await self._library(group[0])
                else:
                    await self._friends(group[0])
            except RateLimited as exc:
                self.paused_until = self.clock() + max(60.0, exc.retry_after)
                log.warning("%s，暂停 %.0f 秒", exc, max(60.0, exc.retry_after))
                break
            except InvalidKey:
                raise
            except SteamError as exc:
                log.warning("%s", exc)
                for r in group:
                    self._reschedule(r, min(3600, 60 * 2 ** r["failures"]), r["failures"] + 1)
            else:
                for r in group:
                    self._reschedule(r, self._interval(kind, r, calls), 0)
            done += len(group)
        return done

    def _reschedule(self, row: sqlite3.Row, delay: float, failures: int) -> None:
        self.con.execute(
            "UPDATE jobs SET due_at = ?, failures = ? WHERE steamid = ? AND kind = ?",
            (self.clock() + delay, failures, row["steamid"], row["kind"]),
        )

    def _exists(self, steamid: str) -> bool:
        return self.con.execute("SELECT 1 FROM profiles WHERE steamid = ?", (steamid,)).fetchone() is not None

    async def _library(self, profile: sqlite3.Row) -> None:
        steamid = profile["steamid"]
        games = await self.client.owned_games(steamid)
        now = self.clock()
        with transaction(self.con):
            if not self._exists(steamid):
                return
            # 每个游戏的最新一条时长
            known = {
                r["appid"]: r
                for r in self.con.execute(
                    "SELECT appid, minutes, last_played, MAX(at) AS at FROM playtime_log WHERE steamid = ? GROUP BY appid", (steamid,)
                )
            }
            hidden_total = bool(games) and not any(g.get("playtime_forever") for g in games) and any(
                r["minutes"] for r in known.values()
            )
            public = games is not None and not hidden_total
            if profile["playtime_public"] is not None and bool(profile["playtime_public"]) != public:
                self._event(steamid, "privacy", item="playtime", public=public)
            self.con.execute("UPDATE profiles SET playtime_public = ? WHERE steamid = ?", (public, steamid))
            if not public:
                return  # 不记为有效检查，也不把时长归零
            last_check = self.con.execute("SELECT MAX(at) FROM library_checks WHERE steamid = ?", (steamid,)).fetchone()[0]
            for g in games:
                appid, minutes = int(g["appid"]), int(g.get("playtime_forever", 0))
                played = int(g.get("rtime_last_played", 0)) or None
                if g.get("name"):
                    self.con.execute(
                        "INSERT INTO games VALUES (?, ?) ON CONFLICT DO UPDATE SET name = excluded.name WHERE name <> excluded.name",
                        (appid, g["name"]),
                    )
                prev = known.get(appid)
                if prev is None and not minutes:
                    continue
                if prev is None and last_check and minutes * 60 <= now - last_check + SYNC_LAG:
                    # 新出现且时长合理：从 0 起算；时长过大的多半是刚取消隐藏，只作基线
                    self._playtime(steamid, appid, last_check, 0, None)
                if prev is None or prev["minutes"] != minutes or prev["last_played"] != played:
                    self._playtime(steamid, appid, now, minutes, played)
                if prev is not None and minutes > prev["minutes"]:
                    self.con.execute("UPDATE profiles SET last_seen_active = ? WHERE steamid = ?", (now, steamid))
            self.con.execute("INSERT OR IGNORE INTO library_checks VALUES (?, ?)", (steamid, now))

    def _playtime(self, steamid: str, appid: int, at: float, minutes: int, last_played: int | None) -> None:
        self.con.execute("INSERT OR REPLACE INTO playtime_log VALUES (?, ?, ?, ?, ?)", (steamid, appid, at, minutes, last_played))

    async def _friends(self, profile: sqlite3.Row) -> None:
        steamid, is_target = profile["steamid"], profile["role"] == "target"
        friends = await self.client.friends(steamid)
        now = self.clock()
        with transaction(self.con):
            if not self._exists(steamid):
                return
            public = friends is not None
            if profile["friends_public"] is not None and bool(profile["friends_public"]) != public:
                self._event(steamid, "privacy", item="friends", public=public)
            self.con.execute("UPDATE profiles SET friends_public = ? WHERE steamid = ?", (public, steamid))
            if friends is None:
                return
            if not is_target:  # 只保留监控名单内部的连线，不收集好友的好友
                watched = {r[0] for r in self.con.execute("SELECT steamid FROM profiles")}
                friends = {k: v for k, v in friends.items() if k in watched}
            edges = {r["friend"]: r for r in self.con.execute("SELECT * FROM friend_edges WHERE steamid = ?", (steamid,))}
            first_time = profile["friends_public"] is None or not edges
            for friend, since in friends.items():
                edge = edges.get(friend)
                if is_target:
                    self._ensure_profile(friend, "friend")
                    if (edge is None and not first_time) or (edge and edge["removed_at"]):
                        self._event(steamid, "friend_added", friend=friend, since=since)
                self.con.execute(
                    """INSERT INTO friend_edges (steamid, friend, since, first_seen) VALUES (?, ?, ?, ?)
                       ON CONFLICT DO UPDATE SET since = excluded.since, misses = 0, removed_at = NULL
                       WHERE misses OR removed_at IS NOT NULL OR since IS NOT excluded.since""",
                    (steamid, friend, since, now),
                )
            for friend, edge in edges.items():
                if friend in friends or edge["removed_at"]:
                    continue
                gone = edge["misses"] >= 1  # 连续两次成功读取都不在，才算删除
                self.con.execute(
                    "UPDATE friend_edges SET misses = misses + 1, removed_at = ? WHERE steamid = ? AND friend = ?",
                    (now if gone else None, steamid, friend),
                )
                if gone and is_target:
                    self._event(steamid, "friend_removed", friend=friend, since=edge["since"])
            if is_target:
                self._refresh_active()

    async def _bans(self, ids: list[str]) -> None:
        result = await self.client.bans(ids)
        with transaction(self.con):
            for steamid, raw in result.items():
                row = self.con.execute("SELECT bans FROM profiles WHERE steamid = ?", (steamid,)).fetchone()
                if row is None:
                    continue
                new = {k: raw.get(k) for k in BAN_FIELDS}
                old = json.loads(row["bans"]) if row["bans"] else None
                if old != new:
                    self.con.execute("UPDATE profiles SET bans = ? WHERE steamid = ?", (json.dumps(new), steamid))
                    if old is not None:
                        self._event(steamid, "bans", old=old, new=new)

    # ---- 常驻 ------------------------------------------------------------
    async def run(self) -> None:
        """状态和深度任务分开跑，慢任务不会拖住每分钟的状态采样。"""
        async with asyncio.TaskGroup() as tg:
            tg.create_task(self._presence_loop())
            tg.create_task(self._job_loop())

    async def _presence_loop(self) -> None:
        while True:
            started = time.monotonic()
            try:
                if self.clock() >= self.paused_until:
                    await self.poll_presence()
            except RateLimited as exc:
                self.paused_until = self.clock() + max(60.0, exc.retry_after)
            except InvalidKey:
                raise
            except SteamError as exc:
                log.warning("%s", exc)
            await asyncio.sleep(max(1.0, self.cfg.presence_interval - (time.monotonic() - started)))

    async def _job_loop(self) -> None:
        while True:
            await self.run_due_jobs(limit=20)
            await asyncio.sleep(3)
