import json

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
    assert {e["kind"] for e in web.get(f"/api/events?steamid={A}").json()} == {"game", "online", "achievement"}
    base = f"/api/profiles/{A}"
    assert web.get(base).json()["friends"] == 1
    assert web.get(base + "/timeline").json()["spans"][-1]["game"] == "CS2"
    g = web.get(base + "/games").json()[0]
    assert (g["minutes"], g["gained"], g["ach_done"], g["ach_total"]) == (160, 60, 1, 2)
    p = web.get(base + "/partners").json()[0]
    assert p["steamid"] == B and p["tier"] == "likely" and p["seconds"] > 3600
    assert web.get(base + "/friends").json()[0]["name"] == B[-4:]
    assert web.get(base + "/achievements").json()[0]["name"] == "First"
    assert web.get(base + "/items").json() == []
    assert web.get("/api/status").json()["calls"] > 0
    assert web.get("/api/profiles/1").status_code == 404
    assert "k" not in json.dumps(web.get("/api/status").json()["error"] or "")
    assert web.post("/api/targets", json={"target": "http://127.0.0.1/x"}, headers=H).status_code == 404
    assert web.delete(f"/api/targets/{B}", headers=H).status_code == 400
    assert web.delete(f"/api/targets/{A}", headers=H).status_code == 200
    assert web.get("/api/people").json() == []
