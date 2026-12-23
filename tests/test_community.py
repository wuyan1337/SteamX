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
    parse_guides,
    parse_media,
    parse_reviews,
)
from test_engine import A, go, kinds, make, past, world  # noqa: F401

COMMENT = """<div class="commentthread_comment responsive_body_text" id="comment_{id}">
<div class="commentthread_comment_author"><a class="hoverunderline commentthread_author_link" data-miniprofile="22202"><bdi>Bob</bdi></a>
<div class="commentthread_comment_timestamp"></div><div class="commentthread_comment_timestamp" data-timestamp="1797834930">20 Dec</div></div>
<div class="commentthread_comment_text" id="comment_content_{id}"> &lt;b&gt;hi&lt;/b&gt;<br>there </div></div>"""
SHOT = """<a href="x" class="profile_media_item modalContentLink   ugc" data-appid="526870" data-publishedfileid="336">
<div style="background-image: url('https://images.steamusercontent.com/ugc/1/2/');" class="imgWallItem  ">
<div class="imgWallHoverDescription "><q class="ellipsis">peak</q></div></div></a>"""
GUIDE = """<div class="workshopItemCollectionContainer"><a class="workshopItemCollection ugc" href="https://steamcommunity.com/sharedfiles/filedetails/?id=298&x=1">
<img class="fileRating" src="5-star.png"><div class="workshopItemTitle">Pro Tips</div><div class="workshopItemShortDesc"> How to. </div></a></div>"""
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


def test_screenshots_reviews_details():
    s = parse_media(SHOT)
    assert s.complete and s.items[0].id == "336" and s.items[0].data == {
        "appid": 526870, "image": "https://images.steamusercontent.com/ugc/1/2/", "title": "peak"}
    assert parse_media("X has no screenshots available for your viewing.").items == []
    # 只列出 54 张里的一部分时不能判断“消失”
    assert not parse_media(SHOT + "<div>Showing 1 - 50 of 54</div>").complete
    assert not parse_media(SHOT + '<a class="pagingPageLink" href="?p=2">2</a>').complete
    assert parse_media(SHOT + "<div>Showing 1 - 1 of 1</div>").complete
    g = parse_guides(GUIDE)
    assert g.complete and g.items == [Item("298", None, {"title": "Pro Tips", "text": "How to.", "image": None})]
    assert parse_guides('<div id="no_items">No matching files</div>').items == []
    r = parse_reviews(REVIEW).items[0]
    assert r.id == "365360" and r.data == {"appid": 365360, "recommended": True, "text": "The best.", "hours": "1,083.3",
                                           "posted": "Posted 24 March, 2017."}
    for parse in (parse_media, parse_guides, parse_reviews):  # 看不懂的页面不能当成“空”
        with pytest.raises(CommunityError):
            parse("<html>Sorry</html>")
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
        asyncio.run(community(handler).screenshots(A))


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
