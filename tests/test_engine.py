"""采集引擎：用假的 Steam 传输层和虚拟时钟。"""
import asyncio
import json
from dataclasses import replace

import httpx
import pytest
from steamx import db
from steamx.collector.engine import Collector
from steamx.config import DAY, Settings
from steamx.steam.api import InvalidKey, PrivateData, RateLimited, SteamClient, SteamError

A = "76561198000000001"
T0 = 1_767_571_200.0


def sid(n):
    return str(76561198000001000 + n)


class World:
    """最小的假 Steam。"""

    def __init__(self):
        self.now = T0
        self.players, self.friends, self.games, self.bans = {}, {}, {}, {}
        self.achieved = False
        self.key = "k"
        self.private_games = set()
        self.fail = None
        self.requests = 0
        self.files: list[str] = []  # 截图
        self.cs2, self.wish, self.frame = None, {}, None
        self.shared = {}  # 借来的游戏
        self.owned_fail = self.recent_fail = None  # 只让游戏库或“最近玩过”失败
        self.refuse = set()  # 只拒绝读这些人的游戏库

    def player(self, s, **kw):
        self.players[s] = {"steamid": s, "personaname": s[-4:], "avatarfull": "a", "communityvisibilitystate": 3,
                           "personastate": 0, **kw}

    def __call__(self, req):
        self.requests += 1
        assert "key" not in req.url.params and req.headers["x-webapi-key"] == self.key
        if self.fail:
            return self.fail() if callable(self.fail) else self.fail
        q, path = req.url.params, req.url.path
        if "Summaries" in path:
            return httpx.Response(200, json={"response": {"players": [self.players[i] for i in q["steamids"].split(",") if i in self.players]}})
        if "Bans" in path:
            return httpx.Response(200, json={"players": [{"SteamId": i, "VACBanned": self.bans.get(i, False)} for i in q["steamids"].split(",")]})
        if "FriendList" in path:
            fl = self.friends.get(q["steamid"])
            if fl is None:
                return httpx.Response(401, json={})
            return httpx.Response(200, json={"friendslist": {"friends": [{"steamid": f, "friend_since": 5} for f in fl]}})
        if "Badges" in path:
            return httpx.Response(200, json={"response": {"player_level": 5, "player_xp": 9, "badges": []}})
        if "GroupList" in path:
            return httpx.Response(200, json={"response": {"success": True, "groups": []}})
        if "GetUserStatsForGame" in path:
            return httpx.Response(200, json={"playerstats": {"stats": [{"name": k, "value": v} for k, v in self.cs2.items()]}}) if self.cs2 \
                else httpx.Response(403, json={})
        if "GetWishlist" in path:
            return httpx.Response(200, json={"response": {"items": [{"appid": a, "date_added": t} for a, t in self.wish.items()]} if self.wish else {}})
        if "GetItems" in path and "Browse" in path:
            ids = [x["appid"] for x in json.loads(q["input_json"])["ids"]]
            return httpx.Response(200, json={"response": {"store_items": [{"appid": a, "success": 1, "name": f"S{a}", "assets": {}} for a in ids]}})
        if "ItemsEquipped" in path:
            frame = {"communityitemid": self.frame, "item_title": self.frame, "image_large": "items/1/x.png"} if self.frame else {}
            return httpx.Response(200, json={"response": {"profile_background": {}, "avatar_frame": frame}})
        if "ProfileCustomization" in path:
            return httpx.Response(200, json={"response": {"profile_theme": {"theme_id": "T"}}})
        if "GetUserFiles" in path:
            rows = self.files if q["filetype"] == "4" and self.players[q["steamid"]]["communityvisibilitystate"] == 3 else []
            size, page = int(q["numperpage"]), int(q["page"])
            return httpx.Response(200, json={"response": {"total": len(rows), "publishedfiledetails": [
                {"result": 1, "publishedfileid": i, "visibility": 0, "consumer_appid": 730, "time_created": 7, "title": i,
                 "preview_url": "https://images.steamusercontent.com/x/"} for i in rows[(page - 1) * size : page * size]]}})
        if "Achievements" in path:
            if q["appid"] in self.private_games:
                return httpx.Response(403, json={"playerstats": {"error": "Profile is not public", "success": False}})
            if q["appid"] == "440":
                return httpx.Response(400, json={"playerstats": {"success": False}})
            return httpx.Response(200, json={"playerstats": {"success": True, "achievements": [
                {"apiname": "A1", "achieved": int(self.achieved), "unlocktime": int(self.now), "name": "First", "description": ""},
                {"apiname": "A2", "achieved": 0, "unlocktime": 0, "name": "Second"}]}})
        games = self.games.get(q["steamid"])
        if "RecentlyPlayed" in path:
            if self.recent_fail:
                return self.recent_fail
            games = {**{a: m for a, m in (games or {}).items() if m}, **self.shared.get(q["steamid"], {})}
        elif self.owned_fail or q["steamid"] in self.refuse:
            return self.owned_fail or httpx.Response(429, json={"response": {}})
        body = {} if games is None else {"game_count": len(games), "games": [
            {"appid": a, "name": f"G{a}", "playtime_forever": m, "rtime_last_played": 0} for a, m in games.items()]}
        return httpx.Response(200, json={"response": body})


