import asyncio
import time
from dataclasses import replace

import httpx
import pytest
from steamx.steam.leetify import KEEP, LeetifyClient, LeetifyError, LeetifyKeyInvalid, match_rows, summary, teammates
from steamx.web.app import create_app
from test_engine import A, sid, world  # noqa: F401
from test_web import H, login, web  # noqa: F401

KEY = "good-key-123"


def match(n, players, own=13, other=7, source="matchmaking"):
    return {"id": f"m{n}", "finished_at": f"2026-12-{10 + n}T12:00:00.000Z", "data_source": source, "map_name": "de_nuke",
            "team_scores": [{"team_number": 2, "score": own}, {"team_number": 3, "score": other}],
            "stats": [{"steam64_id": p, "name": f"n{p[-2:]}", "initial_team_number": t, "total_kills": 20, "total_deaths": 10,
                       "total_assists": 3, "total_hs_kills": 9, "dpr": 88.5, "leetify_rating": 0.05} for p, t in players]}


FULL = [match(1, [(A, 2), (sid(1), 2), (sid(2), 3)]), match(2, [(A, 2), (sid(1), 2), (sid(3), 2)], 5, 13, "faceit"),
        match(3, [(A, 3), (sid(2), 2)])]
OWN = [{**m, "stats": m["stats"][:1]} for m in FULL]
PROFILE = {"winrate": 0.5, "total_matches": 9, "ranks": {"premier": 15000}, "recent_matches": [{"id": "m1", "rank": 15000}, {"id": "m2", "rank": 0}]}


class Fake:
    def __init__(self):
        self.now, self.calls, self.status, self.headers = time.time(), [], 200, {}

    def __call__(self, req):
        self.calls.append(req.url.path)
        if req.headers["authorization"] != f"Bearer {KEY}":
            return httpx.Response(401, json={"error": "no"})
        if self.status != 200:
            return httpx.Response(self.status, headers=self.headers)
        if req.url.path == "/api-key/validate":
            return httpx.Response(200)
        if req.url.path == "/v3/profile/matches":
            return httpx.Response(200, json=OWN)
        if req.url.path == "/v3/profile":
            return httpx.Response(200, json=PROFILE)
        return httpx.Response(200, json=next(m for m in FULL if req.url.path.endswith("/" + m["id"])))

    async def sleep(self, seconds):
        self.now += seconds

    def client(self, key=KEY):
        return LeetifyClient(key, transport=httpx.MockTransport(self), clock=lambda: self.now, sleep=self.sleep)


def test_rows_ranks_and_teammates():
    rows = match_rows(A, FULL, PROFILE)
    assert [(r["id"], r["own"], r["other"], r["outcome"], r["rank"]) for r in rows] == [
        ("m3", 7, 13, "loss", None), ("m2", 5, 13, "loss", None), ("m1", 13, 7, "win", 15000)]
    assert summary(PROFILE, rows)["ranks"] == {"premier": 15000, "perfect_world": None}
    found = teammates(Fake().client(), A, FULL)
    assert [(p["steamid"], p["matches"], p["wins"], p["platforms"]) for p in found] == [(sid(1), 2, 1, {"faceit": "n01"})]  # 对手和只同队一次的不算


def test_responses_expire_within_eight_hours():
    f = Fake()
    c = f.client()
    asyncio.run(c.match("m1"))
    asyncio.run(c.match("m1"))
    assert len(f.calls) == 1
    f.now += KEEP
    assert c.players(OWN[0]) is None
    asyncio.run(c.match("m2"))
    assert list(c._cache) == ["/v2/matches/m2"]  # 过期的直接丢掉


def test_requests_are_paced_and_429_pauses():
    f = Fake()
    c = f.client()
    start = f.now
    for m in FULL:
        asyncio.run(c.match(m["id"]))
    assert f.now - start >= 2.19
    f.status, f.headers = 429, {"Retry-After": "30"}
    for _ in range(2):
        with pytest.raises(LeetifyError):
            asyncio.run(c.profile(A))
    assert len(f.calls) == 4
    f.now, f.status = f.now + 31, 200
    assert asyncio.run(c.profile(A)) == PROFILE


def test_bad_key():
    with pytest.raises(LeetifyKeyInvalid):
        asyncio.run(Fake().client("bad-key-123").validate())


def test_web_key_matches_and_teammates(web, world):  # noqa: F811
    from fastapi.testclient import TestClient
    f, c = Fake(), web.collector
    c.cfg = replace(c.cfg, data_dir=web.dir)
    leetify = LeetifyClient("", transport=httpx.MockTransport(f), sleep=lambda _s: asyncio.sleep(0))
    c.add_target(A)
    with TestClient(create_app(c, web_auth(web), collect=False, dist=web.dir / "none", leetify=leetify)) as site:
        assert site.post("/api/login", json={"password": web.password}, headers=H).status_code == 200
        assert site.get(f"/api/profiles/{A}/cs2/matches").status_code == 502 and not f.calls
        assert site.post("/api/leetify_key", json={"key": "bad-key-123"}, headers=H).status_code == 400
        assert not c.cfg.leetify_key_path.exists()
        assert site.post("/api/leetify_key", json={"key": KEY}, headers=H).status_code == 200
        assert c.cfg.leetify_key_path.stat().st_mode & 0o777 == 0o600
        status = site.get("/api/status")
        assert status.json()["leetify_key"] is True and KEY not in status.text
        assert len(site.get(f"/api/profiles/{A}/cs2/matches").json()["matches"]) == 3
        for _ in range(50):
            got = site.get(f"/api/profiles/{A}/cs2/teammates").json()
            if not got["busy"]:
                break
            time.sleep(0.02)
        assert (got["read"], got["total"], [p["steamid"] for p in got["people"]]) == (3, 3, [sid(1)])
    tables = [r[0] for r in c.con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    assert not [t for t in tables if "leetify" in t]


def web_auth(web):  # noqa: F811
    from steamx.web.auth import Auth
    return Auth(web.collector.con, web.dir)
