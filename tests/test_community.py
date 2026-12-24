"""社区页面解析，样例按真实结构编写，内容是虚构的。"""
import asyncio

import httpx
import pytest
from steamx.collector.engine import Collector
from steamx.steam.community import (
    CommunityBlocked,
    CommunityClient,
    CommunityError,
    Item,
    Page,
    parse_aliases,
    parse_comments,
    parse_details,
    parse_reviews,
)
from test_engine import A, go, kinds, make, past, sid, world  # noqa: F401

COMMENT = """<div class="commentthread_comment responsive_body_text" id="comment_{id}">
<div class="commentthread_comment_author"><a class="hoverunderline commentthread_author_link" data-miniprofile="22202"><bdi>Bob</bdi></a>
<div class="commentthread_comment_timestamp"></div><div class="commentthread_comment_timestamp" data-timestamp="1797834930">20 Dec</div></div>
<div class="commentthread_comment_text" id="comment_content_{id}"> &lt;b&gt;hi&lt;/b&gt;<br>there </div></div>"""
REVIEW = """<div class="review_box"><div class="vote_header"><div class="title"><a href="https://steamcommunity.com/id/x/recommended/365360/">
Recommended</a></div><div class="hours"> 1,083.3 hrs on record (2 hrs at review time)</div></div>
<div class="content ">The best.</div><div class="posted"> Posted 24 March, 2017. </div></div>"""


def test_comments():
    page = parse_comments({"success": True, "total_count": 1, "comments_html": COMMENT.format(id=5)})
    assert page.complete and page.items == [
        Item("5", 1797834930.0, {"author": "Bob", "author_id": "76561197960287930", "text": "<b>hi</b>\nthere"})]
    assert not parse_comments({"success": True, "total_count": 9, "comments_html": COMMENT.format(id=5)}).complete
    with pytest.raises(CommunityError):
        parse_comments({"success": False})


def test_reviews_details():
    r = parse_reviews(REVIEW).items[0]
    assert r.id == "365360" and r.data == {"appid": 365360, "recommended": True, "text": "The best.", "hours": "1,083.3",
                                           "posted": "Posted 24 March, 2017."}
    with pytest.raises(CommunityError):  # 看不懂的页面不能当成“空”
        parse_reviews("<html>Sorry</html>")
    assert parse_details("<profile><customURL>x</customURL><summary><![CDATA[a<br>b]]></summary></profile>") == {
        "custom_url": "x", "summary": "a\nb"}


def test_aliases():
    rows = [{"newname": "b &amp; c", "timechanged": "1 Dec @ 1:00am"}, {"newname": "a", "timechanged": "x"}, {"newname": "a", "timechanged": "y"}]
    assert parse_aliases(rows) == ["b & c", "a"] and parse_aliases([]) == []
    with pytest.raises(CommunityError):
        parse_aliases({"success": 2})


def community(handler):
    async def nosleep(_):
        pass

    return CommunityClient(transport=httpx.MockTransport(handler), sleep=nosleep)


def test_blocked_pauses_everything(world):  # noqa: F811
    hits = []

    def handler(req):
        hits.append(req)
        return httpx.Response(429)

    c = make(world)
    c.community = community(handler)
    c.add_target(A)
    world.player(A)
    go(c, world, 60)
    assert asyncio.run(c.run_community_job()) is False
    assert asyncio.run(c.run_community_job()) is False
    assert len(hits) == 1 and c.community_paused_until == world.now + 3600
    again = Collector(c.con, c.client, c.cfg, c.clock, community(handler))  # 重启后继续等
    assert asyncio.run(again.run_community_job()) is False and len(hits) == 1


def test_login_redirect_is_blocked():
    def handler(req):
        if req.url.path.startswith("/login"):
            return httpx.Response(200, text="login")
        return httpx.Response(302, headers={"location": "https://steamcommunity.com/login/home"})

    with pytest.raises(CommunityBlocked):
        asyncio.run(community(handler).reviews(A))


def test_items_added_and_removed(world):  # noqa: F811
    c = make(world)
    c.add_target(A)
    one, two = Item("1", 1.0, {"text": "a"}), Item("2", 2.0, {"text": "b"})
    c._sync_items(A, "comment", Page([one], True))
    assert kinds(c) == [] and past(c) == [("comment_added", 1.0)]  # 旧留言按真实时间补进动态
    c._sync_items(A, "comment", Page([two, one], True))
    assert kinds(c) == ["comment_added"]
    c._sync_items(A, "comment", Page([two], False))  # 列表不完整，不判断消失
    c._sync_items(A, "comment", Page([two], True))
    assert kinds(c) == ["comment_added"]
    c._sync_items(A, "comment", Page([two], True))
    assert kinds(c) == ["comment_added", "comment_removed"]


def test_opened_friend_community_pages(world):  # noqa: F811
    c, b = make(world), sid(1)
    c.community = community(lambda req: httpx.Response(500))
    c.add_target(A)
    world.friends = {A: [b]}
    world.player(A)
    world.player(b)
    go(c, world, 120)
    c.con.execute("DELETE FROM jobs WHERE steamid = ? AND kind IN ('details', 'comments', 'reviews', 'aliases', 'group_names')", (A,))

    class Fake:
        async def group(self, gid):
            return {"name": f"组{gid}", "url": gid, "avatar": None}

        async def comments(self, steamid):
            return Page([Item("1", 5, {"author": "x", "text": "hi"})], True)

        async def reviews(self, steamid):
            return Page([], True)

    async def groups(steamid):
        return [str(i) for i in range(7)]

    c.community, c.client.groups = Fake(), groups
    assert c.view(b, "items")
    go(c, world, 60)
    for _ in range(6):
        asyncio.run(c.run_community_job())
    assert c.view(b, "items") is False
    assert c.con.execute("SELECT COUNT(*) FROM groups").fetchone()[0] == 7  # 群组名分两批读完
    assert c.con.execute("SELECT COUNT(*) FROM items WHERE steamid = ? AND kind = 'comment'", (b,)).fetchone()[0] == 1
    assert c.con.execute("SELECT COUNT(*) FROM events WHERE steamid = ? AND kind = 'comment_added'", (b,)).fetchone()[0] == 0