@pytest.fixture
def world():
    return World()


def make(world, path=":memory:", **cfg):
    async def nosleep(_):
        pass

    client = SteamClient("k", transport=httpx.MockTransport(world), sleep=nosleep)
    return Collector(db.connect(path), client, replace(Settings(api_key="k"), **cfg), clock=lambda: world.now)


def go(c, world, seconds, step=60):
    async def inner():
        for _ in range(int(seconds // step)):
            world.now += step
            try:
                await c.poll_presence()
            except SteamError:
                pass
            await c.run_due_jobs(limit=1000)
    asyncio.run(inner())


def kinds(c, s=A):
    """新发现的动态，不含首次读取时补录的旧内容。"""
    return [r[0] for r in c.con.execute(
        "SELECT kind FROM events WHERE steamid = ? AND json_extract(data, '$.past') IS NULL ORDER BY id", (s,))]


def past(c, s=A):
    return [tuple(r) for r in c.con.execute(
        "SELECT kind, at FROM events WHERE steamid = ? AND json_extract(data, '$.past') ORDER BY id", (s,))]


def spans(c, s=A):
    return [(r["state"], r["game_id"], r["started_at"] - T0, r["ended_at"] - T0)
            for r in c.con.execute("SELECT * FROM presence_spans WHERE steamid = ? ORDER BY id", (s,))]


def test_screenshots(world):
    c = make(world, target_screenshots=600)
    c.add_target(A)
    world.player(A)
    world.files = [str(i) for i in range(150)]  # 两页
    go(c, world, 60)
    shots = "SELECT COUNT(*) FROM items WHERE kind = 'screenshot' AND removed_at IS NULL"
    assert c.con.execute(shots).fetchone()[0] == 150 and past(c)[0] == ("screenshot_added", 7) and kinds(c) == []
    world.player(A, communityvisibilitystate=1)  # 转为私密：看不到，不是删光了
    go(c, world, 3600)
    assert "screenshot_removed" not in kinds(c)
    world.player(A)
    world.files = ["new", *world.files[1:]]
    go(c, world, 3600)
    assert [k for k in kinds(c) if "shot" in k] == ["screenshot_added", "screenshot_removed"]


def test_library_additions_and_removals(world):
    c = make(world)
    c.add_target(A)
    world.player(A)
    world.games[A] = {i: 0 for i in range(1, 41)}
    go(c, world, 1200)
    assert kinds(c) == []  # 原有的游戏只作基线
    world.games[A] = {**world.games[A], 99: 0}
    go(c, world, 1200)
    assert kinds(c) == ["game_added"]
    world.games[A] = {99: 0}  # 一下子少了四十个：多半没返回全
    go(c, world, 3600)
    assert kinds(c) == ["game_added"]
    world.games[A] = {i: 0 for i in range(1, 41)}
    go(c, world, 3600)  # 完整游戏库半小时读一次，连续两次没有才算
    assert kinds(c) == ["game_added", "game_removed"]


def test_cs2_gains(world):
    c = make(world)
    c.add_target(A)
    world.player(A)
    world.games[A] = {730: 100}
    world.cs2 = {"total_kills": 100, "total_deaths": 90, "total_matches_played": 5}
    go(c, world, 7 * 3600)
    assert kinds(c) == []
    world.cs2 = {"total_kills": 120, "total_deaths": 95, "total_matches_played": 6}
    go(c, world, 1000)
    world.cs2 = {"total_kills": 125, "total_deaths": 99, "total_matches_played": 7}
    go(c, world, 1000)  # 同一阵合成一条
    data = [json.loads(r[0]) for r in c.con.execute("SELECT data FROM events WHERE kind = 'cs2'")]
    assert len(data) == 1 and (data[0]["kills"], data[0]["deaths"], data[0]["matches"], data[0]["unseen"]) == (25, 9, 2, True)
    world.cs2 = None  # 转为未公开
    go(c, world, 7200)
    world.cs2 = {"total_kills": 1, "total_deaths": 1, "total_matches_played": 1}  # 累计值倒退只作基线
    go(c, world, 7200)
    assert kinds(c) == ["cs2"]


def test_wishlist_and_look(world):
    c = make(world)
    c.add_target(A)
    world.player(A)
    world.wish, world.frame = {10: 500, 20: 600}, "f1"
    go(c, world, 60)
    assert kinds(c) == [] and [e for e in past(c) if e[0] == "wishlist_added"] == [("wishlist_added", 500), ("wishlist_added", 600)]
    assert c.con.execute("SELECT name FROM games WHERE appid = 10").fetchone()[0] == "S10"
    saved, world.wish = world.wish, {}  # 空列表分不清是清空还是未公开
    go(c, world, 3 * 3600)
    assert kinds(c) == []
    world.wish, world.frame = {10: saved[10]}, "f2"
    go(c, world, 4 * 3600)
    assert sorted(kinds(c)) == ["look", "wishlist_removed"]
    change = json.loads(c.con.execute("SELECT data FROM events WHERE kind = 'look'").fetchone()[0])["changes"]
    assert [(x["slot"], x["old"]["name"], x["new"]["name"]) for x in change] == [("avatar_frame", "f1", "f2")]


def test_presence_merges_and_records_game(world):
    c = make(world)
    c.add_target(A)
    world.player(A)
    go(c, world, 300)
    world.player(A, personastate=1, gameid="730", gameextrainfo="CS2")
    go(c, world, 300)
    assert spans(c) == [(0, None, 60, 360), (1, "730", 360, 600)]
    assert kinds(c) == ["game", "online"]


def test_outage_is_a_gap_not_offline(world):
    c = make(world)
    c.add_target(A)
    world.player(A, personastate=1)
    go(c, world, 300)
    world.fail = httpx.Response(503)
    go(c, world, 1200)
    world.fail = None
    go(c, world, 120)
    assert spans(c) == [(1, None, 60, 300), (1, None, 1560, 1620)]
    assert kinds(c) == []


def test_private_profile_is_unknown(world):
    c = make(world)
    c.add_target(A)
    world.player(A, communityvisibilitystate=1)
    go(c, world, 300)
    assert spans(c) == []


def test_friend_removed_only_after_two_reads(world):
    c = make(world)
    c.add_target(A)
    world.friends[A] = [sid(1), sid(2)]
    go(c, world, 60)
    assert kinds(c) == []  # 首次读取只是基线
    world.friends[A] = [sid(1)]
    go(c, world, 300)
    assert "friend_removed" not in kinds(c)
    world.friends[A] = None  # 转为私密，不算删除，也不一直每分钟复查
    go(c, world, 1800)
    assert kinds(c) == ["privacy"]
    row = c.con.execute("SELECT * FROM profiles WHERE steamid = ?", (A,)).fetchone()
    assert c._interval("friends", row, 0) == c.cfg.target_friends
    world.friends[A] = [sid(1), sid(3)]
    go(c, world, 1800)
    assert kinds(c)[1:] == ["privacy", "friend_added", "friend_removed"]
    active = {r[0] for r in c.con.execute("SELECT steamid FROM profiles WHERE active")}
    assert active == {A, sid(1), sid(3)}


def test_friend_removal_is_confirmed_quickly(world):
    c = make(world)
    c.add_target(A)
    world.friends[A] = [sid(1), sid(2)]
    go(c, world, 60)
    world.friends[A] = [sid(1)]
    go(c, world, 360)  # 5 分钟内发现，1 分钟后确认
    assert kinds(c) == ["friend_removed"]


def test_hidden_playtime_is_not_reset(world):
    c = make(world)
    c.add_target(A)
    log = lambda: [(r["appid"], r["minutes"]) for r in c.con.execute("SELECT * FROM playtime_log ORDER BY at, appid, minutes")]
    world.games[A] = {730: 100}
    go(c, world, 60)
    world.games[A] = {730: 0}
    go(c, world, 2400)  # 下一次读完整游戏库时才看得出
    assert log() == [(730, 100)] and kinds(c) == ["privacy"]
    world.games[A] = {730: 110, 440: 9, 570: 5000}
    go(c, world, 1800)
    # 440 新增且时长合理，从 0 起算；570 只作基线
    assert sorted(log()) == [(440, 0), (440, 9), (570, 5000), (730, 100), (730, 110)]


def test_ban_change(world):
    c = make(world)
    c.add_target(A)
    go(c, world, 60)
    world.bans[A] = True
    go(c, world, 6 * 3600 + 60)
    assert kinds(c) == ["bans"]


def test_restart_resumes(world, tmp_path):
    path = tmp_path / "d" / "x.db"
    c = make(world, path, target_library=600)
    c.add_target(A)
    world.player(A, personastate=1)
    go(c, world, 120)
    c.con.close()
    assert path.stat().st_mode & 0o777 == 0o600
    before = world.requests
    c = make(world, path, target_library=600)
    go(c, world, 60)
    assert world.requests == before + 1  # 只有状态请求，深度任务未到期
    assert spans(c) == [(1, None, 60, 180)]


def test_remove_target_deletes_orphans(world):
    c = make(world)
    B = sid(99)
    c.add_target(A)
    c.add_target(B)
    world.friends = {A: [sid(1), sid(2)], B: [sid(2)]}
    go(c, world, 60)
    c.remove_target(A)
    assert {r[0] for r in c.con.execute("SELECT steamid FROM profiles")} == {B, sid(2)}
    assert c.con.execute("SELECT COUNT(*) FROM friend_edges WHERE steamid = ?", (A,)).fetchone()[0] == 0


def test_rate_limit_pauses_jobs(world):
    c = make(world)
    c.add_target(A)
    world.fail = httpx.Response(429, headers={"Retry-After": "300"})
    asyncio.run(c.run_due_jobs())
    assert world.requests == 2 and c.paused_until == T0 + 300  # 两项都被拒绝才整体暂停
    asyncio.run(c.run_due_jobs())
    assert world.requests == 2


def test_library_limit_leaves_the_rest_running(world):
    c = make(world)
    for s in (A, sid(1), sid(2)):
        c.add_target(s)
        world.player(s)

    async def limited(_steamid):
        raise RateLimited("GetOwnedGames", 60)

    c.client.owned_games = limited
    asyncio.run(c.run_due_jobs())
    assert c.paused_until == 0 and list(c.limited) == ["library"]  # 接连三个人被拒，才算游戏库整个被限流
    due = {r[0] for r in c.con.execute("SELECT kind FROM jobs WHERE due_at <= ?", (T0,))}
    assert "library" not in due and "bans" not in due  # 被拒的排到后面，其余的照常跑


def test_one_refused_account_does_not_stop_the_rest(world):
    c = make(world)
    b = sid(1)
    c.add_target(A)
    world.friends = {A: [b]}
    for s in (A, b):
        world.player(s)
        world.games[s] = {730: 100}
    go(c, world, 1800)
    world.refuse = {A}  # Steam 只拒绝读这一个人的游戏库
    world.games[A] = world.games[b] = {730: 130}
    go(c, world, 3600)
    assert A in c.refused and not c.limited and c.paused_until == 0
    assert dict(c.con.execute("SELECT steamid, MAX(minutes) FROM playtime_log GROUP BY 1").fetchall()) == {A: 130, b: 130}
    assert owned_reads(c) < 20  # 被拒的人隔一阵才再试
    world.refuse = set()
    go(c, world, 1800)
    assert A not in c.refused


def test_friend_library_stays_within_steam_limit(world):
    c = make(world)
    c.add_target(A)
    friends = [sid(i) for i in range(1, 801)]
    for f in friends:
        c._ensure_profile(f, "friend")
    row = c.con.execute("SELECT * FROM profiles WHERE steamid = ?", (friends[0],)).fetchone()
    assert 800 * 4 * 3600 / c._interval("library", row, 0) <= c.cfg.library_budget
    c.library_calls.extend([T0] * c.cfg.library_budget)
    c.con.execute("UPDATE jobs SET due_at = CASE WHEN kind = 'library' THEN 0 ELSE ? END", (T0 + DAY,))
    assert asyncio.run(c.run_due_jobs()) == 1  # 用满后只读目标


def test_error_kinds(world):
    c = make(world)
    for resp, exc in ((httpx.Response(403, text="<html>"), InvalidKey), (httpx.Response(401, json={}), PrivateData),
                      (httpx.Response(429), RateLimited), (httpx.Response(200, text="<html>"), SteamError)):
        world.fail = resp
        with pytest.raises(exc):
            asyncio.run(c.client.summaries([A]))


def test_achievements_only_after_baseline(world):
    c = make(world)
    c.add_target(A)
    world.games[A] = {730: 100, 440: 5}
    world.achieved = True
    go(c, world, 1800)
    assert kinds(c) == []  # 已有成就只作基线
    calls = c.con.execute("SELECT SUM(calls) FROM api_usage WHERE method = 'GetPlayerAchievements'").fetchone()[0]
    assert calls == 2  # 时长没变就不再查


def test_private_game_does_not_block_other_achievements(world):
    c = make(world)
    c.add_target(A)
    world.games[A] = {252490: 100, 730: 100}
    world.private_games, world.achieved = {"252490"}, True
    go(c, world, 1800)
    checks = "SELECT appid, total FROM achievement_checks ORDER BY appid"
    assert [tuple(r) for r in c.con.execute(checks)] == [(730, 2), (252490, -1)]
    world.private_games = set()  # 一天后重试，变公开时已有的成就只作基线
    go(c, world, 90000)
    assert [tuple(r) for r in c.con.execute(checks)] == [(730, 2), (252490, 2)]
    assert "achievement" not in kinds(c)


def test_hidden_play_reaches_the_feed(world):
    c = make(world)
    c.add_target(A)
    world.player(A)
    world.games[A] = {730: 100}
    go(c, world, 4 * 3600)
    for m in range(30, 91, 30):  # 显示离线，但时长每半小时涨 30 分钟
        world.games[A] = {730: 100 + m}
        go(c, world, 1800)
    rows = [json.loads(r[0]) for r in c.con.execute("SELECT data FROM events WHERE kind = 'hidden'")]
    assert len(rows) == 1 and rows[0]["game"] == "G730"  # 同一段合并成一条
    assert 80 * 60 <= rows[0]["end"] - rows[0]["start"] <= 100 * 60


def test_promoted_friend_keeps_real_friend_dates(world):
    c = make(world)
    c.add_target(A)
    b = sid(1)
    world.friends = {A: [b], b: [A, sid(9)]}
    go(c, world, DAY + 3600)  # 已作为好友读过 b 的列表
    c.add_target(b)
    go(c, world, 60)
    assert kinds(c, b) == [] and [e for e in past(c, b) if e[0] == "friend_added"] == [("friend_added", 5)] * 2
    c.remove_target(b)  # sid(9) 随之删除，不留下只有编号的动态
    assert past(c, b) == [] and kinds(c, b) == []


def test_day_with_200_friends_stays_in_budget(world):
    c = make(world)
    c.add_target(A)
    ids = [sid(i) for i in range(200)]
    world.friends = {A: ids, **{i: ids[:20] for i in ids}}
    for i in [A, *ids]:
        world.player(i, personastate=1)
        world.games[i] = {730: 10}
    go(c, world, DAY)
    usage = dict(c.con.execute("SELECT method, SUM(calls) FROM api_usage GROUP BY 1").fetchall())
    size = c.con.execute("SELECT page_count * page_size FROM pragma_page_count, pragma_page_size").fetchone()[0]
    print(json.dumps(usage), size)
    assert sum(usage.values()) < 20_000
    assert c.con.execute("SELECT COUNT(*) FROM presence_spans").fetchone()[0] == 201


def view_friend(c, world):
    b = sid(1)
    c.add_target(A)
    world.friends = {A: [b], b: [A]}
    world.player(A)
    world.player(b)
    world.games[b], world.achieved = {730: 100, 440: 5}, True
    world.files, world.wish = ["s1", "s2"], {570: 9}
    go(c, world, 3600)
    return b


def test_friend_details_are_read_only_when_opened(world):
    c = make(world)
    b = view_friend(c, world)
    count = lambda sql: c.con.execute(sql, (b,)).fetchone()[0]
    assert count("SELECT COUNT(*) FROM achievements WHERE steamid = ?") == 0
    assert c.view(b, "achievements") and c.view(b, "items") and c.view(b, "profile")
    go(c, world, 120)
    assert not any(c.view(b, s) for s in ("achievements", "items", "profile"))
    assert count("SELECT COUNT(*) FROM achievements WHERE steamid = ?") == 1
    assert count("SELECT level FROM profiles WHERE steamid = ?") == 5
    assert count("SELECT COUNT(*) FROM items WHERE steamid = ? AND kind IN ('screenshot', 'wishlist')") == 3
    assert kinds(c, b) == [] and past(c, b) == []  # 好友的旧内容不进动态
    assert {r[0] for r in c.con.execute("SELECT kind FROM jobs WHERE steamid = ?", (b,))} == {"library", "friends", "bans"}
    world.files.append("s3")
    go(c, world, 1800)
    assert c.view(b, "items")  # 过了半小时再打开，重新读
    go(c, world, 120)
    assert count("SELECT COUNT(*) FROM items WHERE steamid = ? AND kind = 'screenshot'") == 3 and kinds(c, b) == []


def test_opened_friend_becomes_target_with_full_history(world):
    c = make(world)
    b = view_friend(c, world)
    c.view(b, "achievements")
    c.view(b, "items")
    go(c, world, 120)
    c.add_target(b)
    go(c, world, 120)
    old = sorted(k for k, _ in past(c, b))
    assert old == ["achievement", "friend_added", "screenshot_added", "screenshot_added", "wishlist_added"] and kinds(c, b) == []
    world.files.append("s3")
    go(c, world, 7 * 3600)
    assert kinds(c, b) == ["screenshot_added"]
    assert c.view(b, "items") is False  # 目标本来就在采集


def test_view_skips_private_and_outsiders_and_gives_up(world):
    c = make(world)
    b = view_friend(c, world)
    assert c.view(sid(9), "items") is False
    world.player(b, communityvisibilitystate=1)
    go(c, world, 60)
    assert c.view(b, "items") is False
    world.player(b)
    go(c, world, 60)
    c.view(b, "profile")
    real = c.client.badges

    async def broken(steamid):
        raise SteamError("坏了")

    c.client.badges = broken
    go(c, world, 1200)
    c.client.badges = real
    assert c.view(b, "profile") is False  # 试过三次就放弃，不会一直显示正在读取


def test_presence_limit_retries_soon_and_only_the_missing(world):
    c = make(world)
    c.add_target(A)
    world.player(A)
    for i in range(1, 251):
        c._ensure_profile(sid(i), "friend")
        world.player(sid(i))
    real, asked = c.client.summaries, []

    async def flaky(ids):
        asked.append(len(ids))
        if len(asked) == 2:
            raise RateLimited("GetPlayerSummaries", 60)
        return await real(ids)

    c.client.summaries = flaky
    with pytest.raises(RateLimited) as exc:
        asyncio.run(c.poll_presence())
    c.presence_limited = 1
    assert c.presence_wait(exc.value) == 15 and c.paused_until == 0
    assert c.presence_wait(RateLimited("x", 120, True)) == 120
    assert c.con.execute("SELECT COUNT(*) FROM presence_spans").fetchone()[0] == 100 and spans(c)  # 目标在第一批
    world.now += 15
    asyncio.run(c.poll_presence())
    assert asked == [100, 100, 100, 51] and c.unpolled == [] and c.presence_limited == 0
    assert c.con.execute("SELECT COUNT(*) FROM presence_spans").fetchone()[0] == 251


def test_library_calls_survive_restart(world):
    c = make(world)
    c.add_target(A)  # 时长未公开，也要算次数
    go(c, world, 60)
    assert len(c.library_calls) == 1
    assert len(Collector(c.con, c.client, c.cfg, c.clock).library_calls) == 1


def test_borrowed_games_count_but_are_not_in_the_library(world):
    c = make(world)
    c.add_target(A)
    world.player(A)
    world.games[A], world.shared[A] = {730: 100}, {900: 40}  # 40 分钟是以前玩的，只作基线
    go(c, world, 4 * 3600)
    assert kinds(c) == []
    for m in range(30, 91, 30):
        world.shared[A] = {900: 40 + m}
        go(c, world, 1800)
    rows = [json.loads(r[0]) for r in c.con.execute("SELECT data FROM events WHERE kind = 'hidden'")]
    assert [r["game"] for r in rows] == ["G900"] and "game_added" not in kinds(c)
    world.shared[A][901] = 30  # 之后新借的从 0 起算
    go(c, world, 600)
    assert c.con.execute("SELECT COUNT(*) FROM playtime_log WHERE appid = 901 AND minutes = 0").fetchone()[0] == 1
    world.shared[A] = {}  # 两周没玩就不再返回，不影响已有记录
    go(c, world, 600)
    assert "game_removed" not in kinds(c)


def test_unlock_while_offline_shows_before_playtime_grows(world):
    c = make(world)
    c.add_target(A)
    world.player(A)
    world.games[A], world.shared[A] = {730: 100}, {730: 100}
    go(c, world, 4 * 3600)
    assert kinds(c) == []
    world.achieved = True  # 时长还没涨，成就先解锁
    go(c, world, 900)
    row = "SELECT data FROM events WHERE kind = 'hidden'"
    first = [json.loads(r[0]) for r in c.con.execute(row)]
    assert len(first) == 1 and first[0]["unlock"] and "achievement" in kinds(c)
    world.games[A] = world.shared[A] = {730: 130}
    go(c, world, 300)
    after = [json.loads(r[0]) for r in c.con.execute(row)]
    assert len(after) == 1 and after[0]["unlock"] is None and after[0]["strong"]  # 时长到了，更新同一条


def test_playtime_read_just_after_a_presence_sample_is_still_precise(world):
    c = make(world)
    c.add_target(A)
    world.player(A)
    world.games[A] = {730: 100}
    go(c, world, 4 * 3600)
    world.now += 40  # 时长比状态晚读 40 秒
    world.games[A] = {730: 130}
    c.con.execute("UPDATE jobs SET due_at = 0 WHERE kind = 'library'")
    asyncio.run(c.run_due_jobs(limit=1000))
    row = json.loads(c.con.execute("SELECT data FROM events WHERE kind = 'hidden'").fetchone()[0])
    assert row["margin"] is not None and row["margin"] <= 120 and row["end"] - row["start"] == 1800


@pytest.mark.parametrize("extra", [16, 0])
def test_hidden_session_has_no_end_until_an_exit_is_seen(world, extra):
    c = make(world)
    c.add_target(A)
    world.player(A)
    world.games[A] = {730: 100}
    go(c, world, 4 * 3600)

    def event():
        rows = c.con.execute("SELECT data FROM events WHERE kind = 'hidden'").fetchall()
        assert len(rows) == 1
        return json.loads(rows[0][0])

    world.games[A] = {730: 130}
    go(c, world, 180)
    assert event()["open"]
    go(c, world, 720)
    assert event()["open"]
    world.games[A] = {730: 130 + extra}  # 零头：退出了；一直不涨：过了下一个 30 分钟也算退出
    go(c, world, 180 if extra else 1800)
    end = event()
    assert not end["open"] and end["end"] - end["start"] == (30 + extra) * 60


def owned_reads(c):
    return c.con.execute("SELECT COALESCE(SUM(calls), 0) FROM api_usage WHERE method = 'GetOwnedGames'").fetchone()[0]


def test_target_playtime_comes_from_recently_played(world):
    c = make(world)
    c.add_target(A)
    world.player(A)
    world.games[A] = {730: 100}
    go(c, world, 4 * 3600)
    assert owned_reads(c) == 8 and c.con.execute("SELECT COUNT(*) FROM library_checks").fetchone()[0] == 120  # 完整游戏库半小时一次
    world.owned_fail = httpx.Response(429)  # 游戏库被限流，时长照样读得到
    world.games[A] = {730: 130}
    go(c, world, 1800)
    assert A in c.refused and not c._busy("recent")
    row = json.loads(c.con.execute("SELECT data FROM events WHERE kind = 'hidden'").fetchone()[0])
    assert row["margin"] is not None and row["margin"] <= 120
    world.owned_fail, world.recent_fail = None, httpx.Response(429)  # 反过来：改读完整游戏库
    world.games[A] = {730: 160}
    go(c, world, 1800)
    assert c._busy("recent") and A not in c.refused and c.paused_until == 0
    assert c.con.execute("SELECT MAX(minutes) FROM playtime_log").fetchone()[0] == 160


def test_key_owner_keeps_exact_times(world):
    c = make(world)
    c.add_target(A)
    world.player(A)
    world.games[A] = {730: 100}

    async def owned(_steamid):
        return [{"appid": 730, "name": "G730", "playtime_forever": 100, "rtime_last_played": 5}]

    c.client.owned_games = owned
    go(c, world, 1800)
    assert A in c.exact and len(c.library_calls) == 5  # 有启动时间的账号，完整游戏库 6 分钟读一次


def test_library_cap_follows_what_steam_allows(world):
    c = make(world)
    for s in (A, sid(1), sid(2)):
        c.add_target(s)
        world.player(s)
        world.games[s] = {730: 100}
    go(c, world, 60)
    c.library_calls.extend([world.now] * 700)
    world.now += 1800
    world.owned_fail = httpx.Response(429)
    asyncio.run(c.run_due_jobs())
    assert c.library_cap == 564 and Collector(c.con, c.client, c.cfg, c.clock).library_cap == 564  # 读了 705 次被拒，留两成余量
    world.owned_fail = None
    go(c, world, 4 * 3600 + 900)
    assert c.library_cap == 592 and c.recovered and not c.refused  # 四小时没再被拒，调回一点
    c.library_calls.clear()
    world.now += 1800
    world.owned_fail = httpx.Response(429)
    asyncio.run(c.run_due_jobs())
    assert c._busy("library") and c.library_cap == 592  # 没读几次就被拒：不是自己用掉的，不当成上限


def test_zero_playtime_with_visible_play_is_hidden_playtime(world):
    c = make(world)
    c.add_target(A)
    world.player(A, personastate=1, gameid="730", gameextrainfo="CS2")
    world.games[A], world.cs2, world.achieved = {730: 0, 440: 0}, {"total_kills": 5}, True
    go(c, world, 1200)
    world.player(A)  # 玩了 20 分钟就退出：公开的话时长早该大于 0
    go(c, world, 2 * 3600 - 1200)
    assert c.con.execute("SELECT playtime_public FROM profiles").fetchone()[0] == 1  # 还不能确定
    go(c, world, 2 * 3600)
    assert c.con.execute("SELECT playtime_public FROM profiles").fetchone()[0] == 0 and "privacy" not in kinds(c)
    assert c.con.execute("SELECT COUNT(*) FROM cs2_log").fetchone()[0] == 1  # 战绩和成就不受影响
    assert c.con.execute("SELECT COUNT(*) FROM achievements WHERE appid = 730").fetchone()[0] == 1
    before = owned_reads(c)
    go(c, world, 2 * 3600)
    assert owned_reads(c) - before == 4  # 半小时看一次对方有没有公开
    world.games[A] = {730: 500, 440: 0}
    go(c, world, 1800)
    assert c.con.execute("SELECT playtime_public FROM profiles").fetchone()[0] == 1 and kinds(c).count("privacy") == 1
