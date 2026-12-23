"""公开社区页面（没有官方接口的部分）。单并发、至少间隔 5 秒；遇到限流或验证页立即停下，不重试、不绕过。"""
from __future__ import annotations

import asyncio
import html
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from xml.etree import ElementTree

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from .steamid import account_id_to_steamid64

BASE = "https://steamcommunity.com"
GROUP_BASE = 103582791429521408
SPACING = 5.0


class CommunityError(RuntimeError):
    """页面读不懂或暂时失败：不能据此认为内容被删除。"""


class CommunityBlocked(CommunityError):
    """被限流或要求验证，应暂停整个来源。"""


@dataclass
class Item:
    id: str
    at: float | None
    data: dict[str, Any]


@dataclass
class Page:
    items: list[Item]
    complete: bool  # 是否已列出全部；不完整时不能判断“消失”


def _text(node: Any) -> str:
    return re.sub(r"[ \t\r\f\v]+", " ", node.text(separator="\n") if node else "").strip()


def parse_comments(payload: dict[str, Any]) -> Page:
    if payload.get("success") is not True:
        raise CommunityError("评论区读取失败")
    items = []
    for c in HTMLParser(payload.get("comments_html", "")).css(".commentthread_comment"):
        stamp, author = c.css_first("[data-timestamp]"), c.css_first(".commentthread_author_link")
        if not (stamp and author and (c.id or "").startswith("comment_")):
            raise CommunityError("评论格式有变化")
        items.append(Item(c.id.removeprefix("comment_"), float(stamp.attributes["data-timestamp"]), {
            "author": _text(author),
            "author_id": account_id_to_steamid64(int(author.attributes["data-miniprofile"])),
            "text": _text(c.css_first(".commentthread_comment_text")),
        }))
    return Page(items, len(items) >= int(payload.get("total_count", 0)))


def _complete(tree: HTMLParser, source: str, count: int) -> bool:
    """只读第一页。页面写了总数就按总数判断，否则看有没有翻页链接。"""
    total = re.search(r"Showing [\d,]+\s*-\s*[\d,]+ of ([\d,]+)", source)
    if total:
        return count >= int(total[1].replace(",", ""))
    return not tree.css("a.pagebtn, a.pagelink, a.pagingPageLink")


def _is_empty(tree: HTMLParser, source: str) -> bool:
    """必须看到 Steam 明确说没有，否则可能只是页面变了。"""
    return bool(tree.css_first("#no_items") or re.search(r"has no (screenshots|artwork|images|guides) available", source))


def parse_media(source: str) -> Page:
    """截图和作品共用的网格页。"""
    tree, items = HTMLParser(source), []
    for a in tree.css("a.profile_media_item[data-publishedfileid]"):
        style = (a.css_first(".imgWallItem") or a).attributes.get("style") or ""
        image = re.search(r"url\('(https://images\.steamusercontent\.com/[^']+)'\)", style)
        inner = a.css_first(".imgWallItem img[src]")
        fallback = (inner.attributes["src"] or "") if inner else ""
        items.append(Item(a.attributes["data-publishedfileid"], None, {
            "appid": int(a.attributes.get("data-appid") or 0),
            "image": image[1] if image else fallback if fallback.startswith("https://images.steamusercontent.com/") else None,
            "title": _text(a.css_first(".imgWallHoverDescription q")),
        }))
    if not items and not _is_empty(tree, source):
        raise CommunityError("截图或作品页格式有变化")
    return Page(items, _complete(tree, source, len(items)))


def parse_guides(source: str) -> Page:
    tree, items = HTMLParser(source), []
    for a in tree.css("a.workshopItemCollection"):
        fid = re.search(r"[?&]id=(\d+)", a.attributes.get("href") or "")
        title = _text(a.css_first(".workshopItemTitle"))
        if not (fid and title):
            raise CommunityError("指南页格式有变化")
        img = a.css_first("img.workshopItemPreviewImage")
        image = (img.attributes.get("src") or "") if img else ""
        items.append(Item(fid[1], None, {
            "title": title, "text": _text(a.css_first(".workshopItemShortDesc")),
            "image": image if image.startswith("https://images.steamusercontent.com/") else None,
        }))
    if not items and not _is_empty(tree, source):
        raise CommunityError("指南页格式有变化")
    return Page(items, _complete(tree, source, len(items)))


