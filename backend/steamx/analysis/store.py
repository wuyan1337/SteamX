"""从数据库取数据，交给纯函数做推断。"""
from __future__ import annotations

import sqlite3
from dataclasses import replace
from typing import Any

from ..models import PresenceRow
from .hidden import COVER_GAP, LAG, HiddenPlay, detect_hidden_play
from .together import Span, combine, lobby_spans, same_game_spans

NEAR = 15 * 60  # 开始或结束相差在此以内，视为“一起进出”
SQL_PRESENCE = "SELECT * FROM presence_spans WHERE steamid = ? AND ended_at > ? AND started_at < ? ORDER BY started_at"


def presence(con: sqlite3.Connection, steamid: str, since: float, until: float) -> list[PresenceRow]:
    return [
        PresenceRow(r["id"], steamid, r["state"], r["game_id"], r["game_name"], None, r["started_at"], r["ended_at"], bool(r["is_open"]))
        for r in con.execute(SQL_PRESENCE, (steamid, since, until))
    ]


def hidden_play(con: sqlite3.Connection, steamid: str, since: float, until: float) -> list[HiddenPlay]:
    lo = since - LAG - 86400
    # 每个游戏带上窗口之前的最后一条，才能算出窗口内的第一次增长
    samples = [dict(r) for r in con.execute(
        """SELECT appid, at, minutes, last_played FROM playtime_log p WHERE steamid = ? AND at <= ? AND at >= COALESCE(
             (SELECT MAX(at) FROM playtime_log WHERE steamid = p.steamid AND appid = p.appid AND at < ?), 0)""",
        (steamid, until, lo))]
    checks = [r[0] for r in con.execute(
        """SELECT at FROM library_checks WHERE steamid = ? AND at <= ? AND at >= COALESCE(
             (SELECT MAX(at) FROM library_checks WHERE steamid = ? AND at < ?), 0)""", (steamid, until, steamid, lo))]
    apps = {s["appid"] for s in samples}
    names = {r["appid"]: r["name"] for r in con.execute("SELECT appid, name FROM games") if r["appid"] in apps}
    unlocks = [(f"{r['appid']}:{r['api']}", r["unlocked_at"]) for r in con.execute(
        "SELECT appid, api, unlocked_at FROM achievements WHERE steamid = ? AND unlocked_at BETWEEN ? AND ?", (steamid, lo, until))]
    played = [(f"{s['appid']}:{s['last_played']}", s["last_played"]) for s in samples if s["last_played"]]
    rows = presence(con, steamid, lo, until)
    if rows and rows[-1].is_open and until - rows[-1].ended_at <= COVER_GAP:
        rows[-1] = replace(rows[-1], ended_at=until)  # 状态每分钟才采一次，最后一次采样之后视为没变
    found = detect_hidden_play(rows, samples, checks, unlocks, played, names)
    return [h for h in found if h.end > since]


def _tier(span: Span, a: list[PresenceRow], b: list[PresenceRow]) -> str:
    if span.confirmed:
        return "very_likely"

    def edges(rows: list[PresenceRow]) -> list[tuple[float, float]]:
        return [(r.started_at, r.ended_at) for r in rows if r.game_name == span.game and r.ended_at > span.start and r.started_at < span.end]

    ea, eb = edges(a), edges(b)
    close = ea and eb and (abs(ea[0][0] - eb[0][0]) <= NEAR or abs(ea[-1][1] - eb[-1][1]) <= NEAR)
    return "likely" if close else "clue"


def _clip(rows: list[PresenceRow], since: float, until: float) -> list[PresenceRow]:
    cut = [replace(r, started_at=max(r.started_at, since), ended_at=min(r.ended_at, until)) for r in rows]
    return [r for r in cut if r.ended_at > r.started_at]


def partners(con: sqlite3.Connection, steamid: str, since: float, until: float) -> list[dict[str, Any]]:
    """可能一起玩的好友，每段都带依据等级。隐身推断的时段不参与。"""
    friends = con.execute(
        """SELECT DISTINCT p.steamid, p.name, p.avatar FROM profiles p JOIN friend_edges e
           ON (e.steamid = ? AND e.friend = p.steamid) OR (e.friend = ? AND e.steamid = p.steamid) WHERE e.removed_at IS NULL""",
        (steamid, steamid)).fetchall()
    sightings: dict[str, list[dict[str, Any]]] = {}
    for r in con.execute(
        "SELECT * FROM presence_spans WHERE (lobby IS NOT NULL OR server IS NOT NULL) AND ended_at > ? AND started_at < ?", (since, until)):
        sightings.setdefault(r["steamid"], []).append({"steamid": r["steamid"], "lobby": r["lobby"], "server": r["server"],
                                                       "game": r["game_name"], "start": max(r["started_at"], since), "end": min(r["ended_at"], until)})
    mine, out = _clip(presence(con, steamid, since, until), since, until), []
    if not any(r.game_id for r in mine):
        return []
    for f in friends:
        rows = _clip(presence(con, f["steamid"], since, until), since, until)
        seen = sightings.get(steamid, []) + sightings.get(f["steamid"], [])
        spans = combine(same_game_spans(mine, rows) + lobby_spans(seen, steamid, f["steamid"]))
        if not spans:
            continue
        items = [{"start": s.start, "end": s.end, "game": s.game, "tier": _tier(s, mine, rows)} for s in spans]
        best = min(items, key=lambda i: ("very_likely", "likely", "clue").index(i["tier"]))["tier"]
        out.append({"steamid": f["steamid"], "name": f["name"], "avatar": f["avatar"], "tier": best,
                    "seconds": sum(s.seconds for s, i in zip(spans, items, strict=True) if i["tier"] != "clue"), "spans": items[-50:][::-1]})
    return sorted(out, key=lambda p: (("very_likely", "likely", "clue").index(p["tier"]), -p["seconds"]))
