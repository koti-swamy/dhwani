"""Check a new song's details in Apple's public music catalogue (no account or key needed).

YouTube titles are written by whoever uploaded the video. A catalogue entry is used only when its title matches
and at least two more facts agree (film, singer, length, language) with none against it. Otherwise nothing is
changed and the likely songs are offered to the user. Only words from the video's title are sent.
"""
from __future__ import annotations

import re
import threading
import time
from typing import Any

import httpx
from rapidfuzz import fuzz

from indexer import parse_movie
from sounds import phonetic_key

API = "https://itunes.apple.com/search"
SAME_TITLE = 88
SAME_LENGTH = 4  # seconds
MAX_SEARCHES = 3
PACE = 3.5  # seconds between background searches
BUSY_WAITS = (20, 40, 60)  # seconds; Apple refuses more than about 20 searches a minute
GENRES = {
    "telugu": "Telugu", "tamil": "Tamil", "bollywood": "Hindi", "hindi": "Hindi", "malayalam": "Malayalam",
    "kannada": "Kannada", "marathi": "Marathi", "punjabi": "Punjabi", "bengali": "Bengali",
}
_LANGUAGES = "|".join(sorted({v.lower() for v in GENRES.values()}))
SOUNDTRACK = re.compile(r"\s*[(\[-]?\s*original (?:motion picture|movie|film|background) (?:soundtrack|score).*$", re.I)
_OTHER_VERSION = re.compile(
    r"\b(?:remix|karaoke|cover|lo-?fi|reprise|instrumental|slowed|reverb|mashup|tribute|unplugged|8d|dj|ringtone|workout|mix)\b", re.I
)
_FILLER = re.compile(
    rf"\b(?:official|full|lyrical?|lyrics|with|music|videos?|audio|songs?|movie|film|title|hd|4k|8k|{_LANGUAGES})\b|#", re.I
)


class CatalogueUnavailable(Exception):
    pass


class CatalogueBusy(CatalogueUnavailable):
    pass


def _fetch(term: str) -> list[dict[str, Any]]:
    try:
        reply = httpx.get(
            API, params={"term": term, "country": "IN", "media": "music", "entity": "song", "limit": 50}, timeout=10
        )
        if reply.status_code in (403, 429):
            raise CatalogueBusy("too many searches")
        reply.raise_for_status()
        return reply.json().get("results") or []
    except (httpx.HTTPError, ValueError) as exc:
        raise CatalogueUnavailable(f"{type(exc).__name__}: {exc}") from exc


_pace = threading.Lock()
_last_search = 0.0


def _search(term: str, patient: bool) -> list[dict[str, Any]]:
    """Background work (`patient`) keeps to a pace Apple allows, so it doesn't lock out someone adding a song."""
    global _last_search
    if patient:
        with _pace:
            wait = _last_search + PACE - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            _last_search = time.monotonic()
    for wait in BUSY_WAITS if patient else ():
        try:
            return _fetch(term)
        except CatalogueBusy:
            time.sleep(wait)
    return _fetch(term)


def _plain(text: str) -> str:
    return re.sub(r"[^\w]+", "", (text or "").lower())


def _bare(title: str) -> str:
    """A track name without (From "Film"), (feat. Someone) and the like."""
    return re.sub(r"\s*[(\[].*$", "", title or "").strip() or (title or "").strip()


def tagless(text: str) -> str:
    """"#GulabiSadi" as "Gulabi Sadi"."""
    return re.sub(r"#(\w+)", lambda tag: re.sub(r"(?<=[a-z])(?=[A-Z])", " ", tag.group(1)), text or "")


def alike(a: str, b: str) -> bool:
    if not _plain(a) or not _plain(b):
        return False
    return any(
        max(fuzz.ratio(_plain(x), _plain(y)), fuzz.ratio(phonetic_key(x), phonetic_key(y))) >= SAME_TITLE
        for x, y in ((a, b), (_once(a), _once(b)))
    )


def _once(text: str) -> str:
    """Without words said again: "Jimmy Jimmy Aaja" is also written "Jimmy Jimmy Jimmy Aaja"."""
    return " ".join(dict.fromkeys(text.lower().split()))


def same_film(a: str, b: str) -> bool:
    a, b = _plain(a), _plain(b)
    return alike(a, b) or (min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)))


def names(info: dict[str, Any], film: str, title: str = "") -> list[str]:
    """Parts of the video's title that may be the song's name, most likely first."""
    raw = re.sub(r"[(\[][^)\]]*[)\]]", " ", tagless(info.get("title") or ""))
    parts = [title, info.get("track") or "", *re.split(r"[|｜]+|\s+(?:ll|II)\s+|\s+[-–:：]\s+|:\s", raw)]
    found: list[str] = []
    for part in parts:
        name = re.sub(r"\s+", " ", _FILLER.sub(" ", _bare(part))).strip(" -–:,.\"“”'")
        if len(_plain(name)) >= 2 and not any(alike(name, n) for n in found):
            found.append(name)
    songs = [n for n in found if not (film and same_film(n, film))]
    return (songs + [n for n in found if n not in songs])[:6]  # a title song has its film's name


def _film(record: dict[str, Any]) -> str:
    album = record.get("collectionName") or ""
    film = parse_movie(record.get("trackName") or "") or parse_movie(album)
    if not film and SOUNDTRACK.search(album):
        film = SOUNDTRACK.sub("", album)
    return re.sub(rf"\s*[(\[](?:{_LANGUAGES})[)\]]\s*$", "", film, flags=re.I).strip(" -")


