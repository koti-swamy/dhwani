"""Add songs to the library from YouTube links the user supplies (one link or a CSV).

Links wait in the `imports` table and are downloaded one at a time, so a long CSV
continues after a restart. Only use it for songs you have the right to download.
"""
from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import threading
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from mutagen.mp3 import MP3

from fix_artists import CANONICAL, PLACEHOLDERS
from indexer import (
    COVERS_DIR,
    SONGS_DIR,
    get_conn,
    guess_artist,
    guess_category_and_mood,
    guess_language,
    library_lock,
    first_space,
    give,
    parse_movie,
)
import catalogue
import joint
import loudness
import songlyrics
from lyrics import LyricsUnavailable
from sounds import phonetic_key

HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
MAX_CSV_ROWS = 500
SEARCH_RESULTS = 10
MAX_SECONDS = 30 * 60
LYRICS_RECHECK_SECONDS = 600
CHECKING = "Checking lyrics"  # import steps shown to the user
LATER = "Lyrics come later"
NO_LYRICS = "Added without lyrics"
GETTING = "Getting lyrics"
WRITING = "Writing lyrics from the singing"
WRITING_NEXT = "Lyrics will be written after the downloads"
TIMING = "Timing each word of the lyrics"
TIMING_NEXT = "Words will be timed after the downloads"
CONFIRMED = "Details confirmed in the music catalogue"
UNSURE = "Details not confirmed. Please check them"
NO_CATALOGUE = "The music catalogue could not be reached. Please check the details"
DETAIL_FIELDS = ("title", "artist", "music_director", "singer", "movie", "language", "category", "mood")

_wake = threading.Event()
_start_lock = threading.Lock()
_worker: threading.Thread | None = None


class ImportProblem(Exception):
    """A problem worth showing to the user as is."""


def video_id(url: str) -> str:
    """The 11-character id of a single YouTube video, or "" for anything else."""
    url = (url or "").strip()
    if not re.match(r"https?://", url, re.IGNORECASE):
        url = "https://" + url
    try:
        parts = urlparse(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return ""
    if host not in HOSTS:
        return ""
    path = parts.path.strip("/").split("/")
    if host == "youtu.be":
        found = path[0]
    elif path[0] == "watch":
        found = (parse_qs(parts.query).get("v") or [""])[0]
    elif path[0] in ("shorts", "embed", "live") and len(path) > 1:
        found = path[1]
    else:
        found = ""
    return found if re.fullmatch(r"[A-Za-z0-9_-]{11}", found) else ""


def ffmpeg_dir() -> str:
    """Folder holding ffmpeg.exe, also when it was installed after this terminal was opened."""
    exe = shutil.which("ffmpeg")
    if exe:
        return str(Path(exe).parent)
    packages = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    match = next(packages.glob("Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe"), None) if packages.is_dir() else None
    return str(match.parent) if match else ""


def _ydl(**options: Any):
    try:
        import yt_dlp
    except ImportError as exc:
        raise ImportProblem("yt-dlp is not installed. Run: python -m pip install -r requirements.txt") from exc
    return yt_dlp.YoutubeDL(
        {
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "noplaylist": True,
            "socket_timeout": 20,
            "retries": 3,
            "js_runtimes": {"deno": {}, "node": {}},
            **options,
        }
    )


def _friendly(exc: Exception) -> str:
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(exc))
    text = re.sub(r"^ERROR:\s*(\[[^\]]+\]\s*[\w-]*:\s*)?", "", text).strip()
    return text[:300] or type(exc).__name__


def _clean_title(title: str) -> str:
    title = catalogue.tagless(re.split(r"[|｜]", title or "")[0])
    if re.search(r"[A-Za-z]", re.sub(r"\(.*?\)", "", title)):
        title = re.sub(r"\s*\([^()A-Za-z]*[^\x00-\x7f][^()A-Za-z]*\)", "", title)  # the same name in Indian letters
    title = re.sub(
        r"\s*[(\[](?:[^)\]]*\b(?:official|lyrical?|lyrics|full|hd|4k|audio|video)\b[^)\]]*)[)\]]", "", title, flags=re.I
    )
    title = re.sub(r"\s*[-–]?\s*\b(?:official|full|lyrical?)\s+(?:music\s+)?(?:video|song|audio)(?:\s+song)?\b", "", title, flags=re.I)
    title = re.sub(r"\s+[-–]\s*lyric(?:s|al)?\s*$", "", title, flags=re.I)
    return re.sub(r"\s+", " ", title).strip(" -–:,") or "Untitled"


_LANGUAGES = r"(?:telugu|tamil|hindi|kannada|malayalam|marathi)"
_MOVIE_LINE = re.compile(r"^\W*(?:album\s*/\s*)?(?:movie|film)(?:\s*name)?(?:\s*/\s*album)?\s*(?::-|[:：–-])\s*(\S.*)$", re.I | re.M)
_MOVIE_SONGS = re.compile(
    rf"^(.+?)\s+(?:(?:{_LANGUAGES}|full|video|audio|hd)\s+)*(?:movie(?:\s+(?:full|video|audio|hd|songs?))*|(?:video|audio)\s+songs)\b", re.I
)
# Words that describe a video. A "film" made only of these is not a name
_NOT_NAMES = re.compile(
    rf"\b(?:{_LANGUAGES}|latest|new|best|super|hits?|superhits?|old|all|time|top|full|video|audio|hd|4k|songs?|movies?|films?|back|to|"
    r"the|lyrical|lyrics|official|music|evergreen|melody|love|romantic|\d{4})\b", re.I
)


