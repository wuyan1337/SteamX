"""Leetify 正式公开 API：CS2 每场比赛、段位和队友。需要自己申请的 Key，不填就不用这部分。

Leetify 的开发者规则：响应最多缓存 8 小时，不能攒成历史记录，指标不改名、不换算。
所以这里的数据只放内存，过期即丢，不写数据库，也不进动态。
"""
from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

import httpx

BASE = "https://api-public.cs-prod.leetify.com"
FRESH = 20 * 60  # 资料和比赛列表：打开页面时超过这么久才重新读
KEEP = 8 * 3600  # 规则允许的最长缓存；单场详情不会变，用满
INTERVAL = 1.1  # 每个 Key 每分钟 60 次
VALVE = ("matchmaking", "matchmaking_competitive", "matchmaking_premier", "matchmaking_wingman")
SUMMARY = ("name", "privacy_mode", "winrate", "total_matches", "ranks", "rating", "stats")


class LeetifyError(RuntimeError):
    """暂时性或未知错误。"""


class LeetifyKeyInvalid(LeetifyError):
    pass


class LeetifyNotFound(LeetifyError):
    pass


class LeetifyClient:
    def __init__(self, api_key: str = "", *, transport: httpx.AsyncBaseTransport | None = None,
                 clock: Callable[[], float] = time.time, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        self._http = httpx.AsyncClient(base_url=BASE, timeout=20, transport=transport, headers={"User-Agent": "steamx"})
        self.transport, self._clock, self._sleep = transport, clock, sleep
        self._cache: dict[str, tuple[float, Any]] = {}
        self._lock = asyncio.Lock()
        self._next = 0.0
        self.paused_until = 0.0
        self.set_key(api_key)

    def set_key(self, api_key: str) -> None:
        self.has_key = bool(api_key)
        self._http.headers["Authorization"] = f"Bearer {api_key}"
        self._cache.clear()
        self.paused_until = 0.0

    async def close(self) -> None:
        await self._http.aclose()

    def cached(self, path: str, max_age: float = KEEP) -> Any:
        hit = self._cache.get(path)
        return hit[1] if hit and self._clock() - hit[0] < min(max_age, KEEP) else None

    def store(self, path: str, value: Any) -> None:
        now = self._clock()
        for old in [k for k, (at, _) in self._cache.items() if now - at >= KEEP]:
            del self._cache[old]
        self._cache[path] = (now, value)

    async def _get(self, path: str, max_age: float) -> Any:
        async with self._lock:
            if (hit := self.cached(path, max_age)) is not None:
                return hit
            if not self.has_key:
                raise LeetifyKeyInvalid("还没有填 Leetify API Key")
            if self._clock() < self.paused_until:
                raise LeetifyError("Leetify 限制了请求，稍后再试")
            if (wait := self._next - self._clock()) > 0:
                await self._sleep(wait)
            self._next = self._clock() + INTERVAL
            try:
                resp = await self._http.get(path)
            except httpx.TransportError as exc:
                raise LeetifyError(f"连不上 Leetify（{type(exc).__name__}）") from None
            if resp.status_code == 429:
                try:
                    pause = max(1.0, float(resp.headers.get("Retry-After", "")))
                except ValueError:
                    pause = 60.0
                self.paused_until = self._clock() + pause
                raise LeetifyError("Leetify 限制了请求，稍后再试")
            if resp.status_code in (401, 403):
                raise LeetifyKeyInvalid("Leetify 不接受这个 API Key，请检查是否填对")
            if resp.status_code == 404:
                raise LeetifyNotFound("Leetify 上没有这个玩家的数据")
            if resp.status_code != 200:
                raise LeetifyError(f"Leetify 暂时出错（{resp.status_code}）")
            try:
                data = resp.json()
            except ValueError:
                raise LeetifyError("Leetify 返回的内容看不懂") from None
            self.store(path, data)
            return data

    async def validate(self) -> None:
        try:
            resp = await self._http.get("/api-key/validate")
        except httpx.TransportError as exc:
            raise LeetifyError(f"连不上 Leetify（{type(exc).__name__}）") from None
        if resp.status_code == 401:
            raise LeetifyKeyInvalid("Leetify 不接受这个 API Key，请检查是否填对")
        if resp.status_code != 200:
            raise LeetifyError(f"Leetify 暂时出错（{resp.status_code}）")

    async def profile(self, steamid: str) -> dict[str, Any]:
        data = await self._get(f"/v3/profile?steam64_id={steamid}", FRESH)
        return data if isinstance(data, dict) else {}

    async def matches(self, steamid: str) -> list[dict[str, Any]]:
        data = await self._get(f"/v3/profile/matches?steam64_id={steamid}", FRESH)
        return [m for m in data if isinstance(m, dict) and m.get("id")][:100] if isinstance(data, list) else []

    async def match(self, match_id: str) -> dict[str, Any]:
        return await self._get(f"/v2/matches/{match_id}", KEEP)

    def players(self, match: dict[str, Any]) -> list[dict[str, Any]] | None:
        """一场比赛的全部玩家；列表里只有本人、详情又还没读到时为 None。"""
        detail = match if len(match.get("stats") or []) > 1 else self.cached(f"/v2/matches/{match['id']}")
        return None if detail is None else [p for p in detail.get("stats") or [] if isinstance(p, dict)]


def _time(value: Any) -> float | None:
    try:
        return datetime.fromisoformat(value).timestamp()
    except (TypeError, ValueError):
        return None


def _outcome(match: dict[str, Any], team: Any) -> tuple[int, int, str]:
    scores = {s.get("team_number"): int(s.get("score") or 0) for s in match.get("team_scores") or []}
    own, other = scores.get(team, 0), sum(v for k, v in scores.items() if k != team)
    return own, other, "win" if own > other else "loss" if own < other else "tie"


def match_rows(steamid: str, matches: list[dict[str, Any]], profile: dict[str, Any]) -> list[dict[str, Any]]:
    """每场一行，新的在前。段位在资料的 recent_matches 里，按比赛 ID 对上。"""
    ranks = {m.get("id"): m.get("rank") for m in profile.get("recent_matches") or []}
    out = []
    for m in matches:
        me = next((s for s in m.get("stats") or [] if s.get("steam64_id") == steamid), None)
        at = _time(m.get("finished_at"))
        if me is None or at is None:
            continue
        own, other, outcome = _outcome(m, me.get("initial_team_number"))
        out.append({
            "id": m["id"], "at": at, "source": m.get("data_source"), "map": m.get("map_name"), "own": own, "other": other, "outcome": outcome,
            "kills": me.get("total_kills"), "deaths": me.get("total_deaths"), "assists": me.get("total_assists"), "headshots": me.get("total_hs_kills"),
            "adr": me.get("dpr"), "rating": me.get("leetify_rating"), "rank": ranks.get(m["id"]) or None,
        })
    return sorted(out, key=lambda r: -r["at"])


def summary(profile: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    out = {k: profile.get(k) for k in SUMMARY}
    # 资料里没有完美平台的段位，用最近一场的
    pwa = next((r["rank"] for r in rows if r["source"] == "perfect_world_arena" and r["rank"]), None)
    out["ranks"] = {**(out["ranks"] or {}), "perfect_world": pwa}
    return out


def teammates(client: LeetifyClient, steamid: str, matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同队 2 场以上的人。"""
    found: dict[str, dict[str, Any]] = {}
    for m in matches:
        players, at = client.players(m), _time(m.get("finished_at"))
        me = next((p for p in players or [] if p.get("steam64_id") == steamid), None)
        if me is None or at is None:
            continue
        team = me.get("initial_team_number")
        own, other, outcome = _outcome(m, team)
        for p in players or []:
            other_id = p.get("steam64_id")
            if not other_id or other_id == steamid or p.get("initial_team_number") != team:
                continue
            t = found.setdefault(other_id, {"steamid": other_id, "name": None, "matches": 0, "wins": 0, "seconds": 0, "last": 0, "platforms": {}})
            t["matches"] += 1
            t["wins"] += outcome == "win"
            t["seconds"] += max(600, (own + other) * 105 + 240)  # 没有时长数据，按回合数估算
            if at > t["last"]:
                t["last"], t["name"] = at, p.get("name") or t["name"]
            if m.get("data_source") not in VALVE and m.get("data_source"):
                t["platforms"].setdefault(m["data_source"], p.get("name"))
    return sorted((t for t in found.values() if t["matches"] >= 2), key=lambda t: (-t["matches"], -t["last"]))