def _facts(record: dict[str, Any], info: dict[str, Any], film: str) -> set[str] | None:
    """What agrees between the record and the video, or None if something speaks against it."""
    title = info.get("title") or ""
    words = " ".join([title, info.get("album") or "", info.get("description") or "", " ".join(info.get("tags") or [])])
    credited = " ".join([words, info.get("artist") or "", " ".join(info.get("artists") or []), info.get("channel") or ""])
    theirs = _film(record)
    facts: set[str] = set()
    if film and theirs:
        if not same_film(film, theirs):
            return None
        facts.add("film")
    elif len(_plain(theirs)) >= 4 and not alike(theirs, _bare(record.get("trackName") or "")) and re.search(
        rf"(?<!\w){re.escape(theirs.lower())}(?!\w)", words.lower()
    ):
        facts.add("film")
    language = GENRES.get((record.get("primaryGenreName") or "").lower(), "").lower()
    if language:
        in_title = set(re.findall(rf"\b({_LANGUAGES})\b", title.lower()))
        if in_title and language not in in_title:
            return None
        if in_title or re.search(rf"\b{language}\b", words.lower()):
            facts.add("language")
    people = [_plain(p) for p in re.split(r",|&|\band\b|\bfeat\.?", record.get("artistName") or "")]
    if any(len(p) >= 5 and p in _plain(credited) for p in people):
        facts.add("singer")
    seconds = (record.get("trackTimeMillis") or 0) / 1000
    if seconds and abs(seconds - (info.get("duration") or 0)) <= SAME_LENGTH:
        facts.add("length")
    return facts


def _details(record: dict[str, Any]) -> dict[str, str]:
    guests = re.search(r"[(\[](?:feat|ft)\.?\s+([^)\]]+)", record.get("trackName") or "", re.I)
    artist = record.get("artistName") or ""
    return {
        "title": _bare(record.get("trackName") or ""),
        "artist": f"{artist}, {guests.group(1)}" if guests and artist else artist,
        "movie": _film(record),
        "language": GENRES.get((record.get("primaryGenreName") or "").lower(), ""),
        "release_date": (record.get("releaseDate") or "")[:10],
    }


def rank(
    info: dict[str, Any], film: str = "", title: str = "", patient: bool = False, language: str = ""
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """(confirmed details or None, every likely entry with the `facts` that agree, best first) for a video.

    `patient` waits while Apple is busy. `language` picks between a film's dubbed versions."""
    possible = names(info, film, title)
    searches = [f"{n} {film}" for n in possible[:1] if film] + possible
    matching: dict[tuple[str, str, str, str], tuple[dict[str, Any], set[str]]] = {}
    best: tuple[dict[str, Any], set[str]] | None = None
    for term in list(dict.fromkeys(searches))[:MAX_SEARCHES]:
        for record in _search(term, patient):
            name = record.get("trackName") or ""
            label = f"{name} {record.get('collectionName') or ''}"
            versions = {v.lower() for v in _OTHER_VERSION.findall(label)}
            if any(not re.search(rf"\b{re.escape(v)}\b", info.get("title") or "", re.I) for v in versions):
                continue
            if not any(alike(_bare(name), n) for n in possible):
                continue
            facts = _facts(record, info, film)
            if facts is not None:
                if _other_language(record, language):
                    facts.discard("language")  # a dubbed version, which the video may mention too
                key = (_plain(_bare(name)), _plain(_film(record)), record.get("artistName") or "", record.get("primaryGenreName") or "")
                if key not in matching or len(facts) > len(matching[key][1]):
                    matching[key] = (record, facts)
        best = _best(list(matching.values()), language)
        if best:
            break
    ranked = sorted(matching.values(), key=lambda m: (m is not best, -len(m[1]), _other_language(m[0], language), not _film(m[0])))
    found = [{**_details(record), "facts": sorted(facts)} for record, facts in ranked if facts]
    return (_details(best[0]) if best else None), found


def check(
    info: dict[str, Any], film: str = "", title: str = "", patient: bool = False, language: str = ""
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """(confirmed details or None, up to 3 films it may be from) for a video."""
    best, found = rank(info, film, title, patient, language)
    choices: list[dict[str, Any]] = []
    for details in [] if best else found:
        if details["movie"] and not any(same_film(details["movie"], c["movie"]) for c in choices):
            choices.append(details)
    return best, choices[:3]


def _other_language(record: dict[str, Any], language: str) -> bool:
    theirs = GENRES.get((record.get("primaryGenreName") or "").lower(), "")
    return bool(language and theirs and theirs != language)


def _best(matching: list[tuple[dict[str, Any], set[str]]], language: str = "") -> tuple[dict[str, Any], set[str]] | None:
    sure = [m for m in matching if len(m[1]) >= 2]
    if not sure:
        return None
    most = max(len(facts) for _, facts in sure)
    # Of equally good entries, one that names the film and is from its own soundtrack says the most
    top = sorted(
        (m for m in sure if len(m[1]) == most),
        key=lambda m: (_other_language(m[0], language), not _film(m[0]), not SOUNDTRACK.search(m[0].get("collectionName") or "")),
    )
    record, facts = top[0]
    # Length and language alone also fit other films' songs of the same name
    rivals = top if facts & {"film", "singer"} else matching
    films = [_film(r) for r, _ in rivals if _film(r)]
    if any(not same_film(f, films[0]) for f in films):
        return None
    if not facts & {"film", "singer"} and not _film(record):
        return None
    return top[0]
