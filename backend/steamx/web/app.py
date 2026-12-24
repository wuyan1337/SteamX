"""网页接口。所有处理函数都是 async 且不在事务中 await，与采集共用一个事件循环和数据库连接。"""
from __future__ import annotations

import contextlib
import json
import logging
import re
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .. import config, db
from ..analysis.stats import play_stats
from ..analysis.store import hidden_play, partners, presence
from ..collector.engine import Collector
from ..steam.api import InvalidKey, SteamClient, SteamError, TargetNotFound
from ..steam.community import CommunityClient
from ..steam.leetify import LeetifyClient
from . import extras
from . import leetify as leetify_routes
from .auth import COOKIE, TTL, Auth

PROBE_ID = "76561197960287930"  # Steam 文档里的示例账号，只用来验证 Key
log = logging.getLogger(__name__)
CSP = ("default-src 'self'; img-src 'self' data: https://*.steamstatic.com https://images.steamusercontent.com https://leetify.com; "
       "style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
DIST = Path(__file__).resolve().parents[3] / "frontend" / "dist"


async def supervise(collector: Collector) -> None:
    """采集出错不影响网页；记录原因，一分钟后重试。"""
    while True:
        try:
            await collector.run()
        except* Exception as group:
            exc = group.exceptions[0]
            collector.error = str(exc) if isinstance(exc, SteamError) else f"内部错误 {type(exc).__name__}"
            log.error("采集停止：%s", collector.error, exc_info=None if isinstance(exc, SteamError) else exc)
        await collector.idle(60)


def create_app(collector: Collector, auth: Auth, *, collect: bool = True, dist: Path = DIST,
               leetify: LeetifyClient | None = None) -> FastAPI:
    con = collector.con
    leetify = leetify or LeetifyClient(collector.cfg.leetify_key)
    recent: dict[str, tuple[float, list[dict[str, Any]]]] = {}

    def together(steamid: str) -> list[dict[str, Any]]:
        """最近 30 天可能一起玩的人。好友多时计算较慢，缓存两分钟。"""
        now = time.time()
        if steamid not in recent or recent[steamid][0] < now - 120:
            for old in [k for k, v in recent.items() if v[0] < now - 120]:
                del recent[old]
            recent[steamid] = (now, partners(con, steamid, now - 30 * 86400, now))
        return recent[steamid][1]

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with extras.running(*((supervise(collector), extras.maintain(collector)) if collect else ())):
            yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next: Any) -> Response:
        path = request.url.path
        if path.startswith("/api/"):
            if request.method not in ("GET", "HEAD"):
                origin = request.headers.get("origin")
                if request.headers.get("x-steamx") != "1" or (origin and urlsplit(origin).netloc != request.headers.get("host")):
                    return JSONResponse({"detail": "请求来源不对"}, 403)
            if path not in ("/api/login", "/api/me") and not auth.valid(request.cookies.get(COOKIE)):
                return JSONResponse({"detail": "请先登录"}, 401)
        resp = await call_next(request)
        resp.headers["Content-Security-Policy"] = CSP
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        if path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---- 登录 ----
    @app.get("/api/me")
    async def me(request: Request) -> dict[str, bool]:
        ok = auth.valid(request.cookies.get(COOKIE))
        return {"ok": ok, "initial": ok and auth.initial()}

    @app.post("/api/login")
    async def login(request: Request, password: Annotated[str, Body(embed=True, max_length=200)]) -> Response:
        try:
            # 反向代理写在 X-Forwarded-For 最后的才是它看到的地址，前面的可以伪造
            ip = request.headers.get("x-forwarded-for", "").rsplit(",", 1)[-1].strip() or (request.client.host if request.client else "")
            token = auth.login(password, ip)
        except PermissionError:
            raise HTTPException(429, "尝试次数过多，请 15 分钟后再试") from None
        if not token:
            raise HTTPException(400, "密码不对")
        resp = JSONResponse({"ok": True})
        secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        resp.set_cookie(COOKIE, token, max_age=TTL, httponly=True, samesite="strict", secure=secure)
        return resp

    @app.post("/api/logout")
    async def logout(request: Request) -> Response:
        auth.logout(request.cookies.get(COOKIE))
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE)
        return resp

    @app.post("/api/password")
    async def password(request: Request, old: Annotated[str, Body(max_length=200)],
                       new: Annotated[str, Body(min_length=10, max_length=200)]) -> dict[str, bool]:
        if not auth.change(old, new, request.cookies[COOKIE]):
            raise HTTPException(400, "当前密码不对")
        return {"ok": True}

    # ---- 数据 ----
    def profile_or_404(steamid: str) -> Any:
        row = con.execute("SELECT * FROM profiles WHERE steamid = ?", (steamid,)).fetchone()
        if row is None:
            raise HTTPException(404, "没有监控这个账号")
        return row

    @app.get("/api/people")
    async def people() -> list[dict[str, Any]]:
        """名单和当前状态，targets 是此人属于哪些目标（目标包含自己）。超过 3 分钟没有新采样就是未知。"""
        belongs: dict[str, list[str]] = {}
        for r in con.execute(
            """SELECT steamid AS target, steamid FROM profiles WHERE role = 'target'
               UNION SELECT e.steamid, e.friend FROM friend_edges e JOIN profiles t ON t.steamid = e.steamid
               WHERE t.role = 'target' AND e.removed_at IS NULL"""):
            belongs.setdefault(r["steamid"], []).append(r["target"])
        fresh = time.time() - max(180, 2.5 * collector.cfg.presence_interval)
        rows = con.execute(
            """SELECT p.steamid, p.role, p.name, p.avatar, p.visibility, p.level, p.last_seen_active, g.icon,
                 s.state, s.game_id, s.game_name, s.started_at, s.ended_at,
                 (SELECT MIN(started_at) FROM presence_spans x WHERE x.steamid = p.steamid AND x.game_id = s.game_id
                    AND x.started_at >= COALESCE((SELECT MAX(ended_at) FROM presence_spans y WHERE y.steamid = p.steamid
                      AND y.game_id IS NOT s.game_id), 0)) AS game_since
               FROM profiles p LEFT JOIN presence_spans s ON s.steamid = p.steamid AND s.is_open
               LEFT JOIN games g ON g.appid = CAST(s.game_id AS INTEGER)
               WHERE p.active ORDER BY p.name COLLATE NOCASE""").fetchall()
        out = []
        for r in rows:
            known = r["state"] is not None and r["ended_at"] >= fresh
            status = "unknown" if not known else "game" if r["game_id"] else "online" if r["state"] else "offline"
            out.append({"steamid": r["steamid"], "role": r["role"], "name": r["name"] or r["steamid"], "avatar": r["avatar"],
                        "level": r["level"], "private": r["visibility"] not in (None, 3), "status": status, "state": r["state"],
                        "game": r["game_name"] if status == "game" else None, "appid": r["game_id"] if status == "game" else None,
                        "icon": r["icon"] if status == "game" else None,
                        "since": (r["game_since"] if status == "game" else r["started_at"]) if known else None,
                        "last_active": r["last_seen_active"], "targets": belongs.get(r["steamid"], [])})
        return out

    @app.get("/api/events")
    async def events(steamid: str | None = None, kinds: str | None = None, friends_of: str | None = None,
                     before: str | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 80) -> list[dict[str, Any]]:
        where, args = ["1"], []
        if steamid:
            where.append("e.steamid = ?")
            args.append(steamid)
        if friends_of:  # 某个目标和他现在的好友
            where.append("(e.steamid = ? OR e.steamid IN (SELECT friend FROM friend_edges WHERE steamid = ? AND removed_at IS NULL))")
            args += [friends_of, friends_of]
        if kinds:
            names = kinds.split(",")
            where.append(f"e.kind IN ({','.join('?' * len(names))})")
            args += names
        if before:
            try:
                at, last = before.split("_")
                args += [float(at), int(last)]
            except ValueError:
                raise HTTPException(400, "分页参数不对") from None
            where.append("(e.at, e.id) < (?, ?)")
        rows = con.execute(
            f"""SELECT e.*, p.name, p.avatar, p.role FROM events e JOIN profiles p USING (steamid)
                WHERE {' AND '.join(where)} ORDER BY e.at DESC, e.id DESC LIMIT ?""", (*args, limit)).fetchall()
        people = {r["steamid"]: r for r in con.execute("SELECT steamid, name, avatar FROM profiles")}
        out = []
        for r in rows:
            data = json.loads(r["data"])
            appid = data.get("appid") or data.get("new_id") or data.get("old_id")
            if appid and str(appid).isdigit() and (g := con.execute("SELECT * FROM games WHERE appid = ?", (int(appid),)).fetchone()):
                data |= {"icon": g["icon"], "icon_appid": g["appid"], "game": data.get("game") or g["name"]}
            if "friend" in data:
                known = people.get(data["friend"])
                data["friend_name"], data["friend_avatar"] = (known["name"] or data["friend"], known["avatar"]) if known else (data["friend"], None)
            if r["kind"].startswith("group_") and (g := con.execute("SELECT * FROM groups WHERE gid = ?", (data["item"],)).fetchone()):
                data["name"] = g["name"]
            out.append({"id": r["id"], "steamid": r["steamid"], "name": r["name"], "avatar": r["avatar"], "role": r["role"],
                        "kind": r["kind"], "at": r["at"], "data": data})
        return out

    @app.get("/api/profiles/{steamid}")
    async def profile(steamid: str) -> dict[str, Any]:
        p = dict(profile_or_404(steamid))
        p["bans"] = json.loads(p["bans"]) if p["bans"] else None
        now = time.time()  # 图表配色跟着游戏走：最近 90 天玩得最多的 7 个，按编号固定
        p["palette"] = sorted(g["appid"] for g in play_stats(con, steamid, now, 90, ZoneInfo("UTC"))["games"][:7])
        p["cs2"] = bool(con.execute("SELECT 1 FROM cs2_log WHERE steamid = ? LIMIT 1", (steamid,)).fetchone())
        p["look"] = json.loads(p["look"]) if p["look"] else None
        p["tags"] = json.loads(p["tags"])
        p["aliases"] = json.loads(p["aliases"]) if p["aliases"] else []
        p["friends"] = con.execute("SELECT COUNT(*) FROM friend_edges WHERE steamid = ? AND removed_at IS NULL", (steamid,)).fetchone()[0]
        p["counts"] = dict(con.execute(
            "SELECT kind, COUNT(*) FROM items WHERE steamid = ? AND removed_at IS NULL GROUP BY kind", (steamid,)).fetchall())
        p["synced"] = dict(con.execute("SELECT kind, at FROM item_syncs WHERE steamid = ?", (steamid,)).fetchall())
        p["achievements"] = con.execute("SELECT COUNT(*) FROM achievements WHERE steamid = ?", (steamid,)).fetchone()[0]
        p["tracked_since"] = con.execute("SELECT MIN(started_at) FROM presence_spans WHERE steamid = ?", (steamid,)).fetchone()[0]
        return p

    @app.post("/api/profiles/{steamid}/load")
    async def load_view(steamid: str, section: Annotated[Literal["profile", "achievements", "items"], Body(embed=True)]) -> dict[str, bool]:
        """打开好友页面时才读这一页的内容；还没读完时前端过几秒再来问。"""
        profile_or_404(steamid)
        return {"busy": collector.view(steamid, section)}

    @app.get("/api/profiles/{steamid}/timeline")
    async def timeline(steamid: str, days: Annotated[int, Query(ge=1, le=60)] = 7) -> dict[str, Any]:
        profile_or_404(steamid)
        now = time.time()
        since = now - (days + 1) * 86400  # 多给一天，前端按浏览器时区切日
        spans = [{"start": max(r.started_at, since), "end": r.ended_at, "state": r.state, "game": r.game_name, "appid": r.game_id}
                 for r in presence(con, steamid, since, now)]
        hidden = [{**h.to_dict(), "start": max(h.start, since)} for h in hidden_play(con, steamid, since, now)]
        return {"now": now, "spans": spans, "hidden": hidden}

    @app.get("/api/profiles/{steamid}/games")
    async def games(steamid: str) -> list[dict[str, Any]]:
        profile_or_404(steamid)
        return [dict(r) for r in con.execute(
            """SELECT l.appid, g.name, g.icon, l.minutes, l.last_played, l.minutes - l.base AS gained,
                 c.total AS ach_total, (SELECT COUNT(*) FROM achievements a WHERE a.steamid = ?1 AND a.appid = l.appid) AS ach_done
               FROM (SELECT appid, minutes, last_played, MAX(at),
                       (SELECT minutes FROM playtime_log f WHERE f.steamid = ?1 AND f.appid = p.appid ORDER BY at LIMIT 1) AS base
                     FROM playtime_log p WHERE steamid = ?1 GROUP BY appid) l
               LEFT JOIN games g USING (appid) LEFT JOIN achievement_checks c ON c.steamid = ?1 AND c.appid = l.appid
               ORDER BY l.last_played DESC, l.minutes DESC""", (steamid,))]

    @app.get("/api/profiles/{steamid}/achievements")
    async def achievements(steamid: str, page: Annotated[int, Query(ge=1, le=10000)] = 1) -> dict[str, Any]:
        """一页 200 个，新的在前。"""
        profile_or_404(steamid)
        rows = con.execute(
            """SELECT a.appid, a.api, a.name, a.description, a.unlocked_at, g.name AS game, g.icon FROM achievements a
               LEFT JOIN games g USING (appid) WHERE a.steamid = ? ORDER BY a.unlocked_at DESC, a.appid, a.api LIMIT 200 OFFSET ?""",
            (steamid, (page - 1) * 200))
        return {"total": con.execute("SELECT COUNT(*) FROM achievements WHERE steamid = ?", (steamid,)).fetchone()[0],
                "items": [dict(r) for r in rows]}

    @app.get("/api/profiles/{steamid}/cs2")
    async def cs2(steamid: str) -> dict[str, Any]:
        raw = json.loads(profile_or_404(steamid)["cs2"] or "{}")
        row = con.execute("SELECT at, stats FROM cs2_log WHERE steamid = ? ORDER BY at DESC LIMIT 1", (steamid,)).fetchone()
        recent = con.execute("SELECT id, at, data FROM events WHERE steamid = ? AND kind = 'cs2' ORDER BY at DESC LIMIT 100", (steamid,))
        weapons = [{"id": w, "kills": n, "shots": raw[f"total_shots_{w}"], "hits": raw.get(f"total_hits_{w}", 0)}
                   for k, n in raw.items() if (w := k.removeprefix("total_kills_")) != k and n and f"total_shots_{w}" in raw]
        maps = [{"id": m, "rounds": n, "wins": raw.get(f"total_wins_map_{m}", 0)}
                for k, n in raw.items() if (m := k.removeprefix("total_rounds_map_")) != k and n]
        last = {k: raw.get(f"last_match_{k}", 0) for k in ("kills", "deaths", "mvps", "damage", "rounds", "wins")}
        return {"weapons": sorted(weapons, key=lambda w: -w["kills"])[:10], "maps": sorted(maps, key=lambda m: -m["rounds"])[:10],
                "last": last if last["rounds"] else None, "at": row["at"] if row else None, "total": json.loads(row["stats"]) if row else None,
                "recent": [{"id": r["id"], "at": r["at"], **json.loads(r["data"])} for r in recent]}

    @app.get("/api/profiles/{steamid}/items")
    async def items(steamid: str) -> list[dict[str, Any]]:
        profile_or_404(steamid)
        out = []
        for r in con.execute(
            """SELECT i.*, g.name AS group_name, g.url AS group_url, g.avatar AS group_avatar FROM items i
               LEFT JOIN groups g ON i.kind = 'group' AND g.gid = i.item_id
               WHERE i.steamid = ? AND i.kind NOT IN ('badge', 'game') ORDER BY COALESCE(i.at, i.first_seen) DESC, i.item_id DESC""", (steamid,)):
            data = json.loads(r["data"])
            if r["kind"] == "group":
                data = {"name": r["group_name"], "url": r["group_url"], "avatar": r["group_avatar"]}
            elif data.get("appid") and (g := con.execute("SELECT name, icon FROM games WHERE appid = ?", (data["appid"],)).fetchone()):
                data |= {"game": g["name"], "icon": g["icon"]}
            out.append({"kind": r["kind"], "id": r["item_id"], "at": r["at"], "first_seen": r["first_seen"],
                        "removed_at": r["removed_at"], "data": data})
        return out

    @app.get("/api/profiles/{steamid}/partners")
    async def partner_list(steamid: str) -> list[dict[str, Any]]:
        profile_or_404(steamid)
        return together(steamid)

    @app.get("/api/profiles/{steamid}/friends")
    async def friends(steamid: str) -> list[dict[str, Any]]:
        profile_or_404(steamid)
        played = {p["steamid"]: p for p in together(steamid)}
        return [{**dict(r), "tags": json.loads(r["tags"]), "together": round(played[r["steamid"]]["seconds"]) if r["steamid"] in played else 0,
                 "tier": played[r["steamid"]]["tier"] if r["steamid"] in played else None} for r in con.execute(
            """SELECT e.friend AS steamid, p.name, p.avatar, e.since, e.removed_at, p.friends_public, p.tags, p.note,
                 (SELECT COUNT(*) FROM friend_edges x JOIN friend_edges y ON y.steamid = ?1 AND y.friend = x.friend AND y.removed_at IS NULL
                  WHERE x.steamid = e.friend AND x.removed_at IS NULL) AS mutual
               FROM friend_edges e JOIN profiles p ON p.steamid = e.friend WHERE e.steamid = ?1
               ORDER BY e.removed_at IS NOT NULL, e.since DESC""", (steamid,))]

    # ---- 管理 ----
    @app.post("/api/key")
    async def set_key(key: Annotated[str, Body(embed=True, max_length=100)]) -> dict[str, bool]:
        """先向 Steam 验证，通过才保存。"""
        key = key.strip()
        if collector.cfg.key_from_env:
            raise HTTPException(409, "Key 写在 .env 里，请到那里修改")
        if not re.fullmatch(r"[0-9A-Fa-f]{32}", key):
            raise HTTPException(400, "Steam API Key 应该是 32 位的数字和字母")
        probe = SteamClient(key, transport=collector.client.transport)
        try:
            await probe.summaries([PROBE_ID])
        except InvalidKey as exc:
            raise HTTPException(400, str(exc)) from None
        except SteamError as exc:
            raise HTTPException(502, f"暂时无法向 Steam 验证：{exc}") from None
        finally:
            await probe.close()
        config.write_secret(collector.cfg.key_path, key)
        collector.client.set_key(key)
        collector.error = None
        collector.wake.set()
        return {"ok": True}

    @app.post("/api/targets")
    async def add_target(target: Annotated[str, Body(embed=True, max_length=200)]) -> dict[str, str]:
        try:
            steamid = await collector.client.resolve(target)
        except TargetNotFound as exc:
            raise HTTPException(404, str(exc)) from None
        except SteamError as exc:
            raise HTTPException(502, str(exc)) from None
        collector.add_target(steamid)
        return {"steamid": steamid}

    @app.delete("/api/targets/{steamid}")
    async def remove_target(steamid: str) -> dict[str, bool]:
        if profile_or_404(steamid)["role"] != "target":
            raise HTTPException(400, "这个账号不是目标")
        collector.remove_target(steamid)
        return {"ok": True}

    @app.get("/api/status")
    async def status() -> dict[str, Any]:
        now = time.time()
        return {
            "now": now, "last_poll": collector.last_poll, "error": collector.error if collector.client.has_key else None,
            "key": collector.client.has_key, "key_from_env": collector.cfg.key_from_env,
            "leetify_key": leetify.has_key, "leetify_key_from_env": collector.cfg.leetify_key_from_env,
            "calls": collector.calls_today(), "soft_limit": collector.cfg.soft_limit, "hard_limit": collector.cfg.hard_limit,
            "paused_until": collector.paused_until if collector.paused_until > now else None,
            "library_limited": collector.limited.get("library", (0, 0))[0] > now,
            "recent_limited": collector.limited.get("recent", (0, 0))[0] > now,
            "community_paused_until": collector.community_paused_until if collector.community_paused_until > now else None,
            "jobs": [dict(r) for r in con.execute(
                """SELECT kind, COUNT(*) AS total, SUM(failures > 0) AS failing, MIN(due_at) AS next FROM jobs
                   JOIN profiles USING (steamid) WHERE active GROUP BY kind""")],
        }

    extras.register(app, collector, profile_or_404, together)
    leetify_routes.register(app, collector, leetify, profile_or_404)

    # ---- 前端 ----
    if dist.is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"))
        files = {f.name for f in dist.iterdir() if f.is_file()}

        @app.get("/{path:path}")
        async def spa(path: str) -> Response:
            if path.startswith("api/"):
                raise HTTPException(404)
            return FileResponse(dist / path if path in files else dist / "index.html")

    return app


def serve(host: str, port: int) -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    cfg = config.load()
    con = db.connect(cfg.db_path)
    with db.exclusive(cfg.data_dir):
        collector = Collector(con, SteamClient(cfg.api_key), cfg, community=CommunityClient())
        app = create_app(collector, Auth(con, cfg.data_dir))
        log.info("SteamX 已启动，监听 %s:%s", host, port)
        uvicorn.run(app, host=host, port=port, log_level="warning", access_log=False, server_header=False)
