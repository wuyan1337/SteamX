import json
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient
from steamx.web.app import create_app
from steamx.web.auth import Auth
from test_engine import A, go, make, sid, world  # noqa: F401

H = {"x-steamx": "1"}


@pytest.fixture
def web(world, tmp_path):  # noqa: F811
    c = make(world)
    auth = Auth(c.con, tmp_path)
    client = TestClient(create_app(c, auth, collect=False, dist=tmp_path / "none"))
    client.password = (tmp_path / "initial_password.txt").read_text().strip()
    client.collector, client.dir = c, tmp_path
    return client


def login(web):
    assert web.post("/api/login", json={"password": web.password}, headers=H).status_code == 200


def test_everything_needs_login(web):
    routes = [r for r in web.app.routes if getattr(r, "path", "").startswith("/api/")]
    assert len(routes) > 12
    for r in routes:
        if r.path in ("/api/login", "/api/me"):
            continue
        for method in r.methods:
            resp = web.request(method, r.path.replace("{steamid}", A), headers=H)
            assert resp.status_code == 401, (method, r.path)
    assert web.get("/api/me").json() == {"ok": False, "initial": False}


def test_csrf_and_cookie(web):
    assert web.post("/api/login", json={"password": web.password}).status_code == 403
    evil = {**H, "origin": "https://evil.example"}
    assert web.post("/api/login", json={"password": web.password}, headers=evil).status_code == 403
    resp = web.post("/api/login", json={"password": web.password}, headers=H)
    cookie = resp.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert "frame-ancestors 'none'" in resp.headers["content-security-policy"]


def test_login_is_throttled(web):
    codes = [web.post("/api/login", json={"password": "x"}, headers=H).status_code for _ in range(9)]
    assert codes == [400] * 8 + [429]
    assert web.post("/api/login", json={"password": web.password}, headers=H).status_code == 429


def test_change_password(web):
    login(web)
    assert web.post("/api/password", json={"old": "x", "new": "0123456789"}, headers=H).status_code == 400
    assert web.post("/api/password", json={"old": web.password, "new": "0123456789"}, headers=H).status_code == 200
    assert not (web.dir / "initial_password.txt").exists()
    assert web.get("/api/me").json() == {"ok": True, "initial": False}


def test_reset_password_logs_everyone_out(web):
    login(web)
    new = Auth(web.collector.con, web.dir).reset()
    assert web.get("/api/people").status_code == 401
    assert (web.dir / "initial_password.txt").read_text().strip() == new
    assert (web.dir / "initial_password.txt").stat().st_mode & 0o777 == 0o600
    web.password = new
    login(web)


def test_key_is_verified_before_saving(web, world):  # noqa: F811
    login(web)
    c = web.collector
    c.cfg = replace(c.cfg, data_dir=web.dir)
    c.client.set_key("")
    world.key = "a" * 32
    assert web.get("/api/status").json()["key"] is False
    assert web.post("/api/targets", json={"target": A}, headers=H).status_code in (200, 502)
    assert web.post("/api/key", json={"key": "abc"}, headers=H).status_code == 400
    world.fail = httpx.Response(403, text="<html>Forbidden</html>")
    assert web.post("/api/key", json={"key": "a" * 32}, headers=H).status_code == 400
    assert not c.cfg.key_path.exists()
    world.fail = None
    assert web.post("/api/key", json={"key": "a" * 32}, headers=H).status_code == 200
    assert c.cfg.key_path.read_text().strip() == "a" * 32 and c.cfg.key_path.stat().st_mode & 0o777 == 0o600
    assert web.get("/api/status").json()["key"] is True
    c.cfg = replace(c.cfg, key_from_env=True)
    assert web.post("/api/key", json={"key": "b" * 32}, headers=H).status_code == 409


def test_targets_are_kept_apart(web, world):  # noqa: F811
    c = web.collector
    B, X, Y, Z = sid(1), sid(2), sid(3), sid(4)
    world.friends = {A: [X, Z], B: [Y, Z]}
    c.add_target(A)
    c.add_target(B)
    go(c, world, 1800)
    login(web)
    people = {p["steamid"]: sorted(p["targets"]) for p in web.get("/api/people").json()}
    assert people == {A: [A], B: [B], X: [A], Y: [B], Z: sorted([A, B])}
    for s in (A, B, X, Y, Z):
        c._event(s, "online")
    assert {e["steamid"] for e in web.get(f"/api/events?friends_of={A}").json()} == {A, X, Z}
    assert {e["steamid"] for e in web.get(f"/api/events?friends_of={B}").json()} == {B, Y, Z}