def _movie_name(text: str) -> str:
    """`text` tidied into a film name, or "" when it can't be one."""
    name = re.split(r"https?://|www\.|[|｜\n]|,\s|,$", text)[0]
    name = re.sub(rf"\s*[(\[]?\b{_LANGUAGES}(?:\s+(?:movie|film))?[)\]]?\s*$", "", name.strip(), flags=re.I)
    name = re.sub(r"\s+OST\s*$", "", name, flags=re.I)
    name = re.sub(r"\s+", " ", name).strip(" -–:;,.#*\"“”'")
    return name if len(name) <= 80 and re.search(r"\w", _NOT_NAMES.sub("", name)) else ""


def find_movie(info: dict[str, Any]) -> str:
    """Film a video's song is from, or "" unless YouTube's details clearly name one."""
    raw = info.get("title") or ""
    album = info.get("album") or ""
    for text in (raw, info.get("track") or "", album):
        if movie := parse_movie(text):
            return movie
    if catalogue.SOUNDTRACK.search(album) and (movie := _movie_name(catalogue.SOUNDTRACK.sub("", album))):
        return movie
    for line in _MOVIE_LINE.finditer(info.get("description") or ""):
        if movie := _movie_name(line.group(1)):
            return movie
    before = ""
    for part in re.split(r"[|｜]+|\s+ll\s+|\s+[-–:：]\s+", raw):
        named = _MOVIE_SONGS.match(part.strip())
        if named and (movie := _movie_name(named.group(1))):
            # "Orange - ఆరెంజ్ Telugu Movie Songs" gives the name in English first
            return movie if re.search(r"[A-Za-z0-9]", movie) else _movie_name(before) or movie
        before = part
    return ""


_COMPOSER_LINE = re.compile(r"^\W*(?:music(?: director| composer(?: by)?| composed by| by)?|composer|composition|composed by)\s*(?::-|[:：–-])\s*(\S.*)$", re.I | re.M)
_PRODUCER_LINE = re.compile(r"^\W*music (?:production|produced by)\s*(?::-|[:：–-])\s*(\S.*)$", re.I | re.M)
_JOBS_LINE = re.compile(r"^\W*([A-Za-z ]+(?:[/&,+][A-Za-z ]+)+?)\s*(?::-|[:：–-])\s*(\S.*)$", re.M)  # "Singer/Lyrics/Composer - Someone"
_SINGER_LINE = re.compile(r"^\W*(?:singers?(?: name)?|vocals?(?: by)?|sung by|playback singers?)\s*(?:(?::-|[:：–-])|(?<=sung by)(?=\s))\s*(\S.*)$", re.I | re.M)
_NOT_PEOPLE = re.compile(r"https?:|www\.|\b(?:music|records?|films?|movies?|entertainments?|productions?|series|label|lyrics|subscribe)\b", re.I)
SINGERS = {"Shreya Ghoshal", "Sid Sriram", "Arijit Singh", "S.P. Balasubrahmanyam", "Mallikarjun"}  # `guess_artist` knows these too


# One spelling per person, whatever the dots and spaces: "SS Thaman", "Thaman.S" and "S. Thaman" are one composer
_SPELLINGS = {
    re.sub(r"[^a-z]", "", spelled.lower()): name
    for spelled, name in [
        *CANONICAL.items(), *((name, name) for name in CANONICAL.values()), ("Manisarma", "Mani Sharma"),
        ("Haricharan", "Haricharan"), ("Sachin-Jigar", "Sachin-Jigar"), ("Arjith Singh", "Arijit Singh"),
    ]
}
_CREDIT_WORDS = re.compile(r"^(?:(?:performed|composed|sung|arranged|produced|written)\s+by|background score|bgm|male|female|maestro)\b\s*[:\-]?\s*", re.I)
_JOBS = re.compile(r"^(?:edited|video edited|produced|directed|mixed|mastered|arranged|programmed|composed|performed|written|recorded|chorus|(?:.*\s)?\w+ed\s+by\b.*)(?:\s+by)?$", re.I)


def _people(text: str) -> list[str]:
    """Names in a credit such as "Karthik, Chitra & Mano"."""
    names: list[str] = []
    text = re.sub(r"sachin\s*[-–]\s*jigar", "Sachin-Jigar", text or "", flags=re.I)
    for part in re.split(r"[,&/|｜;]|\s[-–]\s|\band\b|\bfeat\.?|\bft\.?", text, flags=re.I):
        part = _CREDIT_WORDS.sub("", part.strip())
        name = re.sub(r"\s+", " ", re.sub(r"[(\[].*?(?:[)\]]|$)", "", part)).strip(" -–:.@#*\"“”'")
        if name.isupper() and len(name) > 4:
            name = name.title()
        if not 2 <= len(name) <= 40 or _NOT_PEOPLE.search(name) or _JOBS.match(name) or name.lower() in PLACEHOLDERS:
            continue
        name = _SPELLINGS.get(re.sub(r"[^a-z]", "", name.lower()), name)
        if not any(catalogue.alike(name, n) for n in names):
            names.append(name)
    return names


