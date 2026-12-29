"""Find pages that have a song's lyrics, by searching the web for lines that were heard in it.

Uses Brave's search service, which needs a key (DHWANI_SEARCH_KEY). Without one nothing is searched.
Only the heard lines are sent. Pages are read to compare them with the singing, and are not kept.
"""
from __future__ import annotations

from html.parser import HTMLParser
import ipaddress
import os
import re
import socket
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

import settings  # noqa: F401  (reads .env first)
import untimed

API = "https://api.search.brave.com/res/v1/web/search"
RESULTS = 5
MOST_BYTES = 2_000_000
MOST_MOVES = 3  # redirects
BLOCK = 60  # lines of a page compared at once, so that the rest of a long page can't agree by chance
USER_AGENT = "LocalMusicPlayer/1.0"


class SearchUnavailable(Exception):
    pass


def key() -> str:
    return os.environ.get("DHWANI_SEARCH_KEY", "").strip()


def search(line: str, language: str = "") -> list[dict[str, str]]:
    """[{title, url}] for a line of lyrics."""
    try:
        reply = httpx.get(
            API, params={"q": f"{line} {language} song lyrics".replace("  ", " "), "count": RESULTS},
            headers={"X-Subscription-Token": key(), "Accept": "application/json"}, timeout=15,
        )
    except httpx.HTTPError as exc:
        raise SearchUnavailable(f"can't be reached: {type(exc).__name__}") from exc
    if reply.status_code in (401, 403, 422):
        raise SearchUnavailable("the key was refused. Check DHWANI_SEARCH_KEY")
    if reply.status_code in (402, 429):
        raise SearchUnavailable("the key has no searches left for now")
    try:
        reply.raise_for_status()
        found = (reply.json().get("web") or {}).get("results") or []
    except (httpx.HTTPError, ValueError) as exc:
        raise SearchUnavailable(f"answered with HTTP {reply.status_code}") from exc
    return [{"title": re.sub(r"<[^>]+>", "", r.get("title") or ""), "url": r["url"]} for r in found if r.get("url")]


def _public(url: str) -> bool:
    """Whether a page is on the internet. One at home could be a router or another private device."""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    try:
        found = socket.getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM)
    except (OSError, ValueError):
        return False
    return bool(found) and all(ipaddress.ip_address(f[4][0].partition("%")[0]).is_global for f in found)


class _Text(HTMLParser):
    HIDDEN = {"script", "style", "noscript", "svg", "head"}
    INLINE = {"a", "b", "i", "em", "strong", "span", "font", "u", "mark"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        self.hidden += tag in self.HIDDEN
        if tag not in self.INLINE:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        self.hidden = max(0, self.hidden - (tag in self.HIDDEN))
        if tag not in self.INLINE:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


def read(url: str) -> str:
    """The text of a page, or "" if it can't be read."""
    try:
        with httpx.Client(timeout=10, headers={"User-Agent": USER_AGENT}) as client:
            for _ in range(MOST_MOVES + 1):
                if not _public(url):
                    return ""
                with client.stream("GET", url) as reply:
                    if reply.is_redirect:
                        url = urljoin(url, reply.headers.get("location", ""))
                        continue
                    if reply.status_code != 200 or "html" not in reply.headers.get("content-type", ""):
                        return ""
                    body = b""
                    for piece in reply.iter_bytes():
                        body += piece
                        if len(body) > MOST_BYTES:
                            break
                    page = _Text()
                    page.feed(body[:MOST_BYTES].decode(reply.encoding or "utf-8", "replace"))
                    return "".join(page.parts)
    except (httpx.HTTPError, httpx.InvalidURL, LookupError, ValueError):
        pass
    return ""


def alike(text: str, words: list[Any], language: str = "") -> float:
    """How much of what was heard is in the part of a page that fits it best, 0 to 1."""
    lines = untimed.split(text, language)
    return max((untimed.alike(lines[at : at + BLOCK], words) for at in range(0, max(1, len(lines) - BLOCK // 2), BLOCK // 2)), default=0.0)
