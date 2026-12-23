"""游玩统计：每天每个游戏多久、游戏排行、好友排行。"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from .store import hidden_play, presence

GAP = 180


def _days(since: datetime, count: int) -> list[tuple[str, float, float]]:
    out = []
    for i in range(count):
        day = since + timedelta(days=i)
        out.append((day.strftime("%Y-%m-%d"), day.timestamp(), (day + timedelta(days=1)).timestamp()))
    return out


def play_stats(con: sqlite3.Connection, steamid: str, now: float, days: int, tz: ZoneInfo) -> dict[str, Any]:
    today = datetime.fromtimestamp(now, tz).replace(hour=0, minute=0, second=0, microsecond=0)
    calendar = _days(today - timedelta(days=days - 1), days)
    lo = calendar[0][1]
    rows = presence(con, steamid, lo, now)
    play = [(r.started_at, r.ended_at, int(r.game_id), False) for r in rows if r.game_id and r.game_id.isdigit()]
    play += [(h.start, h.end, h.appid, True) for h in hidden_play(con, steamid, lo, now) if h.appid]
    seconds: dict[tuple[str, int], float] = defaultdict(float)
    hidden: dict[int, float] = defaultdict(float)
    for start, end, appid, inferred in play:
        for key, a, b in calendar:
            overlap = min(end, b) - max(start, a)
            if overlap > 0:
                seconds[key, appid] += overlap
                if inferred:
                    hidden[appid] += overlap
    first = con.execute("SELECT MIN(started_at) FROM presence_spans WHERE steamid = ?", (steamid,)).fetchone()[0]
    totals: dict[int, float] = defaultdict(float)
    for (_, appid), s in seconds.items():
        totals[appid] += s
    games = {r["appid"]: r for r in con.execute("SELECT * FROM games")}
    visible = {int(r.game_id): r.game_name for r in rows if r.game_id and r.game_id.isdigit()}
    return {
        "since": first,
        "days": [{"day": key, "tracked": first is not None and b > first, "games": {str(a): round(s) for (k, a), s in seconds.items() if k == key}}
                 for key, _, b in calendar],
        "games": [{"appid": a, "name": games[a]["name"] if a in games else visible.get(a) or str(a), "icon": games[a]["icon"] if a in games else None,
                   "seconds": round(s), "hidden": round(hidden[a]), "days": sum(1 for (_, x) in seconds if x == a)}
                  for a, s in sorted(totals.items(), key=lambda t: -t[1])],
    }


def ranking(con: sqlite3.Connection, target: str, since: float) -> list[dict[str, Any]]:
    """目标和好友的游玩排行。以 Steam 总时长的增长为准，显示离线时玩的也算在内。"""
    out = []
    for p in con.execute(
        """SELECT steamid, name, avatar, playtime_public FROM profiles WHERE steamid = ?1 OR steamid IN
             (SELECT friend FROM friend_edges WHERE steamid = ?1 AND removed_at IS NULL)""", (target,)).fetchall():
        first: dict[int, int] = {}
        last: dict[int, int] = {}
        for r in con.execute(
            """SELECT appid, minutes FROM playtime_log p WHERE steamid = ? AND at >= COALESCE(
                 (SELECT MAX(at) FROM playtime_log WHERE steamid = p.steamid AND appid = p.appid AND at <= ?), 0) ORDER BY at""",
            (p["steamid"], since)):
            first.setdefault(r["appid"], r["minutes"])
            last[r["appid"]] = r["minutes"]
        grown = {a: m - first[a] for a, m in last.items() if m > first[a]}
        top = max(grown, key=grown.__getitem__, default=None)
        game = con.execute("SELECT appid, name, icon FROM games WHERE appid = ?", (top,)).fetchone() if top else None
        out.append({"steamid": p["steamid"], "name": p["name"], "avatar": p["avatar"], "public": p["playtime_public"] != 0,
                    "minutes": sum(grown.values()), "top": dict(game) if game else None})
    return sorted(out, key=lambda p: (-p["minutes"], p["name"] or ""))