def find_people(info: dict[str, Any]) -> tuple[str, str]:
    """(composer, singers) credited by the video; "" for what it does not say."""
    def credited(line: re.Pattern[str]) -> list[str]:
        return next((p for p in (_people(m.group(1)) for m in line.finditer(info.get("description") or "")) if p), [])

    def with_job(job: str) -> list[str]:
        for line in _JOBS_LINE.finditer(info.get("description") or ""):
            if any(re.fullmatch(job, j.strip(), re.I) for j in re.split(r"[/&,+]", line.group(1))) and (people := _people(line.group(2))):
                return people
        return []

    composers = credited(_COMPOSER_LINE) or with_job(r"music|music director|(?:music )?composer|composed(?: by)?|composition") or credited(_PRODUCER_LINE)
    singers = credited(_SINGER_LINE) or with_job(r"singers?|vocals?|sung(?: by)?")
    known = guess_artist(info.get("title") or "", "")
    if known in SINGERS:
        singers = singers or [known]
    elif known != "Various Artists":
        composers = composers or [known]
    return ", ".join(composers[:3]), ", ".join(singers[:6])


def _without_people(title: str, people: list[str]) -> str:
    """"Someone, Another - Song" without the people, if the video credits one of them."""
    before, dash, song = title.partition(" - ")
    named = _people(before) if dash else []
    return song.strip() if song.strip() and any(catalogue.alike(n, p) for n in named for p in people) else title


def describe(info: dict[str, Any]) -> dict[str, Any]:
    """Suggested library details for a video."""
    raw = info.get("title") or ""
    title = _clean_title(info.get("track") or raw)
    blob = f"{raw} {info.get('album') or ''} {' '.join(info.get('tags') or [])[:400]}"
    named = {w.capitalize() for w in re.findall(rf"\b{_LANGUAGES}\b", raw.lower())}
    language = named.pop() if len(named) == 1 else guess_language(raw, blob)
    category, mood = guess_category_and_mood(title, raw, language)
    composer, singer = find_people(info)
    artist = composer or singer or "Various Artists"
    if artist == "Various Artists":
        credited = info.get("artists") or [info.get("artist") or ""]
        artist = (credited[0] or "").split(",")[0].strip() or artist
    released = str(info.get("release_date") or info.get("upload_date") or "")
    title = _without_people(title, _people(f"{composer}, {singer}"))
    return {
        "video_id": info.get("id") or "",
        "title": title[:200],
        "artist": artist[:120],
        "music_director": composer[:200],
        "singer": singer[:200],
        "movie": find_movie(info)[:200],
        "language": language,
        "category": category,
        "mood": mood,
        "duration": int(info.get("duration") or 0),
        "release_date": f"{released[:4]}-{released[4:6]}-{released[6:8]}" if len(released) == 8 else "",
    }


def _with_artist(details: dict[str, Any], chosen: dict[str, str]) -> dict[str, Any]:
    """The one name shown under a song: its composer, or else its singer."""
    if chosen.get("artist"):
        return details
    named = details["music_director"] or details["singer"]
    if named or {"music_director", "singer"} <= chosen.keys():
        details["artist"] = (named or "Various Artists")[:120]
    return details


# The catalogue lists these writers among a song's performers
LYRICISTS = {"bhuvanachandra", "kasarla shyam", "krishna kanth", "ramajogayya sastry", "chandrabose", "vinayak sasikumar", "anantha sriram"}


def _performers(text: str, composer: str) -> tuple[list[str], list[str]]:
    """(composers, singers) in a catalogue's list of performers, which often has the composer among them."""
    people = [p for p in _people(text) if p.lower() not in LYRICISTS]
    composers = _people(composer) or [p for p in people if guess_artist(p, "") not in SINGERS | {"Various Artists"}]
    return composers, [p for p in people if not any(catalogue.alike(p, c) for c in composers)][:6]


def singers_in(text: str) -> list[str]:
    """People in a list of performers, without those known to write lyrics."""
    people = _people(text)
    return [p for p in people if p.lower() not in LYRICISTS] or people


def _first_named(entries: list[dict[str, Any]], film: str, title: str, singer: str) -> str:
    """The composer: a film's soundtrack names him before the singers, but its other albums often name only the singers."""
    singers = _people(singer)
    for e in entries:
        people = _people(e["artist"])
        if (
            film and e["movie"] and catalogue.same_film(e["movie"], film) and catalogue.alike(e["title"], title)
            and len(people) > 1 and people[0].lower() not in LYRICISTS and not any(catalogue.alike(people[0], s) for s in singers)
            and any(catalogue.alike(p, s) for p in people[1:] for s in singers)
        ):
            return people[0]
    return ""


CHOICES = ("title", "movie", "music_director", "singer", "language")
MAX_OPTIONS = 4


def same_value(field: str, a: str, b: str) -> bool:
    if field in ("music_director", "singer"):
        ours, theirs = _people(a), _people(b)
        return len(ours) == len(theirs) and all(any(catalogue.alike(x, y) for y in theirs) for x in ours)
    return catalogue.same_film(a, b) if field == "movie" else catalogue.alike(a, b)


