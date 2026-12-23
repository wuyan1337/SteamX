"""命令行：check 验证接口，add/remove/status 管理名单，run 常驻采集。"""
from __future__ import annotations

import argparse
import asyncio
import fcntl
import logging
import sys
from datetime import datetime

from . import config, db
from .collector.engine import Collector
from .steam.api import SteamClient, SteamError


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
        at = datetime.fromtimestamp(g.get("rtime_last_played", 0)).strftime("%m-%d %H:%M")
        print(f"  {g.get('name')}：总计 {g.get('playtime_forever', 0)} 分钟，最近 {at}")


async def amain(args: argparse.Namespace) -> None:
    cfg = config.load()
    client = SteamClient(cfg.api_key)
    try:
        if args.cmd == "check":
            return await check(client, args.target)
        con = db.connect(cfg.db_path)
        collector = Collector(con, client, cfg)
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
            with open(cfg.data_dir / "collector.lock", "w") as lock:  # noqa: ASYNC230 启动时一次性打开
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise SystemExit("已有一个采集程序在使用这个数据库") from None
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
    sub.add_parser("run")
    try:
        asyncio.run(amain(parser.parse_args()))
    except* KeyboardInterrupt:
        pass
    except* SteamError as group:
        print(group.exceptions[0], file=sys.stderr)
        sys.exit(1)
