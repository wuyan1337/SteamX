"""用虚构数据启动网页，不访问 Steam。用法：uv run python scripts/demo.py [端口]，密码 demo-password"""
import asyncio
import json
import random
import sys
import tempfile
import time
from pathlib import Path

import uvicorn
from argon2 import PasswordHasher
from steamx import db
from steamx.collector.engine import VIEWS, Collector
from steamx.config import Settings
from steamx.steam.api import SteamClient
from steamx.steam.community import Item, Page
from steamx.steam.leetify import LeetifyClient
from steamx.web.app import create_app
from steamx.web.auth import Auth

NOW, H, D = time.time(), 3600, 86400
rnd = random.Random(7)
GAMES = {730: "Counter-Strike 2", 105600: "Terraria", 438100: "VRChat", 359550: "Tom Clancy's Rainbow Six Siege", 570: "Dota 2",
         1245620: "ELDEN RING", 413150: "Stardew Valley", 252490: "Rust"}
sid = lambda n: str(76561198000001000 + n)
NAMES = ["小林", "Kestrel", "夜航船", "Mochi", "一个名字特别特别长的好友用来测试换行和截断", "arden", "二毛", "Pixel", "鲸落", "Otis", "Juno", "北极星"]
tmp = Path(tempfile.mkdtemp(prefix="steamx-demo-"))
con = db.connect(tmp / "demo.sqlite3")
c = Collector(con, SteamClient("demo"), Settings(api_key="demo", data_dir=tmp))
A = sid(0)


def event(steamid, kind, at, **data):
    con.execute("INSERT INTO events (steamid, kind, at, data) VALUES (?, ?, ?, ?)", (steamid, kind, at, json.dumps(data)))