def options(youtube: dict[str, Any], entries: list[dict[str, Any]], current: dict[str, str] | None = None) -> dict[str, list[dict[str, Any]]]:
    """For each detail, the different answers with who gives them and how far to trust them, best first.

    `rating`: 3 both sources agree, or Apple's entry fits the song in 3 ways; 2 one good source; 1 unsure;
    0 only what the library has now."""
    offered: dict[str, list[dict[str, Any]]] = {f: [] for f in CHOICES}

    def offer(field: str, value: str, source: str, rating: int, facts: list[str]) -> None:
        value = (value or "").strip()
        if not value or value.lower() in PLACEHOLDERS:
            return
        for option in offered[field]:
            if same_value(field, option["value"], value):
                if source == "Your library" or (source == "Apple" and field == "title" and source not in option["sources"]):
                    option["value"] = value[:200]  # keep the library's spelling; Apple's titles are tidier than YouTube's
                if source not in option["sources"]:
                    option["sources"].append(source)
                    if source == "Apple":
                        option["rating"], option["facts"] = 3 if rating >= 2 else max(option["rating"], rating), facts
                return
        offered[field].append({"value": value[:200], "sources": [source], "rating": rating, "facts": facts})

    for field in CHOICES:
        # Titles and languages are guessed from the uploader's words; films and people were named outright
        offer(field, youtube.get(field, ""), "YouTube", 1 if field in ("title", "language") else 2, [])
    for entry in entries:
        rating = min(3, len(entry["facts"]))
        composers, singers = _performers(entry["artist"], youtube.get("music_director", ""))
        if not youtube.get("music_director"):
            offer("music_director", ", ".join(composers), "Apple", min(rating, 2), entry["facts"])
        offer("singer", ", ".join(singers or ([] if entry["movie"] else _people(entry["artist"]))), "Apple", rating, entry["facts"])
        for field in ("title", "movie", "language"):
            offer(field, entry[field], "Apple", rating, entry["facts"])
    for field in CHOICES:
        offer(field, (current or {}).get(field, ""), "Your library", 0, [])
        offered[field].sort(key=lambda o: -o["rating"])
        mine = [o for o in offered[field] if "Your library" in o["sources"]]
        offered[field] = [o for o in offered[field] if o not in mine][: MAX_OPTIONS - len(mine)] + mine
        offered[field].sort(key=lambda o: -o["rating"])
    return offered


def suggest(info: dict[str, Any], chosen: dict[str, str] | None = None, patient: bool = False) -> dict[str, Any]:
    """`describe`, corrected from the music catalogue where that is certain. `checked` tells the user which it was.

    What the user chose helps to find the song and is never replaced."""
    chosen = chosen or {}
    details = _with_artist({**describe(info), **chosen}, chosen)
    try:
        found, entries = catalogue.rank(info, details["movie"], chosen.get("title", ""), patient, details["language"])
    except catalogue.CatalogueUnavailable as exc:
        print(f"[catalogue] {details['title']}: {exc}", flush=True)
        return {**details, "checked": NO_CATALOGUE, "confirmed": False, "options": options(details, [])}
    except Exception as exc:  # a check must never stop a song from being added
        print(f"[catalogue] {details['title']}: {type(exc).__name__}: {exc}", flush=True)
        return {**details, "checked": UNSURE, "confirmed": False, "options": options(details, [])}
    offered = options(details, entries)
    if not found:
        return {**details, "checked": UNSURE, "confirmed": False, "options": offered}
    composers, singers = _performers(found["artist"], details["music_director"])
    if not details["music_director"]:
        found["music_director"] = composers[0] if composers else _first_named(entries, details["movie"] or found["movie"], found["title"], details["singer"])
    if not details["singer"]:  # the video's own credit is surer: it tells singers from composers
        # Outside films the composer usually sings too
        found["singer"] = ", ".join(singers if found["movie"] or details["movie"] else singers_in(found["artist"])[:6])
    found["artist"] = found["artist"] if details["artist"] == "Various Artists" else ""
    if details["release_date"] and found["release_date"] > details["release_date"]:
        found["release_date"] = ""  # a later re-release
    if details["movie"]:
        found["movie"] = ""  # the same film, perhaps spelled differently
    limits = {"title": 200, "artist": 120, "movie": 200, "singer": 200, "music_director": 200}
    better = {k: v[: limits.get(k, 40)] for k, v in found.items() if v}
    details = _with_artist({**details, **better, **chosen}, chosen)
    return {**details, "checked": CONFIRMED, "confirmed": True, "options": offered}


def _check(info: dict[str, Any]) -> None:
    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
        raise ImportProblem("This is a live stream, not a song")
    if (info.get("duration") or 0) > MAX_SECONDS:
        raise ImportProblem(f"This is longer than {MAX_SECONDS // 60} minutes")


def _look_up(vid: str) -> dict[str, Any]:
    try:
        with _ydl(skip_download=True) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
    except ImportProblem:
        raise
    except Exception as exc:
        raise ImportProblem(_friendly(exc)) from exc
    _check(info)
    return info


def existing_track(conn: sqlite3.Connection, vid: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT id, title FROM tracks WHERE (yt_id = ? OR instr(youtube_url, ?) > 0) AND missing = 0", (vid, vid)
    ).fetchone()


def _has(conn: sqlite3.Connection, space: int, track_id: int) -> bool:
    return bool(conn.execute("SELECT 1 FROM space_tracks WHERE space_id = ? AND track_id = ? AND in_space = 1", (space, track_id)).fetchone())


def _give_to_askers(conn: sqlite3.Connection, vid: str, track_id: int) -> None:
    """Put a song that is here now in the spaces that asked for its video."""
    askers = [r["space_id"] for r in conn.execute("SELECT space_id FROM import_spaces WHERE video_id = ?", (vid,))]
    for space in askers or [first_space(conn)]:
        give(conn, space, [track_id])
    conn.execute("DELETE FROM import_spaces WHERE video_id = ?", (vid,))


