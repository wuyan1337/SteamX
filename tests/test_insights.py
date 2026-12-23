"""圈子、统计、备份、外部信息。"""
import json
import sqlite3
from dataclasses import replace
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient
from steamx import db, maintenance
from steamx.analysis.circles import circles, louvain
from steamx.analysis.stats import play_stats, ranking
from steamx.providers import Providers
from steamx.web.app import create_app
from steamx.web.auth import Auth
from test_engine import A, go, make, sid, world  # noqa: F401

H = {"x-steamx": "1"}


def clique(names):
    return [(a, b) for i, a in enumerate(names) for b in names[i + 1:]]


def test_louvain_splits_two_groups():
    edges = clique("abcd") + clique("efg") + [("d", "e")]
    assert louvain(list("gfedcba"), edges) == [list("abcd"), list("efg")]
    assert louvain(list("ab"), []) == [["a"], ["b"]]
    assert louvain(list("abcd"), clique("abcd")) == [list("abcd")]


@pytest.fixture
def web(world, tmp_path):  # noqa: F811
    c = make(world)
    c.cfg = replace(c.cfg, data_dir=tmp_path)

    def outside(req):
        world.outside.append(req)
        if "bad" in str(req.headers):
            return httpx.Response(401, json={})
        if "leetify" in req.url.host:
            return httpx.Response(200, json={"name": "x", "ranks": {"premier": 19309, "faceit": None}, "rating": {"aim": 60.2}, "winrate": 0.6})
        if req.url.path.endswith("/stats/cs2"):
            return httpx.Response(200, json={"lifetime": {"Matches": "10", "Recent Results": ["1"]}})
        if "faceit" in req.url.host and req.url.params["game"] == "cs2":
            return httpx.Response(200, json={"player_id": "p", "nickname": "n", "games": {"cs2": {"skill_level": 9, "faceit_elo": 1800}}})
        return httpx.Response(404, json={})

    world.outside = []
    providers = Providers(tmp_path / "external_keys.json", httpx.MockTransport(outside))
    auth = Auth(c.con, tmp_path)
    client = TestClient(create_app(c, auth, collect=False, dist=tmp_path / "none", providers=providers))
    client.collector, client.dir = c, tmp_path
    pw = (tmp_path / "initial_password.txt").read_text().strip()
    assert client.post("/api/login", json={"password": pw}, headers=H).status_code == 200
    return client


def test_circles_keep_manual_changes(web, world):  # noqa: F811
    c, f = web.collector, [sid(i) for i in range(1, 9)]
    world.friends = {A: f[:7], **{x: [A, *(y for y in f[:3] if y != x)] for x in f[:3]}, **{x: [A, *(y for y in f[3:6] if y != x)] for x in f[3:6]}}
    c.add_target(A)
    go(c, world, 1900)
    url = f"/api/targets/{A}/circles"
    got = web.get(url).json()
    assert [g["members"] for g in got["circles"]] == [f[:3], f[3:6]] and got["rest"] == [f[6]] and not got["edited"]
    first = got["circles"][0]["id"]
    got = web.post(url, json={"action": "rename", "circle": first, "name": "开黑"}, headers=H).json()
    first = got["circles"][0]["id"]
    assert got["edited"] and got["circles"][0]["name"] == "开黑"
    got = web.post(url, json={"action": "move", "circle": first, "friend": f[5]}, headers=H).json()
    assert got["circles"][0]["members"] == [*f[:3], f[5]]
    world.friends = {**world.friends, A: f, f[7]: [A, *f[:3]], f[0]: [A, f[1], f[2], f[7]]}
    go(c, world, 90000)  # 新好友自动归队，手动的不动
    assert circles(c.con, A)["circles"][0]["members"] == [*f[:3], f[5], f[7]]
    assert web.post(url, json={"action": "move", "circle": 999, "friend": f[5]}, headers=H).status_code == 404
    assert not web.post(url, json={"action": "reset"}, headers=H).json()["edited"]
    assert web.get(f"/api/targets/{f[0]}/circles").status_code == 400


