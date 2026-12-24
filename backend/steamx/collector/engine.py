"""采集引擎：状态轮询 + 持久化的到期任务队列。

原则：请求失败、资料未公开、程序没在运行，都是“未知”，绝不记成离线或删除。
任务到期时间存在数据库里，重启后接着跑，也便于用虚拟时钟测试。
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sqlite3
import time
import zlib
from collections import deque
from collections.abc import Callable
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from ..analysis.store import hidden_play
from ..config import Settings
from ..db import transaction
from ..steam.api import BATCH, InvalidKey, RateLimited, SteamClient, SteamError
from ..steam.community import CommunityBlocked, CommunityClient, CommunityError, Item, Page

log = logging.getLogger(__name__)
LIBRARY_WINDOW = 4 * 3600  # Steam 对读取游戏库的限制按 4 小时恢复
SYNC_LAG = 2 * 3600  # Steam 上报时长可能延迟
FRIEND_JOBS = ("library", "friends", "bans")
API_JOBS = (*FRIEND_JOBS, "achievements", "badges", "groups", "screenshots", "artworks", "guides", "cs2", "wishlist", "look")
COMMUNITY_JOBS = ("details", "comments", "reviews", "group_names", "aliases")
# 好友的这些内容打开页面才读，按标签页分组
VIEWS = {
    "profile": ("badges", "cs2", "details", "aliases"),
    "achievements": ("achievements",),
    "items": ("groups", "wishlist", "look", "screenshots", "artworks", "guides", "comments", "reviews", "group_names"),
}
VIEW_TTL = 1800
QUIET: ContextVar[bool] = ContextVar("quiet", default=False)  # 打开页面时读到的变化不知道何时发生，不写动态
BAN_FIELDS = ("CommunityBanned", "VACBanned", "NumberOfVACBans", "NumberOfGameBans", "EconomyBan")

# CS2 战绩里要看增量的累计值：Steam 的字段名 → 动态里的名字
CS2_COUNTERS = {
    "total_kills": "kills", "total_deaths": "deaths", "total_kills_headshot": "headshots", "total_mvps": "mvps", "total_damage_done": "damage",
    "total_rounds_played": "rounds", "total_wins": "round_wins", "total_matches_played": "matches", "total_matches_won": "match_wins",
}
ACH_PRIVATE = -1  # achievement_checks.total：这款游戏的成就未公开


class Collector:
    def __init__(
        self, con: sqlite3.Connection, client: SteamClient, settings: Settings, clock: Callable[[], float] = time.time,
        community: CommunityClient | None = None,
    ) -> None:
        self.con, self.client, self.cfg, self.clock = con, client, settings, clock
        self.community = community
        self.paused_until = 0.0
        self.limited: dict[str, tuple[float, int]] = {}  # 单项被限流：任务 → (恢复时间, 连续次数)
        # 存库：重启后也要接着算次数
        self.library_calls = deque(r[0] for r in con.execute(
            "SELECT at FROM library_calls WHERE at > ? ORDER BY at", (clock() - LIBRARY_WINDOW,)))
        cap = con.execute("SELECT cap, at FROM budgets WHERE name = 'library'").fetchone()
        self.library_cap, self.cap_at = (min(cap[0], settings.library_budget), cap[1]) if cap else (settings.library_budget, clock())
        self.recovered = 0.0  # 游戏库上次解除限流的时间：从这里数到下次被拒，就是 Steam 这一轮给的次数
        self.refused: dict[str, tuple[float, int]] = {}  # Steam 只拒绝读这个人的游戏库：账号 → (再试时间, 连续次数)
        self.refusing: set[str] = set()  # 上次读成功之后，接连被拒的人
        self.full_at: dict[str, float] = {}  # 目标上次读完整游戏库的时间
        self.exact: set[str] = set()  # Steam 给了启动时间的账号（Key 自己的号）：完整游戏库读得勤一些
        self.recent: dict[str, list[int]] = {}  # 目标最近玩的几款游戏：显示离线时不等时长上涨就查成就
        self.unpolled: list[str] = []  # 上一轮状态被限流时没读到的人
        self.presence_limited = 0  # 状态连续被限流的次数
        # 存库：重启后也要等满，不能马上再去碰限制
        paused = con.execute("SELECT until FROM pauses WHERE source = 'community'").fetchone()
        self.community_paused_until = paused[0] if paused else 0.0
        self.last_poll: float | None = None
        self.error: str | None = None
        self.wake = asyncio.Event()  # 名单或 Key 有变化时立即采样，不等下一分钟
        if community:
            community.on_call = self._count_call
        client.on_call = self._count_call

    # ---- 额度 ------------------------------------------------------------
    def _day(self) -> str:
        return datetime.fromtimestamp(self.clock(), UTC).strftime("%Y-%m-%d")

    def _count_call(self, method: str) -> None:
        self.con.execute(
            "INSERT INTO api_usage VALUES (?, ?, 1) ON CONFLICT DO UPDATE SET calls = calls + 1", (self._day(), method)
        )

    def calls_today(self) -> int:
        return self.con.execute("SELECT COALESCE(SUM(calls), 0) FROM api_usage WHERE method <> 'community' AND day = ?", (self._day(),)).fetchone()[0]

    # ---- 名单 ------------------------------------------------------------
    def add_target(self, steamid: str) -> None:
        with transaction(self.con):
            self._ensure_profile(steamid, "target")
            self._backfill(steamid)

    def _backfill(self, steamid: str) -> None:
        """好友升为目标：打开页面时已读到的旧内容按真实时间补进动态。"""
        if not self.con.execute("DELETE FROM views WHERE steamid = ?", (steamid,)).rowcount:
            return
        have = {(r["kind"], d.get("item") or (d.get("appid"), d.get("name"))) for r in self.con.execute(
            "SELECT kind, data FROM events WHERE steamid = ?", (steamid,)) if (d := json.loads(r["data"])) is not None}
        for a in self.con.execute("SELECT * FROM achievements WHERE steamid = ? AND unlocked_at > 0", (steamid,)).fetchall():
            if ("achievement", (a["appid"], a["name"])) not in have:
                self._event(steamid, "achievement", when=a["unlocked_at"], appid=a["appid"], name=a["name"],
                            description=a["description"], unlocked_at=a["unlocked_at"], past=True)
        for i in self.con.execute("SELECT * FROM items WHERE steamid = ? AND at > 0 AND removed_at IS NULL", (steamid,)).fetchall():
            if (f"{i['kind']}_added", i["item_id"]) not in have:
                self._event(steamid, f"{i['kind']}_added", when=i["at"], item=i["item_id"], past=True, **json.loads(i["data"]))

    # ---- 打开好友页面时才读的内容 ----------------------------------------
    def view(self, steamid: str, section: str) -> bool:
        """排一次性任务，返回是否还在读。半小时内读过的不再读；目标本来就在持续采集。"""
        now = self.clock()
        p = self.con.execute("SELECT role, active, visibility FROM profiles WHERE steamid = ?", (steamid,)).fetchone()
        if p is None or p["role"] == "target" or not p["active"] or p["visibility"] != 3 or not self.client.has_key:
            return False
        kinds = [k for k in VIEWS[section] if k in API_JOBS or (self.community and now >= self.community_paused_until)]
        if self.calls_today() < self.cfg.soft_limit:
            for kind in kinds:
                if kind != "group_names":  # 读到群组后再排
                    self._queue_view(steamid, kind)
        waiting = {r[0] for r in self.con.execute("SELECT kind FROM jobs WHERE steamid = ?", (steamid,))}
        return bool(waiting & set(kinds))

    def _queue_view(self, steamid: str, kind: str) -> None:
        now = self.clock()
        if not self.con.execute("SELECT 1 FROM views WHERE steamid = ? AND kind = ? AND at > ?", (steamid, kind, now - VIEW_TTL)).fetchone():
            self.con.execute("INSERT OR IGNORE INTO jobs (steamid, kind, due_at) VALUES (?, ?, ?)", (steamid, kind, now))

    def _once(self, steamid: str, kind: str) -> bool:
        """好友的一次性任务。重新查身份：读的过程中可能刚被设为目标。"""
        return kind not in FRIEND_JOBS and self.con.execute(
            "SELECT 1 FROM profiles WHERE steamid = ? AND role = 'friend'", (steamid,)).fetchone() is not None

    def _finish(self, row: sqlite3.Row, calls: int) -> None:
        steamid, kind = row["steamid"], row["kind"]
        if not self._once(steamid, kind):
            fresh = self.con.execute("SELECT * FROM profiles WHERE steamid = ?", (steamid,)).fetchone()
            if fresh is not None:
                self._reschedule(row, self._interval(kind, fresh, calls), 0)
        elif (kind == "achievements" and self._achievements_due(steamid, 1)) or (kind == "group_names" and self._unnamed(steamid)):
            self._reschedule(row, 0, 0)  # 一次读不完，排到后面接着读
        else:
            self._drop(steamid, kind)
            if kind == "groups" and self.community and self._unnamed(steamid):
                self._queue_view(steamid, "group_names")

    def _failed(self, row: sqlite3.Row, delay: float) -> None:
        if row["failures"] >= 2 and self._once(row["steamid"], row["kind"]):
            self._drop(row["steamid"], row["kind"])
        else:
            self._reschedule(row, delay, row["failures"] + 1)

    def _drop(self, steamid: str, kind: str) -> None:
        self.con.execute("DELETE FROM jobs WHERE steamid = ? AND kind = ?", (steamid, kind))
        self.con.execute("INSERT OR REPLACE INTO views VALUES (?, ?, ?)", (steamid, kind, self.clock()))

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
            self.con.execute(
                f"DELETE FROM jobs WHERE steamid = ? AND kind NOT IN ({','.join('?' * len(FRIEND_JOBS))})", (steamid, *FRIEND_JOBS)
            )
            self.con.execute("DELETE FROM item_syncs WHERE steamid = ? AND kind = 'friend'", (steamid,))
            self.con.execute("DELETE FROM events WHERE steamid = ? AND kind IN ('friend_added', 'friend_removed')", (steamid,))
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
        self.wake.set()
        for kind in (*API_JOBS, *COMMUNITY_JOBS) if role == "target" else FRIEND_JOBS:
            # 目标立即采集；好友按 ID 打散到一个周期内，避免同时到期
            due = now if role == "target" else now + zlib.crc32(f"{kind}{steamid}".encode()) % int(self.cfg.friend_library)
            self.con.execute(
                """INSERT INTO jobs (steamid, kind, due_at) VALUES (?, ?, ?)
                   ON CONFLICT DO UPDATE SET due_at = MIN(due_at, excluded.due_at), failures = 0""",
                (steamid, kind, due),
            )

    def ensure_jobs(self) -> None:
        """升级后给已有目标补上新增的任务。"""
        for kind in (*API_JOBS, *COMMUNITY_JOBS):
            self.con.execute(
                "INSERT OR IGNORE INTO jobs (steamid, kind, due_at) SELECT steamid, ?, ? FROM profiles WHERE role = 'target'",
                (kind, self.clock()),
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

    def _event(self, steamid: str, kind: str, *, when: float | None = None, **data: Any) -> None:
        """when：Steam 给出的真实时间；没有就用发现的时间。"""
        if QUIET.get():
            return
        self.con.execute(
            "INSERT INTO events (steamid, kind, at, data) VALUES (?, ?, ?, ?)",
            (steamid, kind, when or self.clock(), json.dumps(data, ensure_ascii=False)),
        )

    # ---- 状态 ------------------------------------------------------------
    async def poll_presence(self) -> None:
        """一次 100 人，读到一批记一批；中途被限流时，下次先补没读到的。"""
        ids = [r[0] for r in self.con.execute("SELECT steamid FROM profiles WHERE active ORDER BY role = 'target' DESC")]
        missed = set(self.unpolled)
        ids = [i for i in ids if i in missed] or ids
        for n in range(0, len(ids), BATCH):
            self.unpolled = ids[n:]
            players = await self.client.summaries(ids[n:n + BATCH])
            with transaction(self.con):
                for steamid, player in players.items():
                    self._record_presence(steamid, player)
        self.unpolled, self.presence_limited = [], 0
        if ids:
            self.last_poll, self.error = self.clock(), None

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
            if kind == "friends" and self.con.execute(
                """SELECT 1 FROM friend_edges JOIN profiles p USING (steamid)
                   WHERE steamid = ? AND p.friends_public AND misses AND removed_at IS NULL LIMIT 1""", (profile["steamid"],)).fetchone():
                return 60  # 有人刚从列表里消失，尽快复查确认
            if kind == "library" and profile["playtime_public"] == 0:
                return c.target_library_full  # 时长未公开：只等对方公开
            return getattr(c, "target_details" if kind == "group_names" else f"target_{kind}")
        value = {"library": c.friend_library, "friends": c.friend_friends, "bans": c.friend_bans}[kind]
        if kind == "library":
            if profile["playtime_public"] == 0:
                value = c.private_library
            elif self.clock() - (profile["last_seen_active"] or profile["added_at"]) > c.idle_after:
                value = c.idle_library
            value *= self._library_stretch()
        return value * 4 if calls >= c.soft_limit else value

    def _library_stretch(self) -> float:
        """好友多到按正常频率会超出 Steam 的限制时，间隔放长到几倍。"""
        c, now = self.cfg, self.clock()
        private, idle, total = self.con.execute(
            """SELECT COALESCE(SUM(playtime_public IS 0), 0),
                 COALESCE(SUM(playtime_public IS NOT 0 AND COALESCE(last_seen_active, added_at) < ?), 0), COUNT(*)
               FROM profiles WHERE active AND role = 'friend'""", (now - c.idle_after,)).fetchone()
        wanted = private / c.private_library + idle / c.idle_library + (total - private - idle) / c.friend_library
        targets = sum(LIBRARY_WINDOW / self._full_every(r) for r in self.con.execute(
            "SELECT steamid, playtime_public FROM profiles WHERE role = 'target'").fetchall())
        room = max(self.library_cap * 0.2, self.library_cap * 0.9 - targets)
        return max(1.0, wanted * LIBRARY_WINDOW / room)

    def _busy(self, name: str) -> bool:
        return self.limited.get(name, (0, 0))[0] > self.clock()

    def _full_every(self, profile: sqlite3.Row) -> float:
        """目标多久读一次完整游戏库；其余时候只读最近玩过的游戏。"""
        if profile["playtime_public"] != 0 and (profile["steamid"] in self.exact or self._busy("recent")):
            return self.cfg.target_library_often
        return self.cfg.target_library_full

    def _set_cap(self, cap: int) -> None:
        self.library_cap, self.cap_at = cap, self.clock()
        self.con.execute("INSERT OR REPLACE INTO budgets VALUES ('library', ?, ?)", (cap, self.cap_at))

    def _refuse(self, steamid: str, exc: RateLimited) -> bool:
        """Steam 有时只拒绝读某一个账号的游戏库，别人照常。接连三个不同的人被拒，才算整个接口被限流（返回 True）。"""
        self.refusing.add(steamid)
        if len(self.refusing) >= 3:
            self.refusing.clear()
            return True
        streak = self.refused.get(steamid, (0, 0))[1]
        wait = max(exc.retry_after, min(1800.0, 300.0 * 2**streak))
        self.refused[steamid] = (self.clock() + wait, streak + 1)
        log.warning("%s，只是尾号 %s 这一个账号，%.0f 秒后再读", exc, steamid[-4:], wait)
        return False

    def _limit(self, kind: str, exc: RateLimited) -> None:
        streak = self.limited.get(kind, (0, 0))[1]
        wait = max(exc.retry_after, min(900.0, 60.0 * 2**streak))
        self.limited[kind] = (self.clock() + wait, streak + 1)
        log.warning("%s，这一项暂停 %.0f 秒", exc, wait)
        if kind == "library" and not streak:
            # Steam 给的上限不固定：这一轮读了多少次才被拒，就按它留出余量
            since = max(self.recovered, self.clock() - LIBRARY_WINDOW)
            used = sum(at >= since for at in self.library_calls) - 1
            if used >= self.cfg.library_floor:
                self._set_cap(max(self.cfg.library_floor, min(self.library_cap, int(used * 0.8))))
                log.warning("游戏库读了 %d 次后被拒绝，上限调到每 4 小时 %d 次", used, self.library_cap)

    async def run_due_jobs(self, limit: int = 50) -> int:
        """跑到期任务，返回处理数量。某一项被限流只停这一项，两项都被限流才整体暂停；单个任务失败则指数退避。"""
        calls = self.calls_today()
        if calls >= self.cfg.hard_limit or self.clock() < self.paused_until:
            return 0
        now = self.clock()
        while self.library_calls and self.library_calls[0] <= now - LIBRARY_WINDOW:
            self.library_calls.popleft()
        self.con.execute("DELETE FROM library_calls WHERE at <= ?", (now - LIBRARY_WINDOW,))
        if self.library_cap < self.cfg.library_budget and now - self.cap_at >= LIBRARY_WINDOW and "library" not in self.limited:
            self._set_cap(min(self.cfg.library_budget, self.library_cap + max(1, self.library_cap // 20)))  # 一直没被拒，慢慢调回去
        owned, recent = not self._busy("library"), not self._busy("recent")
        kinds = [k for k in API_JOBS if k == "library" or not self._busy(k)]
        rows = self.con.execute(
            f"""SELECT j.kind, j.failures, p.* FROM jobs j JOIN profiles p USING (steamid)
               WHERE j.due_at <= ? AND p.active AND j.kind IN ({','.join('?' * len(kinds))})
                 AND (j.kind <> 'library' OR CASE WHEN p.role = 'target' THEN ? ELSE ? END)
               ORDER BY p.role = 'target' DESC, j.due_at LIMIT ?""",
            (now, *kinds, owned or recent, owned and len(self.library_calls) < self.library_cap, limit),
        ).fetchall()
        done = 0
        bans = [r for r in rows if r["kind"] == "bans"]
        batches = [("bans", bans)] if bans else []
        batches += [(r["kind"], [r]) for r in rows if r["kind"] != "bans"]
        for kind, group in batches:
            if self._busy(kind) and (kind != "library" or group[0]["role"] != "target" or self._busy("recent")):
                continue
            quiet = QUIET.set(self._once(group[0]["steamid"], kind))
            try:
                if kind == "bans":
                    await self._bans([r["steamid"] for r in group])
                else:
                    await getattr(self, f"_{kind}")(group[0])
                if kind != "library":  # 游戏库有两个接口，各自记
                    self.limited.pop(kind, None)
            except RateLimited as exc:
                self._limit(kind, exc)
                for r in group:  # 排到后面：下次先试别人，免得一个一直被拒的账号卡住所有人
                    self._failed(r, min(3600, 60 * 2 ** r["failures"]))
                if sum(until > self.clock() for until, _ in self.limited.values()) > 1:
                    self.paused_until = self.clock() + max(60.0, exc.retry_after)
                    break
                continue
            except InvalidKey:
                raise
            except SteamError as exc:
                log.warning("%s", exc)
                for r in group:
                    self._failed(r, min(3600, 60 * 2 ** r["failures"]))
            else:
                for r in group:
                    self._finish(r, calls)
            finally:
                QUIET.reset(quiet)
            done += len(group)
        return done

    def _reschedule(self, row: sqlite3.Row, delay: float, failures: int) -> None:
        self.con.execute(
            "UPDATE jobs SET due_at = ?, failures = ? WHERE steamid = ? AND kind = ?",
            (self.clock() + delay, failures, row["steamid"], row["kind"]),
        )

    def _exists(self, steamid: str) -> bool:
        return self.con.execute("SELECT 1 FROM profiles WHERE steamid = ?", (steamid,)).fetchone() is not None

    async def _recent(self, steamid: str) -> list[dict[str, Any]] | None:
        """两周内玩过的游戏；这一项被限流时返回 None，不连累游戏库。"""
        try:
            games = await self.client.recent_games(steamid)
        except RateLimited as exc:
            self._limit("recent", exc)
            return None
        self.limited.pop("recent", None)
        return games

    def _seen_playing(self, steamid: str, owned: set[int], least: float = 0, before: float | None = None) -> list[int]:
        """看到对方玩过的、在他库里的游戏，最近玩的在前。least：在 before 之前至少玩了这么久。"""
        rows = self.con.execute(
            """SELECT game_id FROM presence_spans WHERE steamid = ?1 AND game_id IS NOT NULL AND started_at < ?2
               GROUP BY game_id HAVING SUM(MIN(ended_at, ?2) - started_at) >= ?3 ORDER BY MAX(ended_at) DESC""",
            (steamid, self.clock() if before is None else before, least)).fetchall()
        return [int(r[0]) for r in rows if str(r[0]).isdigit() and int(r[0]) in owned]

    async def _library(self, profile: sqlite3.Row) -> None:
        """时长。目标平时只读“最近玩过”：涨了的游戏一定在里面，也不占游戏库的读取次数；隔一阵再读一次完整游戏库。"""
        steamid, target = profile["steamid"], profile["role"] == "target"
        light = target and profile["playtime_public"] != 0 and not self._busy("recent")
        full = not self._busy("library") and self.refused.get(steamid, (0, 0))[0] <= self.clock() and not (
            light and self.clock() - self.full_at.get(steamid, 0) < self._full_every(profile))
        games = recent = None
        if full:
            self.library_calls.append(self.clock())
            self.con.execute("INSERT INTO library_calls VALUES (?)", (self.clock(),))
            try:
                games = await self.client.owned_games(steamid)
            except RateLimited as exc:
                if self._refuse(steamid, exc):
                    raise
                full = False
            else:
                self.refused.pop(steamid, None)
                self.refusing.clear()
                if self.limited.pop("library", None):
                    self.recovered = self.clock()
                self.full_at[steamid] = self.clock()
                if games and target and not self._busy("recent"):
                    recent = await self._recent(steamid)
        if not full and light:
            recent = await self._recent(steamid)
        if not full and recent is None:
            return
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
            if full:
                owned = {int(g["appid"]) for g in games or []}
                history = any(r["minutes"] for r in known.values())
                # 游戏都在、时长全是 0：以前读到过时长，或者明明看到他玩过，就是对方隐藏了时长
                hidden_total = bool(games) and not any(g.get("playtime_forever") for g in games) and (
                    history or bool(self._seen_playing(steamid, owned, 900, now - SYNC_LAG)))
                public = games is not None and not hidden_total
                changed = profile["playtime_public"] is not None and bool(profile["playtime_public"]) != public
                if changed and (public or history or games is None):  # 从没读到过时长的只是纠正，不算对方改了设置
                    self._event(steamid, "privacy", item="playtime", public=public)
                self.con.execute("UPDATE profiles SET playtime_public = ? WHERE steamid = ?", (public, steamid))
                if not public:
                    if games and target:  # 游戏列表还看得到：入库照记，成就照查
                        self._sync_library(steamid, sorted(owned))
                        self.recent[steamid] = self._seen_playing(steamid, owned)[:3]
                    return  # 不记为有效检查，也不把时长归零
                if any(g.get("rtime_last_played") for g in games):
                    self.exact.add(steamid)
                rows = [*games, *(g for g in recent or [] if int(g["appid"]) not in owned)]  # 后面是家庭共享等不在自己库里的
            else:
                owned = {int(r[0]) for r in self.con.execute(
                    "SELECT item_id FROM items WHERE steamid = ? AND kind = 'game' AND removed_at IS NULL", (steamid,))}
                rows = recent
            last_check = self.con.execute("SELECT MAX(at) FROM library_checks WHERE steamid = ?", (steamid,)).fetchone()[0]
            grew = False
            shared_check = self.con.execute("SELECT at FROM item_syncs WHERE steamid = ? AND kind = 'shared'", (steamid,)).fetchone()
            for g in rows:
                appid, minutes = int(g["appid"]), int(g.get("playtime_forever", 0))
                played = int(g.get("rtime_last_played", 0)) or None
                if g.get("name"):
                    self.con.execute(
                        """INSERT INTO games (appid, name, icon) VALUES (?, ?, ?) ON CONFLICT DO UPDATE
                           SET name = excluded.name, icon = excluded.icon WHERE name <> excluded.name OR icon IS NOT excluded.icon""",
                        (appid, g["name"], g.get("img_icon_url") or None),
                    )
                prev = known.get(appid)
                if prev is None and not minutes:
                    continue
                seen = last_check if appid in owned else shared_check and shared_check[0]
                if prev is None and seen and minutes * 60 <= now - seen + SYNC_LAG:
                    # 新出现且时长合理：从 0 起算；时长过大的多半是刚取消隐藏，只作基线
                    self._playtime(steamid, appid, seen, 0, None)
                if prev is None or prev["minutes"] != minutes or (full and prev["last_played"] != played):  # “最近玩过”不带启动时间
                    self._playtime(steamid, appid, now, minutes, played)
                if prev is not None and minutes > prev["minutes"]:
                    grew = True
            if target and games:
                self._sync_library(steamid, sorted(owned))
            if target and recent is not None:
                played = [int(g["appid"]) for g in sorted(recent, key=lambda g: -g.get("playtime_2weeks", 0))]
                grown = [r[0] for r in self.con.execute(
                    "SELECT appid FROM playtime_log WHERE steamid = ? GROUP BY appid ORDER BY MAX(at) DESC", (steamid,)) if r[0] in played]
                self.recent[steamid] = list(dict.fromkeys([*grown[:2], *played]))[:5]
                self.con.execute("INSERT OR REPLACE INTO item_syncs VALUES (?, 'shared', ?)", (steamid, now))
            self.con.execute("INSERT OR IGNORE INTO library_checks VALUES (?, ?)", (steamid, now))
            if grew:
                self.con.execute("UPDATE profiles SET last_seen_active = ? WHERE steamid = ?", (now, steamid))
            if grew or self._open_hidden(steamid):  # 没再涨也要看：到点没涨就是已经退出
                self._record_hidden(steamid)

    def _sync_library(self, steamid: str, appids: list[int]) -> None:
        """入库和消失。一次少掉一大批多半是接口没返回全，不判断消失。"""
        old = {r[0] for r in self.con.execute(
            "SELECT item_id FROM items WHERE steamid = ? AND kind = 'game' AND removed_at IS NULL", (steamid,))}
        lost = len(old - {str(a) for a in appids})
        self._sync_items(steamid, "game", Page([Item(str(a), None, {"appid": a}) for a in appids], lost <= max(5, len(old) // 5)))

    async def _cs2(self, profile: sqlite3.Row) -> None:
        steamid = profile["steamid"]
        played = self.con.execute(
            """SELECT 1 FROM playtime_log WHERE steamid = ?1 AND appid = 730 AND minutes > 0
               UNION ALL SELECT 1 FROM presence_spans WHERE steamid = ?1 AND game_id = '730'
               UNION ALL SELECT 1 FROM items WHERE steamid = ?1 AND kind = 'game' AND item_id = '730' AND removed_at IS NULL AND ?2 = 0
               LIMIT 1""", (steamid, profile["playtime_public"])).fetchone()  # 时长未公开的，库里有或看到玩过就算
        if not played:
            return
        raw = await self.client.cs2_stats(steamid)
        if raw is None or "total_kills" not in raw:
            return
        new, now = {name: raw.get(key, 0) for key, name in CS2_COUNTERS.items()}, self.clock()
        with transaction(self.con):
            if not self._exists(steamid):
                return
            detail = {k: v for k, v in raw.items() if k.startswith(("total_", "last_match_"))}
            self.con.execute("UPDATE profiles SET cs2 = ? WHERE steamid = ?", (json.dumps(detail), steamid))
            prev = self.con.execute("SELECT at, stats FROM cs2_log WHERE steamid = ? ORDER BY at DESC LIMIT 1", (steamid,)).fetchone()
            old = json.loads(prev["stats"]) if prev else None
            if old == new:
                return
            self.con.execute("INSERT OR REPLACE INTO cs2_log VALUES (?, ?, ?)", (steamid, now, json.dumps(new)))
            if old is None or any(new[k] < old.get(k, 0) for k in new):
                return  # 首次读取，或累计值倒退（Steam 重置），只作基线
            gain = {k: new[k] - old.get(k, 0) for k in new}
            last = self.con.execute(
                "SELECT id, at, data FROM events WHERE steamid = ? AND kind = 'cs2' ORDER BY id DESC LIMIT 1", (steamid,)).fetchone()
            if last and now - last["at"] <= 3600:  # 同一阵游玩合成一条
                data = json.loads(last["data"])
                data |= {k: data.get(k, 0) + v for k, v in gain.items()}
                self.con.execute("UPDATE events SET at = ?, data = ? WHERE id = ?", (now, json.dumps(data), last["id"]))
                return
            # 期间没看到在玩：可能是隐身。太久没检查就不判断
            checked = self.con.execute("SELECT MAX(at) FROM library_checks WHERE steamid = ? AND at < ?", (steamid, now)).fetchone()[0] or 0
            seen = self.con.execute(
                "SELECT 1 FROM presence_spans WHERE steamid = ? AND game_id = '730' AND ended_at >= ?", (steamid, now - 6 * 3600)).fetchone()
            self._event(steamid, "cs2", appid=730, unseen=not seen and now - checked < 3600 and profile["added_at"] < now - 6 * 3600, **gain)

    async def _wishlist(self, profile: sqlite3.Row) -> None:
        steamid = profile["steamid"]
        wanted = await self.client.wishlist(steamid)
        if wanted is None:
            return
        have = {r[0] for r in self.con.execute("SELECT appid FROM games")}
        names = await self.client.store_names([a for a in wanted if a not in have])
        with transaction(self.con):
            if not self._exists(steamid):
                return
            self.con.executemany("INSERT OR IGNORE INTO games (appid, name, icon) VALUES (?, ?, ?)", [(a, n, i) for a, (n, i) in names.items()])
            self._sync_items(steamid, "wishlist", Page([Item(str(a), at or None, {"appid": a}) for a, at in wanted.items()], True))

    async def _look(self, profile: sqlite3.Row) -> None:
        steamid = profile["steamid"]
        if profile["visibility"] != 3:
            return
        new = await self.client.look(steamid)
        if new is None:
            return
        with transaction(self.con):
            old = json.loads(profile["look"]) if profile["look"] else None
            if old is not None and self._exists(steamid):
                changes = [{"slot": k, "old": old.get(k), "new": new.get(k)} for k in new.keys() | old.keys() if old.get(k) != new.get(k)]
                if changes:
                    self._event(steamid, "look", changes=sorted(changes, key=lambda c: c["slot"]))
            self.con.execute("UPDATE profiles SET look = ? WHERE steamid = ?", (json.dumps(new, ensure_ascii=False), steamid))

    def _record_hidden(self, steamid: str) -> None:
        """时长在显示离线时增长：写入动态；同一段有了新依据就更新原来那条。"""
        now, used = self.clock(), set()
        for h in hidden_play(self.con, steamid, now - 2 * 86400, now):
            data = {"appid": h.appid, "game": h.game, "start": h.start, "end": h.end, "strong": h.strong, "margin": h.margin, "online": h.online, "open": h.open,
                    "unlock": h.end if h.evidence == {"achievement"} else None}
            for row in self.con.execute(
                "SELECT id, data FROM events WHERE steamid = ? AND kind = 'hidden' ORDER BY id DESC LIMIT 20", (steamid,)
            ).fetchall():
                old = json.loads(row["data"])
                if row["id"] not in used and old["appid"] == h.appid and h.start < old["end"] and h.end > old["start"]:
                    used.add(row["id"])
                    self.con.execute("UPDATE events SET at = ?, data = ? WHERE id = ?", (h.end, json.dumps(data, ensure_ascii=False), row["id"]))
                    break
            else:
                self._event(steamid, "hidden", when=h.end, **data)  # 按游玩时间排，不按发现时间
                used.add(self.con.execute("SELECT last_insert_rowid()").fetchone()[0])
        for i in self._open_hidden(steamid):
            if i not in used:
                self.con.execute("UPDATE events SET data = json_set(data, '$.open', json('false')) WHERE id = ?", (i,))

    def _open_hidden(self, steamid: str) -> list[int]:
        """还写着“可能还在玩”的隐身动态。"""
        return [r[0] for r in self.con.execute(
            "SELECT id FROM events WHERE steamid = ? AND kind = 'hidden' AND json_extract(data, '$.open')", (steamid,))]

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
            # 只看“作为目标时”有没有读全过：好友升为目标时，原有好友不能当成刚加的
            first_time = not self.con.execute("SELECT 1 FROM item_syncs WHERE steamid = ? AND kind = 'friend'", (steamid,)).fetchone()
            for friend, since in friends.items():
                edge = edges.get(friend)
                if is_target:
                    self._ensure_profile(friend, "friend")
                    if first_time:
                        if since:  # 按成为好友的真实时间补进动态
                            self._event(steamid, "friend_added", when=since, friend=friend, since=since, past=True)
                    elif edge is None or edge["removed_at"]:
                        self._event(steamid, "friend_added", when=since, friend=friend, since=since)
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
                self.con.execute("INSERT OR REPLACE INTO item_syncs VALUES (?, 'friend', ?)", (steamid, now))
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

    def _achievements_due(self, steamid: str, limit: int) -> list[sqlite3.Row]:
        offline = self.con.execute("SELECT 1 FROM presence_spans WHERE steamid = ? AND is_open AND state = 0", (steamid,)).fetchone()
        recent = self.recent.get(steamid, []) if offline else []
        return self.con.execute(
            f"""SELECT p.appid, c.total AS checked FROM (
                 SELECT appid, MAX(at) AS at, MAX(played) AS played FROM (
                   SELECT appid, at, last_played AS played FROM playtime_log WHERE steamid = ?1 AND minutes > 0
                   -- 时长未公开：没有时长可比，库里的游戏都查，看到玩过就再查
                   UNION ALL SELECT CAST(i.item_id AS INTEGER), COALESCE(
                       (SELECT MAX(ended_at) FROM presence_spans s WHERE s.steamid = i.steamid AND s.game_id = i.item_id), 0), NULL
                     FROM items i JOIN profiles f USING (steamid)
                     WHERE i.steamid = ?1 AND i.kind = 'game' AND i.removed_at IS NULL AND f.playtime_public = 0
                 ) GROUP BY appid
               ) p LEFT JOIN achievement_checks c ON c.steamid = ?1 AND c.appid = p.appid
               WHERE c.at IS NULL OR p.at > c.at OR (c.total = ?2 AND c.at < ?3)
                 OR (c.total > 0 AND c.at < ?4 AND p.appid IN ({','.join(map(str, recent)) or 'NULL'})) ORDER BY p.played DESC, p.at DESC LIMIT ?5""",
            (steamid, ACH_PRIVATE, self.clock() - 86400, self.clock() - 300, limit),
        ).fetchall()

    async def _achievements(self, profile: sqlite3.Row) -> None:
        """只查上次检查后时长有变化的游戏；首次逐步补齐全部历史。"""
        steamid = profile["steamid"]
        fresh = False
        for row in self._achievements_due(steamid, 40):
            appid = row["appid"]
            result = await self.client.achievements(steamid, appid)
            total = ACH_PRIVATE if result is None else len(result)
            with transaction(self.con):
                if not self._exists(steamid):
                    return
                for a in result or []:
                    if not a.get("achieved"):
                        continue
                    at = int(a.get("unlocktime") or 0)
                    new = self.con.execute(
                        "INSERT OR IGNORE INTO achievements VALUES (?, ?, ?, ?, ?, ?)",
                        (steamid, appid, a["apiname"], a.get("name") or a["apiname"], a.get("description") or None, at),
                    ).rowcount
                    past = {"past": True} if row["checked"] in (None, ACH_PRIVATE) else {}
                    if new and (at or not past):
                        self._event(steamid, "achievement", when=at, appid=appid, name=a.get("name") or a["apiname"],
                                    description=a.get("description") or None, unlocked_at=at, **past)
                        fresh = fresh or not past
                self.con.execute("INSERT OR REPLACE INTO achievement_checks VALUES (?, ?, ?, ?)",
                                 (steamid, appid, self.clock(), total))
        if fresh:
            with transaction(self.con):
                self._record_hidden(steamid)

    async def _badges(self, profile: sqlite3.Row) -> None:
        steamid = profile["steamid"]
        data = await self.client.badges(steamid)
        if data is None:
            return
        items = [Item(f"{b.get('appid', 0)}-{b['badgeid']}-{b.get('border_color', 0)}-{b['level']}", b.get("completion_time"),
                      {"appid": b.get("appid"), "badgeid": b["badgeid"], "level": b["level"], "xp": b.get("xp", 0)})
                 for b in data.get("badges", [])]
        with transaction(self.con):
            if not self._exists(steamid):
                return
            if profile["level"] is not None and profile["level"] != data["player_level"]:
                self._event(steamid, "level", old=profile["level"], new=data["player_level"])
            self.con.execute("UPDATE profiles SET level = ?, xp = ? WHERE steamid = ?",
                             (data["player_level"], data.get("player_xp"), steamid))
            self._sync_items(steamid, "badge", Page(items, False))

    async def _groups(self, profile: sqlite3.Row) -> None:
        gids = await self.client.groups(profile["steamid"])
        if gids is None:
            return
        with transaction(self.con):
            if self._exists(profile["steamid"]):
                self._sync_items(profile["steamid"], "group", Page([Item(g, None, {}) for g in gids], True))

    async def _files(self, profile: sqlite3.Row, kind: str, filetype: int) -> None:
        steamid = profile["steamid"]
        if profile["visibility"] is None:
            raise SteamError(f"{kind}: 还不知道资料是否公开，稍后再读")
        if profile["visibility"] != 3:  # 资料未公开时返回 0 条，不能当成删光了
            return
        files, complete = await self.client.files(steamid, filetype)
        items = [Item(f["publishedfileid"], f.get("time_created"), {
            "appid": f.get("consumer_appid"), "title": f.get("title") or "", "text": (f.get("short_description") or "")[:500],
            "image": f.get("preview_url") or None}) for f in files]
        with transaction(self.con):
            if self._exists(steamid):
                self._sync_items(steamid, kind, Page(items, complete))

    async def _screenshots(self, profile: sqlite3.Row) -> None:
        await self._files(profile, "screenshot", 4)

    async def _artworks(self, profile: sqlite3.Row) -> None:
        await self._files(profile, "artwork", 2)

    async def _guides(self, profile: sqlite3.Row) -> None:
        await self._files(profile, "guide", 10)

    def _sync_items(self, steamid: str, kind: str, page: Page) -> None:
        """首次同步只作基线；完整列表中连续两次缺失才算消失。"""
        now = self.clock()
        first = not self.con.execute("SELECT 1 FROM item_syncs WHERE steamid = ? AND kind = ?", (steamid, kind)).fetchone()
        old = {r["item_id"]: r for r in self.con.execute("SELECT * FROM items WHERE steamid = ? AND kind = ?", (steamid, kind))}
        for item in page.items:
            row, data = old.get(item.id), json.dumps(item.data, ensure_ascii=False)
            self.con.execute(
                """INSERT INTO items (steamid, kind, item_id, at, data, first_seen) VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT DO UPDATE SET data = excluded.data, misses = 0, removed_at = NULL
                   WHERE data <> excluded.data OR misses OR removed_at IS NOT NULL""",
                (steamid, kind, item.id, item.at, data, now),
            )
            if not first and (row is None or row["removed_at"]):
                self._event(steamid, f"{kind}_added", when=item.at, item=item.id, **item.data)
            elif first and item.at:
                self._event(steamid, f"{kind}_added", when=item.at, item=item.id, past=True, **item.data)
        if page.complete:
            present = {i.id for i in page.items}
            for item_id, row in old.items():
                if item_id in present or row["removed_at"]:
                    continue
                gone = row["misses"] >= 1
                self.con.execute("UPDATE items SET misses = misses + 1, removed_at = ? WHERE steamid = ? AND kind = ? AND item_id = ?",
                                 (now if gone else None, steamid, kind, item_id))
                if gone:
                    self._event(steamid, f"{kind}_removed", item=item_id, **json.loads(row["data"]))
        self.con.execute("INSERT OR REPLACE INTO item_syncs VALUES (?, ?, ?)", (steamid, kind, now))

    # ---- 社区页面 --------------------------------------------------------
    async def run_community_job(self) -> bool:
        """每次只跑一个；被拦就整体停一小时。资料未公开时不访问。"""
        if self.community is None or self.clock() < self.community_paused_until:
            return False
        row = self.con.execute(
            f"""SELECT j.kind, j.failures, p.* FROM jobs j JOIN profiles p USING (steamid)
                WHERE j.due_at <= ? AND p.active AND p.visibility = 3
                  AND j.kind IN ({','.join('?' * len(COMMUNITY_JOBS))}) ORDER BY p.role = 'target' DESC, j.due_at LIMIT 1""",
            (self.clock(), *COMMUNITY_JOBS),
        ).fetchone()
        if row is None:
            return False
        steamid, kind = row["steamid"], row["kind"]
        quiet = QUIET.set(self._once(steamid, kind))
        try:
            if kind == "group_names":
                await self._group_names(steamid)
            elif kind == "details":
                self._save_details(row, await self.community.details(steamid))
            elif kind == "aliases":
                names = await self.community.aliases(steamid)
                self.con.execute("UPDATE profiles SET aliases = ? WHERE steamid = ?",
                                 (json.dumps([n for n in names if n != row["name"]], ensure_ascii=False), steamid))
            else:
                page = await getattr(self.community, kind)(steamid)
                with transaction(self.con):
                    if self._exists(steamid):
                        self._sync_items(steamid, kind.removesuffix("s"), page)
        except CommunityBlocked as exc:
            self.community_paused_until = self.clock() + 3600
            self.con.execute("INSERT OR REPLACE INTO pauses VALUES ('community', ?)", (self.community_paused_until,))
            log.warning("%s，社区采集暂停一小时", exc)
            return False
        except CommunityError as exc:
            log.warning("%s：%s", kind, exc)
            self._failed(row, min(6 * 3600, 600 * 2 ** row["failures"]))
        else:
            self._finish(row, 0)
        finally:
            QUIET.reset(quiet)
        return True

    def _save_details(self, profile: sqlite3.Row, new: dict[str, str]) -> None:
        with transaction(self.con):
            for field, value in new.items():
                if profile[field] is not None and profile[field] != value and self._exists(profile["steamid"]):
                    self._event(profile["steamid"], "profile", field=field, old=profile[field], new=value)
            self.con.execute("UPDATE profiles SET summary = ?, custom_url = ? WHERE steamid = ?",
                             (new["summary"], new["custom_url"], profile["steamid"]))

    def _unnamed(self, steamid: str, limit: int = 1) -> list[sqlite3.Row]:
        return self.con.execute(
            "SELECT item_id FROM items WHERE steamid = ? AND kind = 'group' AND item_id NOT IN (SELECT gid FROM groups) LIMIT ?",
            (steamid, limit)).fetchall()

    async def _group_names(self, steamid: str) -> None:
        for row in self._unnamed(steamid, 5 if QUIET.get() else 30):  # 好友的分小批，不让目标久等
            g = await self.community.group(row["item_id"])
            self.con.execute("INSERT OR REPLACE INTO groups VALUES (?, ?, ?, ?)", (row["item_id"], g["name"], g["url"], g["avatar"]))

    # ---- 常驻 ------------------------------------------------------------
    async def run(self) -> None:
        """状态和深度任务分开跑，慢任务不会拖住每分钟的状态采样。"""
        self.ensure_jobs()
        async with asyncio.TaskGroup() as tg:
            tg.create_task(self._community_loop())
            tg.create_task(self._presence_loop())
            tg.create_task(self._job_loop())

    async def _presence_loop(self) -> None:
        while True:
            started, wait = time.monotonic(), self.cfg.presence_interval
            try:
                await self.poll_presence()
            except RateLimited as exc:
                self.presence_limited += 1
                wait = self.presence_wait(exc)
                log.warning("%s，%.0f 秒后补读 %d 人", exc, wait, len(self.unpolled))
            except InvalidKey:
                raise
            except SteamError as exc:
                self.error = str(exc)
                log.warning("%s", exc)
            await self.idle(max(1.0, wait - (time.monotonic() - started)))

    def presence_wait(self, exc: RateLimited) -> float:
        """状态断太久就接不上，所以先短等再试，连续被拒才放慢；Steam 指定了时间就照做。"""
        return exc.retry_after if exc.told else min(300.0, 15.0 * 2 ** (self.presence_limited - 1))

    async def idle(self, seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self.wake.wait(), seconds)
        self.wake.clear()

    async def _job_loop(self) -> None:
        while True:
            await self.run_due_jobs(limit=20)
            await asyncio.sleep(3)

    async def _community_loop(self) -> None:
        while True:
            await asyncio.sleep(1 if await self.run_community_job() else 10)