def _take_place_of(conn: sqlite3.Connection, new: int, lost: int) -> int:
    """Move a song that was just added into the row of the same song whose file was lost. Returns that row's id."""
    row = dict(conn.execute("SELECT * FROM tracks WHERE id = ?", (new,)).fetchone())
    conn.execute("DELETE FROM tracks WHERE id = ?", (new,))
    fresh = [c for c in row if c not in ("id", "liked", "liked_at", "plays", "last_played_at", "added_at", "lyrics_version", "audio_version")]
    sets = ", ".join(f'"{c}" = ?' for c in fresh)
    conn.execute(f"UPDATE tracks SET {sets}, audio_version = audio_version + 1 WHERE id = ?", (*(row[c] for c in fresh), lost))
    return lost


def preview(url: str, space: int | None = None) -> dict[str, Any]:
    """Details of a video. If another space has the song, only `existing`: it can be added without a download."""
    vid = video_id(url)
    if not vid:
        raise ImportProblem("That is not a link to a single YouTube video")
    with get_conn() as conn:
        have = existing_track(conn, vid)
        if have:
            if space and not _has(conn, space, have["id"]):
                return {"existing": {"id": have["id"], "title": have["title"]}}
            raise ImportProblem(f"Already in your library: {have['title']}")
        details = suggest(_look_up(vid))
        key = phonetic_key(re.split(r"[(\[]", details["title"])[0])
        details["similar"] = [
            r["title"]
            for r in conn.execute("SELECT title FROM tracks WHERE missing = 0").fetchall()
            if key and phonetic_key(re.split(r"[(\[|]| - ", r["title"])[0]) == key
        ][:3]
    return details


def search(term: str, space: int) -> list[dict[str, Any]]:
    """YouTube's first songs for a name. `have`: "space" if this space has it, "laptop" if only others do."""
    try:
        with _ydl(skip_download=True, extract_flat=True) as ydl:
            found = (ydl.extract_info(f"ytsearch{2 * SEARCH_RESULTS}:{term}", download=False) or {}).get("entries") or []
    except ImportProblem:
        raise
    except Exception as exc:
        raise ImportProblem(f"YouTube can't be searched now: {_friendly(exc)}") from exc
    results = []
    with get_conn() as conn:
        for v in found:
            vid, seconds = str((v or {}).get("id") or ""), (v or {}).get("duration") or 0
            if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) or not 0 < seconds <= MAX_SECONDS:
                continue  # a channel, a live stream, or too long for a song
            have = existing_track(conn, vid)
            results.append({
                "id": vid, "title": str(v.get("title") or vid), "channel": str(v.get("channel") or v.get("uploader") or ""), "seconds": int(seconds),
                "have": "" if not have else "space" if _has(conn, space, have["id"]) else "laptop",
            })
    return results[:SEARCH_RESULTS]


def clean_details(details: dict[str, Any] | None) -> dict[str, str]:
    return {
        f: re.sub(r"\s+", " ", str((details or {}).get(f) or "")).strip()[:200]
        for f in DETAIL_FIELDS
        if str((details or {}).get(f) or "").strip()
    }


def enqueue(vid: str, details: dict[str, Any] | None = None, reviewed: bool = False, lyrics: bool = True, space: int | None = None) -> str:
    """Add one video to the list. Returns queued, waiting (already on the list), duplicate, or added:
    another space had the song, so nothing has to be downloaded.

    `reviewed`: the user saw these details, so a film, composer or singer left empty stays empty.
    Without `lyrics` the song gets only its details."""
    chosen = clean_details(details)
    if reviewed and chosen.get("title"):
        for field in ("movie", "music_director", "singer"):
            chosen.setdefault(field, "")
    with get_conn() as conn:
        space = space or first_space(conn)
        have = existing_track(conn, vid)
        if have:
            return "added" if give(conn, space, [have["id"]]) else "duplicate"
        conn.execute("INSERT OR IGNORE INTO import_spaces(video_id, space_id) VALUES (?, ?)", (vid, space))
        row = conn.execute("SELECT status FROM imports WHERE video_id = ?", (vid,)).fetchone()
        if row and row["status"] in ("waiting", "downloading"):
            return "waiting"
        conn.execute(
            """
            INSERT INTO imports(video_id, title, details, no_lyrics) VALUES (?, ?, ?, ?)
            ON CONFLICT(video_id) DO UPDATE SET
                title = excluded.title, details = excluded.details, status = 'waiting', error = '', track_id = NULL,
                step = '', note = '', checked = '', no_lyrics = excluded.no_lyrics
            """,
            (vid, chosen.get("title", ""), json.dumps(chosen, ensure_ascii=False), "" if lyrics else "1"),
        )
    return "queued"


