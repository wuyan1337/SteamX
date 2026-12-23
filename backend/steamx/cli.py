"""命令行：check 验证接口，add/remove/status 管理名单，run 常驻采集。"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import datetime

from . import config, db
from .collector.engine import Collector
from .steam.api import SteamClient, SteamError
from .steam.community import CommunityClient


def _yes(ok: object) -> str:
    return "有" if ok else "无"


async def check(client: SteamClient, target: str) -> None:
    sid = await client.resolve(target)
    p = (await client.summaries([sid])).get(sid, {})
    print(f"资料公开：{p.get('communityvisibilitystate') == 3}；状态：{p.get('personastate')}；游戏：{p.get('gameextrainfo') or '无'}")
    print(f"房间标识：{_yes(p.get('lobbysteamid'))}；服务器标识：{_yes(p.get('gameserversteamid') or p.get('gameserverip'))}")
    friends = await client.friends(sid)
    print("好友列表：未公开" if friends is None else f"好友列表：{len(friends)} 人")
    games = await client.owned_games(sid)
    if games is None:
        print("游戏库：未公开")
        return
    print(f"游戏库：{len(games)} 个；有时长 {sum(bool(g.get('playtime_forever')) for g in games)} 个；"
          f"有最近游玩时间 {sum(bool(g.get('rtime_last_played')) for g in games)} 个")
    for g in sorted(games, key=lambda g: g.get("rtime_last_played", 0), reverse=True)[:5]:
        at = datetime.fromtimestamp(g.get("rtime_last_played", 0)).strftime("%m-%d %H:%M") if g.get("rtime_last_played") else "未公开"
        print(f"  {g.get('name')}：总计 {g.get('playtime_forever', 0)} 分钟，最近 {at}")


async def amain(args: argparse.Namespace) -> None:
    cfg = config.load()
    if args.cmd == "reset-password":
        from .web.auth import Auth

        print(f"新密码：{Auth(db.connect(cfg.db_path), cfg.data_dir).reset()}")
        return
    client = SteamClient(cfg.api_key)
    try:
        if args.cmd == "check":
            return await check(client, args.target)
        con = db.connect(cfg.db_path)
        collector = Collector(con, client, cfg, community=CommunityClient())
        if args.cmd == "add":
            sid = await client.resolve(args.target)
            collector.add_target(sid)
            print(f"已添加 {sid}")
        elif args.cmd == "remove":
            collector.remove_target(await client.resolve(args.target))
            print("已移除")
        elif args.cmd == "status":
            for r in con.execute("SELECT role, active, COUNT(*) n FROM profiles GROUP BY 1, 2"):
                print(f"{r['role']} {'监控中' if r['active'] else '已停止'}：{r['n']}")
            print(f"今日请求（UTC）：{collector.calls_today()}")
        else:
            with db.exclusive(cfg.data_dir):
                await collector.run()
    finally:
        await client.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(prog="steamx")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("check", "add", "remove"):
        sub.add_parser(name).add_argument("target", help="主页链接、自定义名或 SteamID")
    sub.add_parser("status")
    sub.add_parser("reset-password", help="忘记网页密码时，生成新的随机密码")
    sub.add_parser("run", help="只采集，不开网页")
    serve = sub.add_parser("serve", help="采集 + 网页")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8890)
    if (args := parser.parse_args()).cmd == "serve":
        from .web.app import serve as run_server

        return run_server(args.host, args.port)
    try:
        asyncio.run(amain(args))
    except* KeyboardInterrupt:
        pass
    except* SteamError as group:
        print(group.exceptions[0], file=sys.stderr)
        sys.exit(1)