def test_data_endpoints(web, world, monkeypatch):  # noqa: F811
    c = web.collector
    B = sid(1)
    world.friends = {A: [B], B: [A]}
    world.games[A] = {730: 100}
    world.player(A)
    world.player(B)
    c.add_target(A)
    go(c, world, 1800)
    for s in (A, B):
        world.player(s, personastate=1, gameid="730", gameextrainfo="CS2")
    go(c, world, 3600)
    world.achieved = True
    world.games[A] = {730: 160}
    go(c, world, 1800)
    monkeypatch.setattr("steamx.web.app.time.time", lambda: world.now)
    login(web)
    people = {p["steamid"]: p for p in web.get("/api/people").json()}
    assert people[A]["status"] == "game" and people[A]["game"] == "CS2" and people[A]["role"] == "target"
    assert {e["kind"] for e in web.get(f"/api/events?steamid={A}").json()} == {"game", "online", "achievement", "friend_added"}
    base = f"/api/profiles/{A}"
    assert web.get(base).json()["friends"] == 1
    assert web.get(base + "/timeline").json()["spans"][-1]["game"] == "CS2"
    g = web.get(base + "/games").json()[0]
    assert (g["minutes"], g["gained"], g["ach_done"], g["ach_total"]) == (160, 60, 1, 2)
    p = web.get(base + "/partners").json()[0]
    assert p["steamid"] == B and p["tier"] == "likely" and p["seconds"] > 3600
    assert web.get(base + "/friends").json()[0]["name"] == B[-4:]
    c.con.execute("UPDATE profiles SET cs2 = ? WHERE steamid = ?", (json.dumps({
        "total_kills_ak47": 5, "total_shots_ak47": 50, "total_hits_ak47": 10, "total_kills_headshot": 3,
        "total_rounds_map_de_dust2": 9, "total_wins_map_de_dust2": 4, "last_match_rounds": 15, "last_match_kills": 8}), A))
    cs2 = web.get(base + "/cs2").json()
    assert cs2["weapons"] == [{"id": "ak47", "kills": 5, "shots": 50, "hits": 10}] and cs2["maps"] == [{"id": "de_dust2", "rounds": 9, "wins": 4}]
    assert (cs2["last"]["kills"], cs2["recent"]) == (8, [])
    got = web.get(base + "/achievements").json()
    assert got["items"][0]["name"] == "First" and got["total"] == len(got["items"])
    c.con.executemany("INSERT INTO achievements VALUES (?, 1, ?, 'n', '', 7)", [(A, f"x{i}") for i in range(250)])
    pages = [web.get(base + f"/achievements?page={n}").json() for n in (1, 2, 3)]
    assert [len(p["items"]) for p in pages] == [200, pages[0]["total"] - 200, 0]
    assert len({(a["appid"], a["api"]) for p in pages for a in p["items"]}) == pages[0]["total"]
    assert web.get(base + "/items").json() == []
    assert web.get("/api/status").json()["calls"] > 0
    assert web.get("/api/profiles/1").status_code == 404
    assert "k" not in json.dumps(web.get("/api/status").json()["error"] or "")
    assert web.post("/api/targets", json={"target": "http://127.0.0.1/x"}, headers=H).status_code == 404
    assert web.delete(f"/api/targets/{B}", headers=H).status_code == 400
    assert web.delete(f"/api/targets/{A}", headers=H).status_code == 200
    assert web.get("/api/people").json() == []


def test_login_limit_is_per_address(web):
    def attempt(ip, password="wrong"):
        return web.post("/api/login", json={"password": password}, headers={"x-steamx": "1", "x-forwarded-for": ip}).status_code
    pw = Auth(web.collector.con, web.dir).reset()
    assert [attempt("1.1.1.1") for _ in range(9)] == [400] * 8 + [429]
    assert attempt("9.9.9.9, 1.1.1.1", pw) == 429  # 伪造前面的地址没用
    assert attempt("2.2.2.2", pw) == 200  # 别人输错不影响自己