def read_csv(text: str) -> tuple[list[tuple[str, dict[str, str]]], list[dict[str, Any]]]:
    """(videos, problems) from CSV text: a plain list of links, or columns with a header row."""
    text = text.lstrip("\ufeff")
    first = text.split("\n", 1)[0]
    delimiter = max(",;\t", key=first.count) if any(d in first for d in ",;\t") else ","
    try:
        rows = [(i, r) for i, r in enumerate(csv.reader(io.StringIO(text), delimiter=delimiter), 1) if any(c.strip() for c in r)]
    except csv.Error as exc:
        raise ImportProblem(f"This CSV can't be read: {exc}") from exc
    if not rows:
        raise ImportProblem("The CSV is empty")
    header: dict[int, str] = {}
    if not any(video_id(c) for c in rows[0][1]):
        aliases = {"film": "movie", "album": "movie", "composer": "music_director", "music director": "music_director", "singers": "singer", "song": "title", "name": "title"}
        names = [c.strip().lower() for c in rows[0][1]]
        if any(n in DETAIL_FIELDS or n in aliases or "url" in n or "link" in n for n in names):
            header = {i: aliases.get(n, n) for i, n in enumerate(names)}
            rows = rows[1:]
    if len(rows) > MAX_CSV_ROWS:
        raise ImportProblem(f"The CSV has {len(rows)} rows. The limit is {MAX_CSV_ROWS} at a time")
    videos: list[tuple[str, dict[str, str]]] = []
    problems: list[dict[str, Any]] = []
    seen: set[str] = set()
    for number, cells in rows:
        vid = next((v for v in map(video_id, cells) if v), "")
        if not vid:
            problems.append({"row": number, "value": ", ".join(cells)[:80], "problem": "No single-video YouTube link"})
        elif vid not in seen:
            seen.add(vid)
            videos.append((vid, clean_details({header[i]: c for i, c in enumerate(cells) if i in header})))
    return videos, problems


def enqueue_csv(text: str, lyrics: bool = True, space: int | None = None) -> dict[str, Any]:
    videos, problems = read_csv(text)
    counts = {"queued": 0, "duplicate": 0, "waiting": 0, "added": 0}
    for vid, details in videos:
        counts[enqueue(vid, details, lyrics=lyrics, space=space)] += 1
    start_worker()
    return {**counts, "problems": problems}


def _safe_filename(title: str, vid: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title)
    name = re.sub(r"\s+", " ", name).strip(" .")[:100] or "Song"
    return f"{name} [{vid}].mp3"


def _fit_to_lyrics(staged: Path, details: dict[str, Any]) -> Any:
    """Find the song's lyrics and trim it to them. None if that failed: lyrics must never stop a download."""
    try:
        from prepare import prepare  # needs this module too

        return prepare(
            staged, staged.with_name("trimmed.mp3"), details["title"], details["artist"], details["movie"], details["language"]
        )
    except LyricsUnavailable as exc:
        print(f"[lyrics] {exc}", flush=True)
    except Exception as exc:
        print(f"[lyrics] {details['title']}: {type(exc).__name__}: {exc}", flush=True)
    return None


def _phone_file(vid: str) -> Path | None:
    """The sound of a video that a phone has downloaded already and sent here."""
    return next((SONGS_DIR / ".incoming" / "phones").glob(f"{vid}.*"), None)


def take_file(vid: str, staged: Path, space: int) -> None:
    """Put a video on the list whose sound a phone sent, so that only its details and cover are fetched."""
    old = _phone_file(vid)
    place = SONGS_DIR / ".incoming" / "phones" / f"{vid}{staged.suffix}"
    place.parent.mkdir(parents=True, exist_ok=True)
    staged.replace(place)
    if old and old != place:
        old.unlink(missing_ok=True)
    if enqueue(vid, space=space) in ("added", "duplicate"):
        place.unlink(missing_ok=True)


