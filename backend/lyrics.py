"""Find lyrics on LRCLIB (free, no key).

Only the song's title, artist and film are ever sent. Everything else, such as
comparing lengths, happens on this laptop.
"""
from __future__ import annotations

import random
import re
import threading
import time
from typing import Any

import httpx

from sounds import sound_similarity

API = "https://lrclib.net/api/search"
USER_AGENT = "LocalMusicPlayer/1.0"
PAUSE = 0.5  # LRCLIB asks for one request at a time with a short delay
SHORTLIST = 5
TITLE_MATCH = 70
NOT_ARTISTS = {"", "various artists", "unknown artist"}

_lock = threading.Lock()
_next_request = 0.0


class LyricsUnavailable(Exception):
    """LRCLIB could not be asked. This is not the same as having no lyrics."""

    def __init__(self, message: str, retry_after: float = 0):
        super().__init__(message)
        self.retry_after = retry_after


MAX_NAMES = 3
NOT_NAMES = re.compile(
    r"(?:from\b.*|(?:telugu|tamil|hindi|kannada|malayalam|punjabi|official|full|lyrical?|video|audio|music|movie|film|theme|songs?"
    r"|instrumental|background|score|\s)+)", re.I,
)


def clean_title(title: str) -> str:
    title = re.split(r"[|｜]", title or "")[0]
    title = re.sub(r"[(\[][^)\]]*[)\]]?", " ", title)
    title = re.sub(r"\s-\s*from\b.*$", " ", title, flags=re.I)
    title = re.sub(r"[-–\s]*\b(?:official|full|lyrical?|video|audio)\b(?:\s+(?:official|full|music|video|audio|song))*\s*$", "", title, flags=re.I)
    return re.sub(r"\s+", " ", title).strip(" -–:,\"'")


def song_names(title: str) -> list[str]:
    """What the song may be called, likeliest first. Video titles are often "Film - Song Video" or "Song | Film | Singer"."""
    plain = re.sub(r"[(\[][^)\]]*[)\]]?", " ", title or "")
    plain = re.sub(r"\b(?:ft|feat)\b\.?.*$|\b(?:4k|8k|hd)\b", " ", plain, flags=re.I)
    names = [clean_title(plain)]
    for part in re.split(r"[|｜]|\s[-–]\s", plain):
        name = clean_title(part)
        if len(name) > 1 and not NOT_NAMES.fullmatch(name):
            names.append(name)
    unique = {n.lower(): n for n in reversed(names) if n}
    return [unique.pop(n.lower()) for n in names if n.lower() in unique][:MAX_NAMES]


def _ask(params: dict[str, str], client: httpx.Client) -> list[dict[str, Any]]:
    global _next_request
    with _lock:
        time.sleep(max(0.0, _next_request - time.monotonic()))
        try:
            resp = client.get(API, params=params, headers={"User-Agent": USER_AGENT})
        except httpx.HTTPError as exc:
            _next_request = time.monotonic() + PAUSE
            raise LyricsUnavailable(f"LRCLIB can't be reached: {type(exc).__name__}") from exc
        wait = PAUSE
        if resp.status_code in (429, 503):
            value = resp.headers.get("retry-after", "")
            wait = (float(value) if value.isdigit() else 60.0) * random.uniform(1.0, 1.3)
        _next_request = time.monotonic() + wait
    if resp.status_code in (429, 503):
        raise LyricsUnavailable("LRCLIB asked us to wait", wait)
    try:
        found = resp.json() if resp.status_code == 200 else None
    except ValueError:
        found = None
    if not isinstance(found, list):
        raise LyricsUnavailable(f"LRCLIB answered with HTTP {resp.status_code}")
    return [r for r in found if isinstance(r, dict)]


def search(title: str, artist: str = "", movie: str = "", client: httpx.Client | None = None) -> list[dict[str, Any]]:
    """Every LRCLIB record for this song's title, film and artist."""
    names = song_names(title)
    if not names:
        return []
    queries = [{"track_name": name} for name in names]
    if movie:
        queries.append({"track_name": names[0], "album_name": movie})
    if artist.strip().lower() not in NOT_ARTISTS:
        queries += [{"track_name": name, "artist_name": artist} for name in names]
    found: dict[int, dict[str, Any]] = {}
    own = client or httpx.Client(timeout=15)
    try:
        for query in queries:
            for record in _ask(query, own):
                found.setdefault(record.get("id"), record)
    finally:
        if client is None:
            own.close()
    return list(found.values())


def _same_title(ours: str, theirs: str) -> float:
    """How alike two titles are. "Aww Tuzo" may also be the start of "Aww Tuzo Mogh Kortha"."""
    a, b = f"{ours.lower()} ", f"{theirs.lower()} "
    begins = min(len(a), len(b)) > 5 and (a.startswith(b) or b.startswith(a))
    return max(sound_similarity(ours, theirs), TITLE_MATCH if begins else 0)


def shortlist(records: list[dict[str, Any]], title: str, artist: str, movie: str, duration: float) -> list[dict[str, Any]]:
    """The likeliest records first. Artist, film and length only change the order:
    the library often names the composer, and a video is often longer or shorter than the song."""
    names = song_names(title)
    ranked = []
    for r in records:
        if r.get("instrumental") or not (r.get("syncedLyrics") or r.get("plainLyrics")):
            continue
        theirs = clean_title(r.get("trackName") or "")
        same, name = max(((_same_title(n, theirs), n) for n in names), default=(0, ""), key=lambda x: x[0])
        if same < TITLE_MATCH:
            continue
        credits = f"{r.get('artistName') or ''} {r.get('albumName') or ''} {r.get('trackName') or ''}".lower()
        # The rest of a video title names the film or the singer
        same += 25 * any(n != name and name not in n and n.lower() in credits for n in names)
        score = same
        score += 25 * bool(movie and movie.lower() in credits)
        score += 20 * bool(artist.lower() not in NOT_ARTISTS and artist.lower() in credits)
        score += 30 * bool(r.get("syncedLyrics"))
        score -= min(30.0, abs((r.get("duration") or 0) - duration) / 4)
        ranked.append((score, r))
    ranked.sort(key=lambda x: -x[0])
    picked, seen = [], set()
    for _, r in ranked:
        text = re.sub(r"\s+", " ", r.get("syncedLyrics") or r.get("plainLyrics"))
        if text not in seen:  # the same lyrics are often uploaded several times
            seen.add(text)
            picked.append(r)
    return picked[:SHORTLIST]


def parse_lrc(text: str) -> list[tuple[float, str]]:
    """[(seconds, line)] from LRC text, in time order. Lines may carry several times."""
    offset = re.search(r"\[offset:\s*([+-]?\d+)\s*\]", text or "", re.I)
    early = int(offset[1]) / 1000 if offset else 0.0  # positive means show sooner
    lines = []
    for row in (text or "").splitlines():
        stamps = re.match(r"\s*((?:\[\d+:\d+(?:[.:]\d+)?\]\s*)+)(.*)", row)
        if not stamps:
            continue
        words = re.sub(r"<\d+:\d+(?:[.:]\d+)?>", "", stamps[2]).strip()
        for m, s, frac in re.findall(r"\[(\d+):(\d+)(?:[.:](\d+))?\]", stamps[1]):
            lines.append((max(0.0, int(m) * 60 + int(s) + float(f"0.{frac or 0}") - early), words))
    return sorted(lines, key=lambda x: x[0])
