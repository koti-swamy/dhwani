"""Tells people when a newer Dhwani is out. GitHub is asked for the newest release about once a day, and gets nothing about the library."""
from __future__ import annotations

import os
import re
import threading
import time
from typing import Any

import httpx

VERSION = "1.2.0"  # a release tag must match this: the Docker workflow checks it
LATEST = "https://api.github.com/repos/koti-swamy/dhwani/releases/latest"  # leaves out drafts and trial versions
DAY = 24 * 3600
RETRY = 3600  # after a failure, such as no internet

_lock = threading.Lock()
_release: dict[str, Any] | None = None
_next_check = float("-inf")


def _numbers(version: str) -> tuple[int, ...] | None:
    found = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version.strip())
    return tuple(int(n) for n in found.groups()) if found else None


def _fetch() -> dict[str, Any]:
    reply = httpx.get(LATEST, headers={"Accept": "application/vnd.github+json"}, timeout=8, follow_redirects=True)
    reply.raise_for_status()
    return reply.json()


def news(body: str, most: int = 6) -> list[str]:
    """The points of the release notes as plain text, up to the part on how to update."""
    points = []
    for line in body.splitlines():
        if re.match(r"#+\s*(update|good to know)\b", line, re.I):
            break
        if point := re.match(r"[-*]\s+(.+)", line):
            text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", point[1])
            points.append(re.sub(r"\*\*|`", "", text).strip())
    return points[:most]


def _newest() -> dict[str, Any] | None:
    global _release, _next_check
    if os.environ.get("DHWANI_UPDATE_CHECK", "").strip() == "0":
        return None
    with _lock:  # several open pages ask only once
        if time.monotonic() >= _next_check:
            try:
                _release = _fetch()
                _next_check = time.monotonic() + DAY
            except (httpx.HTTPError, ValueError):
                _next_check = time.monotonic() + RETRY
        return _release


def status() -> dict[str, Any]:
    found = _newest() or {}
    tag = str(found.get("tag_name") or "")
    newest = _numbers(tag)
    newer = newest is not None and newest > _numbers(VERSION)
    return {
        "current": VERSION,
        "latest": tag.lstrip("v") if newer else None,
        "news": news(str(found.get("body") or "")) if newer else [],
        "docker": bool(os.environ.get("DHWANI_PHONE_PORTS")),
        "link": os.environ.get("DHWANI_UPDATE_LINK") == "1",  # the setup added what the Update button opens
    }
