"""Steam 官方 Web API 客户端，只读公开数据。

改写自 NezrKaan/steam_tracker 的 steam_api.py（MIT）。Key 放在请求头里，避免进入 URL 和日志。
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

import httpx

from .steamid import account_id_to_steamid64, parse_target

log = logging.getLogger(__name__)
API_BASE = "https://api.steampowered.com"
BATCH = 100


LOOK_SLOTS = ("profile_background", "mini_profile_background", "avatar_frame", "animated_avatar", "profile_modifier")


class SteamError(RuntimeError):
    """暂时性或未知错误：不能据此推断资料有变化。"""


class InvalidKey(SteamError):
    pass


class RateLimited(SteamError):
    def __init__(self, message: str, retry_after: float, told: bool = False) -> None:
        super().__init__(message)
        self.retry_after, self.told = retry_after, told  # told：时间是 Steam 给的，不是默认值


class PrivateData(SteamError):
    """对方的隐私设置不公开这项数据。"""


class TargetNotFound(SteamError):
    pass


class NoStats(SteamError):
    """这个游戏没有成就。"""


class SteamClient:
    def __init__(
        self,
        api_key: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        retries: int = 2,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        on_call: Callable[[str], None] = lambda _method: None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=API_BASE, timeout=12, transport=transport, headers={"User-Agent": "steamx"}
        )
        self.set_key(api_key)
        self.transport = transport
        self._retries, self._sleep, self.on_call = retries, sleep, on_call

    def set_key(self, api_key: str) -> None:
        self.has_key = bool(api_key)
        self._http.headers["x-webapi-key"] = api_key

    async def close(self) -> None:
        await self._http.aclose()

    async def _call(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        if not self.has_key:
            raise InvalidKey("还没有填 Steam API Key")
        method = path.split("/")[1]
        for attempt in range(self._retries + 1):
            last = attempt == self._retries
            wait = min(30.0, 1.5 * 2**attempt)
            self.on_call(method)  # 失败的请求也算额度
            try:
                resp = await self._http.get(f"/{path}/", params=params)
            except httpx.TransportError as exc:
                if last:
                    raise SteamError(f"{method}: 网络错误 {type(exc).__name__}") from None
                await self._sleep(wait)
                continue
            try:
                body = resp.json()
            except ValueError:
                body = None
            code = resp.status_code
            if code == 200 and isinstance(body, dict):
                return body
            if code == 429:
                try:
                    retry_after, told = max(1.0, float(resp.headers.get("Retry-After", ""))), True
                except ValueError:
                    retry_after, told = 60.0, False
                # 不在这里原地重试，交给调度器整体暂停
                raise RateLimited(f"{method}: 被 Steam 限流", retry_after, told)
            if code in (401, 403):
                if body is None:
                    raise InvalidKey("Steam 不接受这个 API Key，请检查是否填对")
                raise PrivateData(f"{method}: 数据未公开")
            if code == 400 and method in ("GetPlayerAchievements", "GetUserStatsForGame"):
                raise NoStats(f"{method}: 没有成就")
            if (code >= 500 or code == 200) and not last:
                await self._sleep(wait)
                continue
            raise SteamError(f"{method}: HTTP {code}")
        raise AssertionError("unreachable")

    async def _batched(self, path: str, ids: Sequence[str]) -> list[dict[str, Any]]:
        ids, out = list(dict.fromkeys(ids)), []
        for i in range(0, len(ids), BATCH):
            out.append(await self._call(path, {"steamids": ",".join(ids[i : i + BATCH])}))
        return out

    async def summaries(self, ids: Sequence[str]) -> dict[str, dict[str, Any]]:
        pages = await self._batched("ISteamUser/GetPlayerSummaries/v2", ids)
        return {p["steamid"]: p for d in pages for p in d.get("response", {}).get("players", [])}

    async def bans(self, ids: Sequence[str]) -> dict[str, dict[str, Any]]:
        pages = await self._batched("ISteamUser/GetPlayerBans/v1", ids)
        return {p["SteamId"]: p for d in pages for p in d.get("players", [])}

    async def friends(self, steamid: str) -> dict[str, int] | None:
        """{好友 steamid: 成为好友的时间}；列表未公开时为 None。"""
        try:
            data = await self._call("ISteamUser/GetFriendList/v1", {"steamid": steamid, "relationship": "friend"})
        except PrivateData:
            return None
        if "friendslist" not in data:
            return None
        return {f["steamid"]: int(f.get("friend_since", 0)) for f in data["friendslist"].get("friends", [])}

    async def owned_games(self, steamid: str) -> list[dict[str, Any]] | None:
        """游戏库与时长；游戏详情未公开时为 None。"""
        params = {"steamid": steamid, "include_appinfo": "true", "include_played_free_games": "true",
                  "skip_unvetted_apps": "false"}
        try:
            data = (await self._call("IPlayerService/GetOwnedGames/v1", params)).get("response", {})
        except PrivateData:
            return None
        if "games" not in data and "game_count" not in data:
            return None  # 未公开时 Steam 返回空的 response
        return data.get("games", [])

    async def recent_games(self, steamid: str) -> list[dict[str, Any]]:
        """两周内玩过的游戏，包括家庭共享等不在自己库里的。"""
        try:
            data = (await self._call("IPlayerService/GetRecentlyPlayedGames/v1", {"steamid": steamid})).get("response", {})
        except PrivateData:
            return []
        return data.get("games", [])

    async def badges(self, steamid: str) -> dict[str, Any] | None:
        try:
            data = (await self._call("IPlayerService/GetBadges/v1", {"steamid": steamid})).get("response", {})
        except PrivateData:
            return None
        return data if "player_level" in data else None

    async def groups(self, steamid: str) -> list[str] | None:
        try:
            data = (await self._call("ISteamUser/GetUserGroupList/v1", {"steamid": steamid})).get("response", {})
        except PrivateData:
            return None
        return [g["gid"] for g in data.get("groups", [])] if data.get("success") else None

    async def files(self, steamid: str, filetype: int) -> tuple[list[dict[str, Any]], bool]:
        """公开的截图、作品或指南，以及是否已列出全部（最多读 5 页）。"""
        out: list[dict[str, Any]] = []
        for page in range(1, 6):
            data = (await self._call("IPublishedFileService/GetUserFiles/v1", {
                "steamid": steamid, "appid": 0, "type": "myfiles", "filetype": filetype, "page": page, "numperpage": 100,
                "return_short_description": "true"})).get("response", {})
            if "total" not in data:
                raise SteamError("GetUserFiles: 返回内容不完整")
            rows = data.get("publishedfiledetails", [])
            out += rows
            if not rows or len(out) >= data["total"]:
                return [f for f in out if f.get("result") == 1 and f.get("visibility") == 0], len(out) >= data["total"]
        return [f for f in out if f.get("result") == 1 and f.get("visibility") == 0], False

    async def cs2_stats(self, steamid: str) -> dict[str, int] | None:
        """CS2 累计战绩；没玩过或未公开时为 None。"""
        try:
            data = await self._call("ISteamUserStats/GetUserStatsForGame/v2", {"steamid": steamid, "appid": 730})
        except (PrivateData, NoStats):
            return None
        return {s["name"]: int(s["value"]) for s in data.get("playerstats", {}).get("stats", [])} or None

    async def wishlist(self, steamid: str) -> dict[int, int] | None:
        """{appid: 加入时间}。空的和未公开的返回一样，都是 None。"""
        try:
            data = (await self._call("IWishlistService/GetWishlist/v1", {"steamid": steamid})).get("response", {})
        except PrivateData:
            return None
        return {int(i["appid"]): int(i.get("date_added", 0)) for i in data["items"]} if data.get("items") else None

    async def store_names(self, appids: Sequence[int]) -> dict[int, tuple[str, str | None]]:
        """{appid: (名称, 图标)}；商店里查不到的不返回。"""
        out: dict[int, tuple[str, str | None]] = {}
        for i in range(0, len(appids), 50):
            query = {"ids": [{"appid": a} for a in appids[i : i + 50]], "context": {"language": "schinese", "country_code": "US"},
                     "data_request": {"include_assets": True}}
            data = await self._call("IStoreBrowseService/GetItems/v1", {"input_json": json.dumps(query)})
            for g in data.get("response", {}).get("store_items", []):
                if g.get("success") == 1 and g.get("name"):
                    out[int(g["appid"])] = (g["name"], g.get("assets", {}).get("community_icon"))
        return out

    async def look(self, steamid: str) -> dict[str, Any] | None:
        """主页装扮：背景、头像框、主题、展示柜；读不到时为 None。"""
        try:
            worn = (await self._call("IPlayerService/GetProfileItemsEquipped/v1", {"steamid": steamid, "language": "schinese"})).get("response", {})
            page = (await self._call("IPlayerService/GetProfileCustomization/v1", {"steamid": steamid})).get("response", {})
        except PrivateData:
            return None
        if "profile_background" not in worn or "profile_theme" not in page:
            return None
        out: dict[str, Any] = {}
        for slot in LOOK_SLOTS:
            item = worn.get(slot) or {}
            if item.get("communityitemid"):
                out[slot] = {"id": item["communityitemid"], "name": item.get("item_title") or item.get("name") or "",
                             "image": item.get("image_large") or item.get("image_small")}
        out["theme"] = page["profile_theme"].get("theme_id")
        out["showcases"] = [{"type": c.get("customization_type"), "slots": [
            {k: v for k, v in s.items() if k in ("appid", "publishedfileid", "accountid", "title", "notes", "badgeid", "item_assetid")}
            for s in c.get("slots", [])]} for c in page.get("customizations", []) if c.get("active")]
        return out

    async def achievements(self, steamid: str, appid: int) -> list[dict[str, Any]] | None:
        """全部成就；游戏没有成就时为空列表，这款游戏未公开时为 None（同一账号可能只有部分游戏未公开）。"""
        params = {"steamid": steamid, "appid": appid, "l": "schinese"}
        try:
            data = (await self._call("ISteamUserStats/GetPlayerAchievements/v1", params)).get("playerstats", {})
        except PrivateData:
            return None
        except NoStats:
            return []
        return data.get("achievements", []) if data.get("success") else []

    async def resolve(self, text: str) -> str:
        """把主页链接、自定义名、SteamID 或好友代码解析成 SteamID64。"""
        try:
            ref = parse_target(text)
        except ValueError:
            raise TargetNotFound("无法识别这个 Steam 主页或 ID") from None
        if ref.steamid:
            return ref.steamid
        if ref.vanity:
            data = await self._call("ISteamUser/ResolveVanityURL/v1", {"vanityurl": ref.vanity})
            if data.get("response", {}).get("success") == 1:
                return str(data["response"]["steamid"])
        if ref.account_id:
            sid = account_id_to_steamid64(ref.account_id)
            if sid in await self.summaries([sid]):
                return sid
        raise TargetNotFound("没有找到这个 Steam 账号")
