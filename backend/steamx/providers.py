"""外部信息库。只在打开某人的“外部信息”时查询，结果只放内存，到期即弃，不留历史。

各家数值原样展示并标明来源，不换算、不合成总分。没有公开接口的网站只给跳转链接。
"""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from .config import write_secret

HOUR = 3600
PROBE_ID = "76561197960287930"


class ProviderError(Exception):
    pass


class BadKey(ProviderError):
    pass


@dataclass(frozen=True)
class Provider:
    name: str
    base: str
    ttl: float
    headers: Callable[[str], dict[str, str]]


PROVIDERS = {
    "faceit": Provider("FACEIT", "https://open.faceit.com/data/v4", 6 * HOUR, lambda k: {"Authorization": f"Bearer {k}"}),
    "leetify": Provider("Leetify", "https://api-public.cs-prod.leetify.com", 6 * HOUR, lambda k: {"_leetify_key": k}),  # 条款：缓存不超过 8 小时
    "steamladder": Provider("SteamLadder", "https://steamladder.com/api/v1", 24 * HOUR, lambda k: {"Authorization": f"Token {k}"}),
}


def _pick(source: Any, *keys: str) -> dict[str, Any]:
    source = source if isinstance(source, dict) else {}
    return {k: source[k] for k in keys if isinstance(source.get(k), (str, int, float)) and not isinstance(source.get(k), bool)}


class Providers:
    def __init__(self, path: Path, transport: httpx.AsyncBaseTransport | None = None, clock: Callable[[], float] = time.time) -> None:
        self.path, self.transport, self.clock = path, transport, clock
        self.keys: dict[str, str] = json.loads(path.read_text()) if path.is_file() else {}
        self.cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
        self.blocked: dict[str, float] = {}

    async def _get(self, source: str, key: str, path: str, **params: Any) -> dict[str, Any] | None:
        p = PROVIDERS[source]
        if self.blocked.get(source, 0) > self.clock():
            raise ProviderError(f"{p.name} 请求太频繁，稍后再试")
        try:
            async with httpx.AsyncClient(timeout=12, transport=self.transport, headers={"User-Agent": "steamx", **p.headers(key)}) as http:
                resp = await http.get(p.base + path, params=params)
        except httpx.HTTPError as exc:
            raise ProviderError(f"连不上 {p.name}（{type(exc).__name__}）") from None
        if resp.status_code == 404:
            return None
        if resp.status_code in (401, 403):
            raise BadKey(f"{p.name} 不接受这个 Key")
        if resp.status_code == 429:
            retry = resp.headers.get("Retry-After", "")
            self.blocked[source] = self.clock() + (float(retry) if retry.isdigit() else 600)
            raise ProviderError(f"{p.name} 请求太频繁，稍后再试")
        try:
            body = resp.json() if resp.status_code == 200 else None
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise ProviderError(f"{p.name} 返回了意外的内容（{resp.status_code}）")
        return body

    async def set_key(self, source: str, key: str) -> None:
        """空字符串表示移除；否则先向对方验证。"""
        if key:
            if source == "leetify":
                await self._get(source, key, "/v3/profile", steam64_id=PROBE_ID)
            elif source == "faceit":
                await self._get(source, key, "/players", game="cs2", game_player_id=PROBE_ID)
            else:
                await self._get(source, key, f"/profile/{PROBE_ID}/")
        keys = {k: v for k, v in self.keys.items() if k != source} | ({source: key} if key else {})
        write_secret(self.path, json.dumps(keys))
        self.keys = keys
        self.cache = {k: v for k, v in self.cache.items() if k[0] != source}

    async def lookup(self, source: str, steamid: str) -> dict[str, Any]:
        """found=False 表示对方没有这家的资料。"""
        now = self.clock()
        self.cache = {k: v for k, v in self.cache.items() if v[0] > now}
        if (hit := self.cache.get((source, steamid))) is not None:
            return hit[1]
        data = await getattr(self, f"_{source}")(self.keys[source], steamid)
        result = {"found": data is not None, "fetched_at": now, **(data or {})}
        self.cache[source, steamid] = (now + PROVIDERS[source].ttl, result)
        return result

    async def _faceit(self, key: str, steamid: str) -> dict[str, Any] | None:
        for game in ("cs2", "csgo"):
            player = await self._get("faceit", key, "/players", game=game, game_player_id=steamid)
            if player:
                break
        else:
            return None
        mine = (player.get("games") or {}).get(game) or {}
        stats = await self._get("faceit", key, f"/players/{player['player_id']}/stats/{game}")
        return {"game": game, **_pick(player, "nickname", "country"), **_pick(mine, "skill_level", "faceit_elo", "region"),
                "stats": _pick((stats or {}).get("lifetime"), "Matches", "Win Rate %", "Average K/D Ratio", "Average Headshots %",
                               "Longest Win Streak")}

    async def _leetify(self, key: str, steamid: str) -> dict[str, Any] | None:
        p = await self._get("leetify", key, "/v3/profile", steam64_id=steamid)
        if not p:
            return None
        return {**_pick(p, "name", "winrate", "total_matches"), "ranks": _pick(p.get("ranks"), "premier", "faceit", "wingman"),
                "rating": _pick(p.get("rating"), "aim", "positioning", "utility")}

    async def _steamladder(self, key: str, steamid: str) -> dict[str, Any] | None:
        p = await self._get("steamladder", key, f"/profile/{steamid}/")
        if not p:
            return None
        rank = p.get("ladder_rank") if isinstance(p.get("ladder_rank"), dict) else {}
        flat = {**_pick(rank, "worldwide_xp", "worldwide_games", "worldwide_playtime")}
        for part in ("region", "country"):
            flat |= _pick(rank.get(part), f"{part}_xp", f"{part}_games", f"{part}_playtime")
        return {"rank": flat}