def parse_reviews(source: str) -> Page:
    tree, items = HTMLParser(source), []
    for box in tree.css(".review_box"):
        link = box.css_first(".vote_header .title a")
        appid = re.search(r"/recommended/(\d+)", (link and link.attributes.get("href")) or "")
        if not appid:
            raise CommunityError("评测页格式有变化")
        items.append(Item(appid[1], None, {
            "appid": int(appid[1]), "recommended": _text(link) == "Recommended",
            "text": _text(box.css_first(".content"))[:4000],
            "hours": _text(box.css_first(".hours")).split(" hrs")[0], "posted": _text(box.css_first(".posted")).split("\n")[0],
        }))
    if not items:
        raise CommunityError("评测页格式有变化")
    return Page(items, not tree.css("a.pagebtn"))


def _xml(text: str, root: str) -> ElementTree.Element:
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise CommunityError("意外的 XML 内容")
    try:
        doc = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        raise CommunityError("资料 XML 无法解析") from None
    if doc.tag != root:
        raise CommunityError("资料 XML 格式有变化")
    return doc


def parse_details(text: str) -> dict[str, str]:
    doc = _xml(text, "profile")
    return {"custom_url": (doc.findtext("customURL") or "").strip(),
            "summary": _text(HTMLParser(doc.findtext("summary") or "").body)}


def parse_aliases(payload: Any) -> list[str]:
    """Steam 只给最近的若干个，新的在前。"""
    if not isinstance(payload, list) or not all(isinstance(x, dict) and isinstance(x.get("newname"), str) for x in payload):
        raise CommunityError("曾用名格式有变化")
    return list(dict.fromkeys(html.unescape(x["newname"]).strip() for x in payload if x["newname"].strip()))


class CommunityClient:
    def __init__(
        self, *, transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep, on_call: Callable[[str], None] = lambda _m: None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=BASE, timeout=15, transport=transport, follow_redirects=True, max_redirects=3, headers={"User-Agent": "steamx"}
        )
        self._sleep, self._last, self.on_call = sleep, 0.0, on_call

    async def close(self) -> None:
        await self._http.aclose()

    async def _get(self, path: str, **params: Any) -> httpx.Response:
        await self._sleep(max(0.0, SPACING - (time.monotonic() - self._last)))
        self.on_call("community")
        try:
            resp = await self._http.get(path, params={"l": "english", **params})
        except httpx.HTTPError as exc:
            raise CommunityError(f"社区页面网络错误 {type(exc).__name__}") from None
        finally:
            self._last = time.monotonic()
        if resp.status_code in (403, 429):
            raise CommunityBlocked(f"社区页面返回 {resp.status_code}")
        if resp.url.host != "steamcommunity.com" or resp.url.path.startswith("/login"):
            raise CommunityBlocked("社区页面要求登录或验证")
        if resp.status_code != 200:
            raise CommunityError(f"社区页面返回 {resp.status_code}")
        return resp

    async def comments(self, steamid: str) -> Page:
        resp = await self._get(f"/comment/Profile/render/{steamid}/-1/", start=0, count=50)
        try:
            return parse_comments(resp.json())
        except ValueError:
            raise CommunityError("评论区返回的不是 JSON") from None

    async def screenshots(self, steamid: str) -> Page:
        resp = await self._get(f"/profiles/{steamid}/screenshots/", appid=0, sort="newestfirst", browsefilter="myfiles", view="grid")
        return parse_media(resp.text)

    async def artworks(self, steamid: str) -> Page:
        resp = await self._get(f"/profiles/{steamid}/images/", appid=0, sort="newestfirst", browsefilter="myfiles", view="grid")
        return parse_media(resp.text)

    async def guides(self, steamid: str) -> Page:
        return parse_guides((await self._get(f"/profiles/{steamid}/myworkshopfiles/", section="guides", numperpage=30)).text)

    async def reviews(self, steamid: str) -> Page:
        resp = await self._get(f"/profiles/{steamid}/recommended/")
        if "recommended" not in resp.url.path:  # 没写过评测时跳回主页
            if "g_rgProfileData" not in resp.text:
                raise CommunityError("评测页跳转到了未知页面")
            return Page([], True)
        return parse_reviews(resp.text)

    async def details(self, steamid: str) -> dict[str, str]:
        return parse_details((await self._get(f"/profiles/{steamid}/", xml=1)).text)

    async def aliases(self, steamid: str) -> list[str]:
        try:
            return parse_aliases((await self._get(f"/profiles/{steamid}/ajaxaliases/")).json())
        except ValueError:
            raise CommunityError("曾用名返回的不是 JSON") from None

    async def group(self, gid: str) -> dict[str, str]:
        doc = _xml((await self._get(f"/gid/{GROUP_BASE + int(gid)}/memberslistxml/", xml=1)).text, "memberList")
        return {k: (doc.findtext(f"groupDetails/{t}") or "").strip()
                for k, t in (("name", "groupName"), ("url", "groupURL"), ("avatar", "avatarMedium"))}
