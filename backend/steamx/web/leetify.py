"""CS2 比赛和队友（Leetify）。打开页面时才读，不在后台采集。"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException

from .. import config
from ..collector.engine import Collector
from ..steam.api import SteamError
from ..steam.leetify import (
    LeetifyClient,
    LeetifyError,
    LeetifyKeyInvalid,
    LeetifyNotFound,
    match_rows,
    summary,
    teammates,
)

log = logging.getLogger(__name__)


def register(app: FastAPI, collector: Collector, leetify: LeetifyClient, profile_or_404: Callable[[str], Any]) -> None:
    con = collector.con
    filling: dict[str, asyncio.Task[None]] = {}
    failed: dict[str, str] = {}
    people: dict[str, tuple[float, dict[str, Any]]] = {}  # 路人的昵称头像只放内存，不进数据库

    async def fill(steamid: str, ids: list[str]) -> None:
        try:
            for match_id in ids:
                with contextlib.suppress(LeetifyNotFound):
                    await leetify.match(match_id)
        except LeetifyError as exc:
            failed[steamid] = str(exc)
        finally:
            filling.pop(steamid, None)

    async def look_up(ids: list[str]) -> None:
        now = time.time()
        for old in [k for k, (at, _) in people.items() if now - at > 8 * 3600]:
            del people[old]
        if missing := [i for i in ids if i not in people]:
            with contextlib.suppress(SteamError):
                found = await collector.client.summaries(missing)
                people.update({i: (now, found.get(i, {})) for i in missing})

    @app.get("/api/profiles/{steamid}/cs2/matches")
    async def cs2_matches(steamid: str) -> dict[str, Any]:
        profile_or_404(steamid)
        try:
            profile = await leetify.profile(steamid)
            rows = match_rows(steamid, await leetify.matches(steamid), profile)
        except LeetifyNotFound:
            return {"profile": None, "matches": []}
        except LeetifyError as exc:
            raise HTTPException(502, str(exc)) from None
        return {"profile": summary(profile, rows), "matches": rows}

    @app.get("/api/profiles/{steamid}/cs2/teammates")
    async def cs2_teammates(steamid: str) -> dict[str, Any]:
        """要逐场读详情，后台慢慢补；没读完时前端过几秒再来取。"""
        profile_or_404(steamid)
        try:
            matches = await leetify.matches(steamid)
        except LeetifyNotFound:
            return {"people": [], "read": 0, "total": 0, "busy": False, "error": None}
        except LeetifyError as exc:
            raise HTTPException(502, str(exc)) from None
        missing = [m["id"] for m in matches if leetify.players(m) is None]
        error = failed.pop(steamid, None)
        if missing and steamid not in filling and not error:
            filling[steamid] = asyncio.create_task(fill(steamid, missing))
        rows = teammates(leetify, steamid, matches)
        await look_up([r["steamid"] for r in rows])
        known = {r["steamid"]: r for r in con.execute("SELECT steamid, name, avatar FROM profiles")}
        for r in rows:
            person, mine = people.get(r["steamid"], (0, {}))[1], known.get(r["steamid"])
            r["tracked"] = mine is not None
            r["name"] = (mine and mine["name"]) or person.get("personaname") or r["name"] or r["steamid"]
            r["avatar"] = (mine and mine["avatar"]) or person.get("avatarfull")
        return {"people": rows, "read": len(matches) - len(missing), "total": len(matches), "busy": steamid in filling, "error": error}

    @app.post("/api/leetify_key")
    async def set_leetify_key(key: Annotated[str, Body(embed=True, max_length=200)]) -> dict[str, bool]:
        """先向 Leetify 验证，通过才保存。"""
        key = key.strip()
        if collector.cfg.leetify_key_from_env:
            raise HTTPException(409, "Key 写在 .env 里，请到那里修改")
        if not re.fullmatch(r"[A-Za-z0-9._\-]{8,200}", key):
            raise HTTPException(400, "Leetify API Key 格式不对")
        probe = LeetifyClient(key, transport=leetify.transport)
        try:
            await probe.validate()
        except LeetifyKeyInvalid as exc:
            raise HTTPException(400, str(exc)) from None
        except LeetifyError as exc:
            raise HTTPException(502, str(exc)) from None
        finally:
            await probe.close()
        config.write_secret(collector.cfg.leetify_key_path, key)
        leetify.set_key(key)
        failed.clear()
        return {"ok": True}