def test_stats_split_days_by_timezone():
    con = db.connect(":memory:")
    now = 1_800_000_000.0  # 2027-01-15 16:00 上海
    con.execute("INSERT INTO profiles (steamid, role, name, added_at) VALUES (?, 'target', 'x', 0)", (A,))
    con.execute("INSERT INTO games VALUES (730, 'CS2', NULL)")
    midnight = now - 16 * 3600
    con.execute("INSERT INTO presence_spans (steamid, state, game_id, game_name, started_at, ended_at, is_open) VALUES (?, 1, '730', 'CS2', ?, ?, 0)",
                (A, midnight - 3600, midnight + 7200))
    con.executemany("INSERT INTO playtime_log VALUES (?, 730, ?, ?, NULL)", [(A, now - 9 * 86400, 100), (A, now - 3600, 280)])
    s = play_stats(con, A, now, 3, ZoneInfo("Asia/Shanghai"))
    assert [(d["day"], d["tracked"], d["games"]) for d in s["days"]] == [
        ("2027-01-13", False, {}), ("2027-01-14", True, {"730": 3600}), ("2027-01-15", True, {"730": 7200})]
    assert s["games"][0]["seconds"] == 10800 and s["games"][0]["days"] == 2
    assert [(r["minutes"], r["top"]["name"]) for r in ranking(con, A, now - 7 * 86400)] == [(180, "CS2")]


def test_backup_prune_and_export(web, world, tmp_path):  # noqa: F811
    path = tmp_path / "real.sqlite3"
    con = db.connect(path)
    con.execute("INSERT INTO profiles (steamid, role, added_at) VALUES (?, 'target', 0)", (A,))
    con.execute("INSERT INTO auth VALUES (1, 'secret', 1)")
    day = 86400.0
    con.executemany("INSERT INTO playtime_log VALUES (?, 730, ?, ?, NULL)", [(A, day, 1), (A, 2 * day, 2), (A, 500 * day, 3)])
    con.executemany("INSERT INTO events (steamid, kind, at, data) VALUES (?, 'online', ?, '{}')", [(A, day), (A, 500 * day)])
    dest = maintenance.backup(path)
    assert dest.stat().st_mode & 0o777 == 0o600
    assert sqlite3.connect(dest).execute("SELECT COUNT(*) FROM events").fetchone()[0] == 2
    maintenance.prune(con, 501 * day, 365)
    assert [r[0] for r in con.execute("SELECT minutes FROM playtime_log ORDER BY at")] == [2, 3]
    assert con.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1
    maintenance.snapshot(path, tmp_path / "out.sqlite3", strip_login=True)
    assert b"secret" not in (tmp_path / "out.sqlite3").read_bytes()
    assert web.put("/api/data", json={"retention_days": 90}, headers=H).status_code == 200
    assert web.put("/api/data", json={"retention_days": 5}, headers=H).status_code == 422
    assert web.get("/api/data").json()["retention_days"] == 90


def test_external_sources(web, world):  # noqa: F811
    web.collector.add_target(A)
    url = f"/api/profiles/{A}/external/"
    assert web.get(url + "leetify").status_code == 409
    assert web.put("/api/external/leetify", json={"key": "bad"}, headers=H).status_code == 400
    for s in ("leetify", "faceit", "steamladder"):
        assert web.put(f"/api/external/{s}", json={"key": "good"}, headers=H).status_code == 200
    assert (web.dir / "external_keys.json").stat().st_mode & 0o777 == 0o600
    got = web.get(url + "leetify").json()
    assert got["ranks"] == {"premier": 19309} and got["rating"] == {"aim": 60.2}
    n = len(world.outside)
    web.get(url + "leetify")
    assert len(world.outside) == n  # 有效期内不重复请求
    got = web.get(url + "faceit").json()
    assert (got["skill_level"], got["faceit_elo"], got["stats"]) == (9, 1800, {"Matches": "10"})
    assert web.get(url + "steamladder").json()["found"] is False
    assert "good" not in web.get("/api/external").text
    assert web.put("/api/external/faceit", json={"key": ""}, headers=H).status_code == 200
    assert "faceit" not in json.loads((web.dir / "external_keys.json").read_text())


def test_notes_and_event_paging(web, world):  # noqa: F811
    world.friends = {A: [sid(1), sid(2)]}
    web.collector.add_target(A)
    go(web.collector, world, 60)
    assert web.put(f"/api/profiles/{A}/note", json={"note": " hi ", "tags": ["a", "a", " b "]}, headers=H).status_code == 200
    p = web.get(f"/api/profiles/{A}").json()
    assert (p["note"], p["tags"]) == ("hi", ["a", "b"])
    for i, at in enumerate((300, 100, 200)):
        web.collector._event(A, "online", when=at, n=i)
    seen, before = [], ""
    while page := web.get(f"/api/events?steamid={A}&kinds=online&limit=1{before}").json():
        seen.append(page[0]["at"])
        before = f"&before={page[0]['at']}_{page[0]['id']}"
    assert seen == [300, 200, 100]
    assert web.get("/api/events?before=x").status_code == 400