def span(steamid, state, a, b, app=None):
    con.execute("INSERT INTO presence_spans (steamid, state, game_id, game_name, started_at, ended_at, is_open) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (steamid, state, app and str(app), app and GAMES[app], a, b, b >= NOW - 1))


con.executemany("INSERT INTO games (appid, name) VALUES (?, ?)", GAMES.items())
c.add_target(A)
for i in range(1, len(NAMES)):
    c._ensure_profile(sid(i), "friend")
    con.execute("INSERT INTO friend_edges (steamid, friend, since, first_seen) VALUES (?, ?, ?, 0)", (A, sid(i), int(NOW - i * 40 * D)))
for i, name in enumerate(NAMES):
    con.execute("UPDATE profiles SET name = ?, visibility = ?, friends_public = ?, playtime_public = 1, last_seen_active = ? WHERE steamid = ?",
                (name, 1 if i == 9 else 3, i != 5, NOW - i * 5 * H, sid(i)))
con.execute("UPDATE profiles SET level = 57, summary = '周末固定开黑', bans = ? WHERE steamid = ?",
            (json.dumps({"NumberOfVACBans": 0, "NumberOfGameBans": 1, "EconomyBan": "none"}), A))
START = NOW - 9 * D
events = []
for i in range(len(NAMES)):
    if i == 9:
        continue
    t = START
    while t < NOW:
        off = min(NOW, t + rnd.uniform(6, 14) * H)
        span(sid(i), 0, t, off)
        t = off
        if t >= NOW:
            break
        app = rnd.choice(list(GAMES)[: 8 if i else 5])
        idle = min(NOW, t + rnd.uniform(0.1, 1) * H)
        play = min(NOW, idle + rnd.uniform(0.5, 4) * H)
        span(sid(i), 1, t, idle)
        events.append((sid(i), "online", t, {}))
        if play > idle:
            span(sid(i), 1, idle, play, app)
            events.append((sid(i), "game", idle, {"old": None, "new": GAMES[app], "new_id": str(app)}))
        t = play
        if t < NOW:
            events.append((sid(i), "game", t, {"old": GAMES[app], "new": None, "old_id": str(app)}))
            events.append((sid(i), "offline", t, {}))
# 目标与好友一起进出的一局、一段隐身、一段没有监控
gap = NOW - 3.3 * D
con.execute("DELETE FROM presence_spans WHERE steamid = ? AND started_at > ?", (A, NOW - 4 * D))
span(A, 0, NOW - 4 * D, gap)
span(A, 0, gap + 9 * H, NOW - 3 * H)
span(A, 1, NOW - 3 * H, NOW - 2.8 * H)
span(A, 1, NOW - 2.8 * H, NOW, 730)
con.execute("DELETE FROM presence_spans WHERE steamid = ? AND ended_at > ?", (sid(1), NOW - 4 * H))
span(sid(1), 1, NOW - 2.75 * H, NOW, 730)
for i in range(1, 9 * 48):
    con.execute("INSERT INTO library_checks VALUES (?, ?)", (A, START + i * 1800))
for n, app in enumerate(GAMES):
    con.execute("INSERT INTO playtime_log VALUES (?, ?, ?, ?, ?)", (A, app, START + 1800, 90000 // (n + 1) ** 2, int(START - n * D)))
    con.execute("INSERT INTO achievement_checks VALUES (?, ?, ?, ?)", (A, app, NOW, 40))
k0 = int((NOW - 1.6 * D - START) / 1800)
for k in range(5):
    con.execute("INSERT INTO playtime_log VALUES (?, 438100, ?, ?, ?)", (A, START + (k0 + k) * 1800, 10000 + 30 * k, int(START + (k0 + k) * 1800 - 60)))
events += [
    (A, "hidden", NOW - 1.5 * D, {"appid": 438100, "game": "VRChat", "start": NOW - 1.6 * D, "end": NOW - 1.5 * D, "strong": True}),
    (sid(4), "hidden", NOW - 0.1 * H, {"appid": 413150, "game": "Stardew Valley", "start": NOW - 0.6 * H, "end": NOW - 0.1 * H, "strong": False,
                                       "margin": 100, "open": True}),
    (A, "achievement", NOW - 2 * H, {"appid": 730, "name": "全新的开始", "description": "完成第一场比赛", "unlocked_at": NOW - 2 * H}),
    (A, "comment_added", NOW - 5 * H, {"item": "1", "author": "Kestrel", "text": "昨晚那把太离谱了\n下次再来"}),
    (A, "friend_added", NOW - 26 * H, {"friend": sid(3), "since": 0}),
    (A, "friend_removed", NOW - 30 * H, {"friend": sid(4), "since": 0}),
    (A, "level", NOW - 50 * H, {"old": 56, "new": 57}),
    (A, "profile", NOW - 52 * H, {"field": "name", "old": "林", "new": "小林"}),
]
CS2 = {"kills": 25, "deaths": 19, "headshots": 11, "mvps": 4, "damage": 3100, "rounds": 41, "round_wins": 24, "matches": 2, "match_wins": 1}
events += [
    (A, "cs2", NOW - 0.4 * H, {"appid": 730, "unseen": False, **CS2}), (A, "cs2", NOW - 28 * H, {"appid": 730, "unseen": True, **CS2, "matches": 0}),
    (A, "game_added", NOW - 4 * H, {"item": "252490", "appid": 252490}), (A, "game_removed", NOW - 31 * H, {"item": "570", "appid": 570}),
    (A, "wishlist_added", NOW - 4.5 * H, {"item": "413150", "appid": 413150}), (A, "wishlist_removed", NOW - 32 * H, {"item": "570", "appid": 570}),
    (A, "look", NOW - 7 * H, {"changes": [{"slot": "avatar_frame", "old": {"name": "黑灰细框"}, "new": {"name": "粉红猫掌"}},
                                          {"slot": "showcases", "old": [], "new": []}, {"slot": "theme", "old": "SteamDeck", "new": "GameProfile"}]}),
]
con.execute("INSERT INTO cs2_log VALUES (?, ?, ?)", (A, NOW, json.dumps({**CS2, "kills": 17737, "deaths": 13363, "headshots": 8900, "mvps": 4735,
                                                                          "matches": 959, "match_wins": 574})))
con.execute("UPDATE profiles SET cs2 = ? WHERE steamid = ?", (json.dumps({
    "last_match_rounds": 15, "last_match_wins": 9, "last_match_kills": 18, "last_match_deaths": 11, "last_match_mvps": 4, "last_match_damage": 2140,
    **{f"total_{k}_{w}": n // d for w, n in (("ak47", 3231), ("awp", 2572), ("m4a1", 2260), ("deagle", 1063)) for k, d in (("kills", 1), ("shots", .1), ("hits", .4))},
    **{f"total_{k}_map_{m}": n // d for m, n in (("de_dust2", 3360), ("de_inferno", 2029), ("de_nuke", 471)) for k, d in (("rounds", 1), ("wins", 2))}}), A))
con.execute("UPDATE profiles SET look = ? WHERE steamid = ?", (json.dumps({"profile_background": {"name": "Classroom"}, "avatar_frame": {"name": "粉红猫掌"},
                                                                          "showcases": [{"type": 13}, {"type": 6}]}), A))
for e in sorted(events, key=lambda e: e[2]):
    event(e[0], e[1], e[2], **e[3])
for n in range(12):
    con.execute("INSERT INTO achievements VALUES (?, ?, ?, ?, ?, ?)", (A, list(GAMES)[n % 4], f"a{n}", f"成就 {n + 1}", "一段说明文字", int(NOW - n * D)))
c._sync_items(A, "comment", Page([Item("1", NOW - 30 * H, {"author": "Mochi", "author_id": sid(4), "text": "周末还打吗 <3"})], True))
c._sync_items(A, "review", Page([Item("105600", None, {"appid": 105600, "recommended": True, "text": "玩了三遍还想玩", "hours": "300"})], True))
c._sync_items(A, "wishlist", Page([Item(str(a), NOW - a * 100, {"appid": a}) for a in (413150, 252490, 1245620)], True))
c._sync_items(A, "group", Page([Item("1", None, {}), Item("2", None, {})], True))
con.execute("INSERT INTO groups VALUES ('1', '周末开黑小队', 'x', NULL)")
# 一位打开过页面的好友，一位正在读的
for n in range(5):
    con.execute("INSERT INTO achievements VALUES (?, 105600, ?, ?, '一段说明文字', ?)", (sid(1), f"b{n}", f"好友成就 {n + 1}", int(NOW - n * 3 * D)))
con.execute("UPDATE profiles SET level = 23 WHERE steamid = ?", (sid(1),))
c._sync_items(sid(1), "wishlist", Page([Item("413150", NOW - 9 * D, {"appid": 413150})], True))
con.executemany("INSERT INTO views VALUES (?, ?, ?)", [(sid(1), k, NOW + D) for kinds in VIEWS.values() for k in kinds])
# 谁和谁互相认识
for ring in ((1, 2, 3, 4), (5, 6, 7, 8), (10, 11, 3)):
    for x in ring:
        for y in ring:
            if x != y:
                con.execute("INSERT OR IGNORE INTO friend_edges (steamid, friend, since, first_seen) VALUES (?, ?, 0, 0)", (sid(x), sid(y)))
for i in range(1, len(NAMES)):
    con.execute("INSERT INTO playtime_log VALUES (?, ?, ?, ?, NULL)", (sid(i), list(GAMES)[i % 8], NOW - 40 * D, 5000))
    con.execute("INSERT INTO playtime_log VALUES (?, ?, ?, ?, NULL)", (sid(i), list(GAMES)[i % 8], NOW - H, 5000 + 1700 // i))
con.execute("UPDATE profiles SET tags = ?, note = ? WHERE steamid = ?", (json.dumps(["同学"], ensure_ascii=False), "周末常一起玩", sid(1)))
for n in range(6):
    event(A, "badge_added", NOW - 6 * H - n, item=str(n), appid=list(GAMES)[n], level=1, past=True)
leetify = LeetifyClient("demo-key-0000")
matches, ranks = [], []
for n in range(46):
    source, rank = [("perfect_world_arena", 2062), ("matchmaking", 14500 - n * 40), ("matchmaking_competitive", 14), ("faceit", 6), ("matchmaking_wingman", 12)][n % 5]
    own, other = [(13, 8), (13, 9), (8, 13), (12, 12)][n % 4]
    mates = [(0, 2), *((i, 2) for i in rnd.sample(range(1, 8), 4)), *((900 + n * 5 + i, 3) for i in range(5))]
    when = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(NOW - n * 9 * H))
    matches.append({"id": f"demo-{n}", "finished_at": when, "data_source": source, "map_name": ["de_mirage", "de_dust2", "de_inferno", "de_nuke"][n % 4],
                    "team_scores": [{"team_number": 2, "score": own}, {"team_number": 3, "score": other}],
                    "stats": [{"steam64_id": sid(i), "name": NAMES[i] if i < 9 else f"路人{i}", "initial_team_number": team, "total_kills": 22 - n % 9, "total_deaths": 14 + n % 5,
                               "total_assists": 5, "total_hs_kills": 10, "dpr": 91.4 - n, "leetify_rating": 0.0418 - n * 0.003} for i, team in mates]})
    ranks.append({"id": f"demo-{n}", "rank": rank})
leetify.store(f"/v3/profile/matches?steam64_id={A}", matches)
leetify.store(f"/v3/profile?steam64_id={A}", {
    "winrate": 0.56, "total_matches": 312, "recent_matches": ranks, "rating": {"aim": 63.2, "utility": 44.1}, "stats": {"accuracy_head": 18.02, "reaction_time_ms": 612, "preaim": 8.41},
    "ranks": {"premier": 14500, "faceit": 6, "faceit_elo": 1180, "wingman": 12}})
c.client.summaries = lambda ids: asyncio.sleep(0, {})
auth = Auth(con, tmp)
con.execute("UPDATE auth SET password = ?", (PasswordHasher().hash("demo-password"),))
c.last_poll = NOW
uvicorn.run(create_app(c, auth, collect=False, leetify=leetify), host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8891, log_level="warning")