def download(
    vid: str, chosen: dict[str, str], step: Callable[[str], None] = lambda text: None, check_lyrics: bool = True,
    checked: Callable[[str], None] = lambda text: None, lyrics: bool = True,
) -> tuple[int, str]:
    """Fetch one video as MP3 + cover, trim it to its lyrics and add it to the library. Returns (track id, title).

    Without `check_lyrics` it is saved uncut, and its lyrics are looked for later. Without `lyrics` they are never looked for,
    unless the user chooses "Fetch details and lyrics"."""
    ffmpeg = ffmpeg_dir()
    if not ffmpeg:
        raise ImportProblem("FFmpeg is not installed. Run: winget install --id Gyan.FFmpeg")
    details = suggest(_look_up(vid), chosen, patient=True)
    if "movie" not in chosen or "title" not in chosen:  # not looked over by the user yet
        checked(details["checked"])
    work = SONGS_DIR / ".incoming" / vid
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    song: Path | None = None
    cover: Path | None = None
    original: Path | None = None
    saved = False
    sent = _phone_file(vid)
    staged = work / f"{vid}.mp3"
    try:
        try:
            with _ydl(
                format="bestaudio/best",
                outtmpl=str(work / "%(id)s.%(ext)s"),
                writethumbnail=True,
                skip_download=sent is not None,
                ffmpeg_location=ffmpeg,
                postprocessors=[
                    *([] if sent else [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]),
                    {"key": "FFmpegThumbnailsConvertor", "format": "jpg", **({"when": "before_dl"} if sent else {})},
                ],
            ) as ydl:
                ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=True)
            if sent:
                subprocess.run([str(Path(ffmpeg) / "ffmpeg"), "-v", "error", "-y", "-i", str(sent), "-vn", "-b:a", "192k", str(staged)],
                               check=True, capture_output=True, timeout=600)
        except Exception as exc:
            raise ImportProblem(_friendly(exc)) from exc
        if not staged.is_file():
            raise ImportProblem("The download finished without an MP3")
        fitted = None
        if lyrics and check_lyrics:
            step(CHECKING)
            fitted = _fit_to_lyrics(staged, details)
        finished = fitted.song if fitted and fitted.song else staged
        audio = MP3(str(finished)).info
        gain = loudness.measure(finished, ffmpeg)
        song = SONGS_DIR / _safe_filename(details["title"], vid)
        staged_cover = work / f"{vid}.jpg"
        with library_lock, get_conn() as conn:  # a scan must not find the file before its row is there
            have = existing_track(conn, vid)
            if have:
                song = None
                saved = True
                _give_to_askers(conn, vid, have["id"])
                return have["id"], have["title"]
            if staged_cover.is_file() and not (COVERS_DIR / f"{vid}.jpg").exists():
                COVERS_DIR.mkdir(parents=True, exist_ok=True)
                cover = COVERS_DIR / f"{vid}.jpg"
                shutil.move(str(staged_cover), str(cover))
            if finished != staged:
                songlyrics.ORIGINALS_DIR.mkdir(parents=True, exist_ok=True)
                original = songlyrics.ORIGINALS_DIR / song.name
                shutil.move(str(staged), str(original))
            shutil.move(str(finished), str(song))
            tags = list(dict.fromkeys([details["category"], details["mood"], details["language"]]))
            # Its file was lost: the song keeps its likes and playlists. Under a free id its old row can't be in the way
            lost = conn.execute("SELECT id FROM tracks WHERE yt_id = ? AND missing = 1", (vid,)).fetchone()
            if lost:
                conn.execute("UPDATE tracks SET yt_id = ?, filename = ? WHERE id = ?", (f"lost_{vid}", f"lost_{vid}", lost["id"]))
            cur = conn.execute(
                """
                INSERT INTO tracks(yt_id, title, filename, artist, music_director, singer, movie, release_date, language, category, mood, tags,
                                   duration, bitrate, file_size, cover_file, youtube_url, gain_db, trimmed, added_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (
                    vid, details["title"], song.name, details["artist"], details["music_director"], details["singer"],
                    details["movie"], details["release_date"],
                    details["language"], details["category"], details["mood"], json.dumps(tags),
                    float(audio.length or 0), int(audio.bitrate or 0), song.stat().st_size,
                    f"{vid}.jpg" if (COVERS_DIR / f"{vid}.jpg").exists() else "",
                    f"https://www.youtube.com/watch?v={vid}", gain, int(original is not None),
                ),
            )
            for kind in ("category", "mood"):
                conn.execute("INSERT OR IGNORE INTO custom_tags(kind, name) VALUES (?, ?)", (kind, details[kind]))
            track_id = int(cur.lastrowid)
            if lost:
                track_id = _take_place_of(conn, track_id, lost["id"])
            _give_to_askers(conn, vid, track_id)
            if lyrics:
                songlyrics.save(conn, track_id, fitted, original is not None)
            else:  # those of a lost file may not fit this one
                conn.execute("DELETE FROM lyrics WHERE track_id = ?", (track_id,))
            conn.commit()
            saved = True
            return track_id, details["title"]
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if sent and saved:
            sent.unlink(missing_ok=True)
        if not saved:  # never leave files the library doesn't know about
            for path in (song, cover, original):
                if path:
                    path.unlink(missing_ok=True)


def _next_waiting() -> sqlite3.Row | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM imports WHERE status = 'waiting' ORDER BY id LIMIT 1").fetchone()
        if row:
            conn.execute("UPDATE imports SET status = 'downloading' WHERE id = ?", (row["id"],))
    return row


def _finish(import_id: int, **values: Any) -> None:
    with get_conn() as conn:
        sets = ", ".join(f"{k} = ?" for k in values)
        conn.execute(f"UPDATE imports SET {sets} WHERE id = ?", (*values.values(), import_id))


def _work() -> None:
    while True:
        try:
            row = _next_waiting()
            if row is None and joint.halted.is_set():
                _wake.wait(LYRICS_RECHECK_SECONDS)
                _wake.clear()
                continue
            due = songlyrics.next_due() if row is None else None
            untimed = songlyrics.next_untimed() if row is None and due is None else None
            doubt = songlyrics.next_unchecked() if row is None and due is None and untimed is None else None
            old = songlyrics.next_rewrite() if row is None and due is None and untimed is None and doubt is None else None
        except sqlite3.Error:
            _wake.wait(5)
            continue
        if due:
            try:
                songlyrics.look_again(due)
            except Exception as exc:
                print(f"[lyrics] {due['title']}: {type(exc).__name__}: {exc}", flush=True)
                _wake.wait(60)
            continue
        if untimed:
            try:
                songlyrics.time_song(untimed)
            except Exception as exc:
                print(f"[lyrics] word times of {untimed['title']}: {type(exc).__name__}: {exc}", flush=True)
                _wake.wait(60)
            continue
        if doubt:
            try:
                print(f"[lyrics] {doubt['title']}: {songlyrics.check(doubt)}", flush=True)
            except Exception as exc:
                print(f"[lyrics] times of {doubt['title']}: {type(exc).__name__}: {exc}", flush=True)
                _wake.wait(60)
            continue
        if old:
            try:
                print(f"[lyrics] {old['title']}: {songlyrics.rewrite(old)}", flush=True)
            except Exception as exc:
                print(f"[lyrics] {old['title']}: {type(exc).__name__}: {exc}", flush=True)
                _wake.wait(60)
            continue
        if row is None:
            _wake.wait(LYRICS_RECHECK_SECONDS)
            _wake.clear()
            continue
        try:
            details = json.loads(row["details"] or "{}")
            track_id, title = download(row["video_id"], details, lambda text: _finish(row["id"], step=text), row["step"] != LATER,
                                       lambda text: _finish(row["id"], checked=text), lyrics=not row["no_lyrics"])
            note = (songlyrics.get(track_id) or {}).get("message", NO_LYRICS if row["no_lyrics"] else "")
            _finish(row["id"], status="done", track_id=track_id, title=title, error="", step="", note=note)
        except Exception as exc:  # one bad video must not stop the rest
            message = str(exc) if isinstance(exc, ImportProblem) else f"Unexpected problem: {_friendly(exc)}"
            print(f"[import] {row['video_id']} failed: {message}", flush=True)
            _finish(row["id"], status="failed", error=message, step="")


def start_worker() -> None:
    global _worker
    joint.halted.clear()
    with _start_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="song-imports", daemon=True)
            _worker.start()
    _wake.set()


def resume() -> None:
    """Continue an unfinished list after a restart."""
    with get_conn() as conn:
        # Checking a song's lyrics can crash the speech library. Such a song is saved without them first.
        conn.execute(
            "UPDATE imports SET status = 'waiting', step = CASE step WHEN ? THEN ? ELSE '' END WHERE status = 'downloading'",
            (CHECKING, LATER),
        )
        pending = conn.execute("SELECT 1 FROM imports WHERE status = 'waiting' LIMIT 1").fetchone()
        pending = pending or conn.execute(
            f"SELECT 1 FROM lyrics WHERE next_try IS NOT NULL OR {songlyrics.UNTIMED} OR {songlyrics.OLD_WRITER} OR {songlyrics.TO_CHECK} LIMIT 1"
        ).fetchone()
    if pending:
        start_worker()


def progress() -> dict[str, Any]:
    with get_conn() as conn:
        counts = {r["status"]: r["n"] for r in conn.execute("SELECT status, COUNT(*) AS n FROM imports GROUP BY status")}
        rows = conn.execute(
            f"""
            SELECT i.id, i.video_id, i.title, i.status, i.error, i.track_id, i.step, i.checked,
                   COALESCE(l.message, i.note) AS note, COALESCE(t.trimmed, 0) AS trimmed,
                   COALESCE(l.state = 'none', 0) AS writing, COALESCE({songlyrics.UNTIMED}, 0) AS timing,
                   COALESCE(l.asked = {songlyrics.WAITING}, 0) AS asked, t.id IS NOT NULL AND {songlyrics.MISSING} AS no_lyrics
            FROM imports i LEFT JOIN tracks t ON t.id = i.track_id LEFT JOIN lyrics l ON l.track_id = i.track_id
            ORDER BY CASE i.status WHEN 'downloading' THEN 0 WHEN 'failed' THEN 1 WHEN 'waiting' THEN 2 ELSE 3 END, i.id
            LIMIT 200
            """
        ).fetchall()
        # LRCLIB had nothing for these, so the worker writes their lyrics once no download is left
        writing = conn.execute(
            f"SELECT COUNT(*) FROM imports i JOIN lyrics l ON l.track_id = i.track_id WHERE i.status = 'done' AND (l.state = 'none' OR l.asked = {songlyrics.WAITING})"
        ).fetchone()[0]
        timing = conn.execute(
            f"SELECT COUNT(*) FROM imports i JOIN lyrics l ON l.track_id = i.track_id WHERE i.status = 'done' AND {songlyrics.UNTIMED}"
        ).fetchone()[0]
    items = [dict(r) for r in rows]
    busy = counts.get("waiting", 0) + counts.get("downloading", 0)
    for item in items:
        to_write, to_time, asked = item.pop("writing"), item.pop("timing"), item.pop("asked")
        # Whether the user can ask for its lyrics: it has none, and nothing is on its way
        item["no_lyrics"] = bool(item["status"] == "done" and item["no_lyrics"] and not asked and not to_write)
        if item["status"] == "done" and asked:
            item["step"] = GETTING
        elif item["status"] == "done" and to_write:
            item["step"] = WRITING_NEXT if busy else WRITING
        elif item["status"] == "done" and to_time:
            item["step"] = TIMING_NEXT if busy else TIMING
    return {
        "counts": {s: counts.get(s, 0) for s in ("waiting", "downloading", "done", "failed")}, "writing": writing,
        "timing": timing, "items": items,
    }


def retry_failed() -> int:
    with get_conn() as conn:
        count = conn.execute("UPDATE imports SET status = 'waiting', error = '' WHERE status = 'failed'").rowcount
    start_worker()
    return count


def clear(status: str) -> int:
    """'waiting' cancels songs not started yet; 'finished' tidies the list. Songs are never deleted."""
    wanted = {"waiting": ("waiting",), "finished": ("done", "failed")}[status]
    with get_conn() as conn:
        marks = ", ".join("?" for _ in wanted)
        count = conn.execute(f"DELETE FROM imports WHERE status IN ({marks})", wanted).rowcount
        conn.execute("DELETE FROM import_spaces WHERE video_id NOT IN (SELECT video_id FROM imports)")
        listed = {r["video_id"] for r in conn.execute("SELECT video_id FROM imports")}
    for path in (SONGS_DIR / ".incoming" / "phones").glob("*"):
        if path.stem not in listed:
            path.unlink(missing_ok=True)  # the phone still has it
    return count
