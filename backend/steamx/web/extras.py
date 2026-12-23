"""统计、圈子、备注、外部信息、数据管理接口。"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import tempfile
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import StringConstraints
from starlette.background import BackgroundTask

from .. import maintenance
from ..analysis.circles import circles, freeze
from ..analysis.stats import play_stats, ranking
from ..collector.engine import Collector
from ..db import transaction
from ..providers import PROVIDERS, BadKey, ProviderError, Providers

log = logging.getLogger(__name__)
Source = Literal["faceit", "leetify", "steamladder"]


async def maintain(collector: Collector) -> None:
    """启动时和之后每小时看一眼，每天备份并清理一次。"""
    con, cfg = collector.con, collector.cfg
    while True:
        now = time.time()
        if now - float(maintenance.get_setting(con, "last_backup", "0")) >= 86400 - 1800:
            try:
                await asyncio.to_thread(maintenance.backup, cfg.db_path)
                maintenance.set_setting(con, "last_backup", str(now))
                maintenance.set_setting(con, "backup_error", "")
                maintenance.prune(con, now, int(maintenance.get_setting(con, "retention_days", "365")))
            except Exception as exc:
                maintenance.set_setting(con, "backup_error", type(exc).__name__)
                log.exception("备份失败")
        await asyncio.sleep(3600)


def register(app: FastAPI, collector: Collector, providers: Providers, profile_or_404: Callable[[str], Any],
             partners: Callable[[str], list[dict[str, Any]]]) -> None:
    con, cfg = collector.con, collector.cfg

    def target_or_404(steamid: str) -> None:
        if profile_or_404(steamid)["role"] != "target":
            raise HTTPException(400, "这个账号不是目标")

    @app.get("/api/profiles/{steamid}/stats")
    async def stats(steamid: str, days: Annotated[int, Query(ge=1, le=366)] = 7, tz: str = "UTC") -> dict[str, Any]:
        profile_or_404(steamid)
        try:
            zone = ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError):
            raise HTTPException(400, "不认识这个时区") from None
        now = time.time()
        return {**play_stats(con, steamid, now, days, zone), "ranking": ranking(con, steamid, now - days * 86400)}

    # ---- 圈子 ----
    @app.get("/api/targets/{steamid}/circles")
    async def get_circles(steamid: str) -> dict[str, Any]:
        target_or_404(steamid)
        return {**circles(con, steamid),
                "together": {p["steamid"]: round(p["seconds"]) for p in partners(steamid) if p["tier"] != "clue"}}

    @app.post("/api/targets/{steamid}/circles")
    async def edit_circles(steamid: str, action: Annotated[Literal["rename", "move", "create", "reset"], Body()],
                           circle: Annotated[int | None, Body()] = None, friend: Annotated[str | None, Body(max_length=20)] = None,
                           name: Annotated[str | None, Body(max_length=40)] = None) -> dict[str, Any]:
        target_or_404(steamid)
        name = (name or "").strip() or None
        with transaction(con):
            if action == "reset":
                con.execute("DELETE FROM circle_members WHERE target = ?", (steamid,))
                con.execute("DELETE FROM circles WHERE target = ?", (steamid,))
            else:
                ids = freeze(con, steamid)
                if circle is not None and circle not in ids:
                    raise HTTPException(404, "没有这个圈子")
                stored = ids.get(circle)
                if action == "create":
                    stored = con.execute("INSERT INTO circles (target, name) VALUES (?, ?)", (steamid, name or "新圈子")).lastrowid
                if action == "rename":
                    con.execute("UPDATE circles SET name = ? WHERE id = ?", (name, stored))
                elif friend:
                    if not con.execute("UPDATE circle_members SET circle = ? WHERE target = ? AND friend = ?", (stored, steamid, friend)).rowcount:
                        raise HTTPException(404, "他不是这个目标的好友")
                    con.execute("""DELETE FROM circles WHERE target = ? AND id <> ? AND id NOT IN
                                   (SELECT circle FROM circle_members WHERE circle IS NOT NULL)""", (steamid, stored or 0))
        return circles(con, steamid)

    # ---- 备注与标签 ----
    @app.put("/api/profiles/{steamid}/note")
    async def note(steamid: str, note: Annotated[str, Body(max_length=1000)] = "",
                   tags: Annotated[list[Annotated[str, StringConstraints(max_length=20)]], Body(max_length=10)] = []) -> dict[str, bool]:  # noqa: B006
        profile_or_404(steamid)
        clean = list(dict.fromkeys(t.strip() for t in tags if t.strip()))
        con.execute("UPDATE profiles SET note = ?, tags = ? WHERE steamid = ?", (note.strip(), json.dumps(clean, ensure_ascii=False), steamid))
        return {"ok": True}

    # ---- 外部信息 ----
    @app.get("/api/external")
    async def external_sources() -> dict[str, bool]:
        return {s: s in providers.keys for s in PROVIDERS}

    @app.put("/api/external/{source}")
    async def external_key(source: Source, key: Annotated[str, Body(embed=True, max_length=300)]) -> dict[str, bool]:
        key = key.strip()
        if not key.isascii() or any(c.isspace() or not c.isprintable() for c in key):
            raise HTTPException(400, "Key 里有不该出现的字符")
        try:
            await providers.set_key(source, key)
        except BadKey as exc:
            raise HTTPException(400, str(exc)) from None
        except ProviderError as exc:
            raise HTTPException(502, str(exc)) from None
        return {"ok": True}

    @app.get("/api/profiles/{steamid}/external/{source}")
    async def external(steamid: str, source: Source) -> dict[str, Any]:
        profile_or_404(steamid)
        if source not in providers.keys:
            raise HTTPException(409, "还没有填这家的 Key")
        try:
            return await providers.lookup(source, steamid)
        except ProviderError as exc:
            raise HTTPException(502, str(exc)) from None

    # ---- 数据管理 ----
    @app.get("/api/data")
    async def data_info() -> dict[str, Any]:
        files = [cfg.db_path, *cfg.db_path.parent.glob("steamx.sqlite3-*")]
        return {"retention_days": int(maintenance.get_setting(con, "retention_days", "365")),
                "last_backup": float(maintenance.get_setting(con, "last_backup", "0")) or None,
                "backup_failed": bool(maintenance.get_setting(con, "backup_error", "")),
                "size": sum(f.stat().st_size for f in files if f.is_file())}

    @app.put("/api/data")
    async def set_retention(retention_days: Annotated[Literal[0, 90, 180, 365, 730], Body(embed=True)]) -> dict[str, bool]:
        maintenance.set_setting(con, "retention_days", str(retention_days))
        return {"ok": True}

    @app.get("/api/export")
    async def export() -> FileResponse:
        """整个数据库的副本，去掉登录信息；Key 本来就不在数据库里。"""
        folder = tempfile.TemporaryDirectory(prefix="export-", dir=cfg.data_dir)
        path = Path(folder.name) / "export.sqlite3"
        try:
            await asyncio.to_thread(maintenance.snapshot, cfg.db_path, path, strip_login=True)
        except BaseException:
            folder.cleanup()
            raise
        return FileResponse(path, media_type="application/vnd.sqlite3", filename=f"steamx-{datetime.now():%Y%m%d}.sqlite3",
                            background=BackgroundTask(folder.cleanup))


@contextlib.asynccontextmanager
async def running(*jobs: Any) -> Any:
    tasks = [asyncio.create_task(j) for j in jobs]
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
