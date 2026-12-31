"""Compare songs already in the library with YouTube and Apple's catalogue, for the user to choose from.

Empty details, and a title that is only the file's name, get the best answer there is; nothing else is ever replaced.
The other answers wait in `reviews`: a check shows them for the user to choose, "Fetch details and lyrics" asks nothing. Songs without a video that Apple doesn't know by name
are listened to afterwards (identify.py), since that takes minutes. Both lists survive a restart.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any

import catalogue
import importer
import joint
import songfiles
from fix_artists import PLACEHOLDERS
from indexer import SONGS_DIR, get_conn

WRONG_VIDEO = "The linked video seems to be a different song, so only the file name was used"
NO_VIDEO = "YouTube could not be reached for this song, so only the file name was used"

_lock = threading.Lock()
_stop = threading.Event()
_worker: threading.Thread | None = None
_problem = ""
_working = False  # lyrics wait for details only while this is true
_checking = False  # whether songs without gaps are compared too

FILLED_IN = ("movie", "music_director", "singer", "language")
LISTENED = "Dhwani listened"
HEARD_SURE = "Dhwani listened to this song and is sure what it is"
HEARD_LIKELY = "Dhwani listened to this song, and it may be the one below"
WAITING, FILLED, LISTEN = 1, 2, 3  # values of tracks.fill_details
STOPPED = {WAITING: 4, LISTEN: 5}  # the same, set aside by "Stop fetching" until the user continues
GAPS = "(movie = '' OR music_director = '' OR singer = '' OR lower(language) IN ('', 'unknown'))"


def _file_title(filename: str) -> str:
    return re.sub(r"\s*\[[\w-]{11}\]$", "", Path(filename).stem)


def _words(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]{3,}", text.lower()))


def _same_song(filename: str, video_title: str) -> bool:
    ours, theirs = _words(_file_title(filename)), _words(video_title)
    return not ours or not theirs or len(ours & theirs) / min(len(ours), len(theirs)) >= 0.5


def _video(track: sqlite3.Row) -> str:
    return importer.video_id(track["youtube_url"] or "") or importer.video_id(f"youtu.be/{track['yt_id']}") or ""


def compare(track: sqlite3.Row, patient: bool = False) -> dict[str, Any]:
    """{options, note} for one song. Raises CatalogueUnavailable if Apple can't be asked."""
    note = ""
    info: dict[str, Any] = {"title": _file_title(track["filename"])}
    vid = _video(track)
    if vid:
        try:
            video = importer._look_up(vid)
            if _same_song(track["filename"], video.get("title") or ""):
                info = video
            else:
                note = WRONG_VIDEO
        except importer.ImportProblem:
            note = NO_VIDEO
    info["duration"] = track["duration"]
    found = importer.describe(info)
    film = found["movie"] or ("" if note == WRONG_VIDEO else track["movie"])
    title = "" if note == WRONG_VIDEO else track["title"]
    _, entries = catalogue.rank(info, film, title, patient, track["language"])
    current = {f: track[f] for f in importer.CHOICES}
    if not vid or note:  # a file name tells little: don't offer its guesses as if YouTube said them
        found = {f: "" for f in found}
    return {"options": importer.options(found, entries, current), "note": note}


def differs(options: dict[str, list[dict[str, Any]]]) -> bool:
    """Whether a source can fill a gap in the library, or a trustworthy one says something else.

    Spellings of the title and guessed languages alone are not worth a question."""
    for field in ("movie", "music_director", "singer"):
        missing = not any("Your library" in o["sources"] for o in options[field])
        good = [o for o in options[field] if o["rating"] >= (1 if missing else 2)]
        if good and not any("Your library" in o["sources"] for o in good):
            return True
    return False


def _unknown(track: sqlite3.Row, found: dict[str, Any]) -> bool:
    """Whether neither a video nor the song's name tells which song it is."""
    return not _video(track) and not any(o["rating"] >= 2 and set(o["sources"]) - {"Your library"} for o in found["options"]["title"])


def _listen(track: sqlite3.Row, found: dict[str, Any]) -> bool:
    """Identify a song by its singing and add that to what was found. Returns whether it is a question for the user."""
    import identify

    heard = identify.identify(SONGS_DIR / track["filename"], named=False)
    if not heard["details"]:
        return differs(found["options"])
    sure = heard["sure"] == identify.SURE
    facts = sorted({f.partition(": ")[2] for f in heard["facts"]} & {"sound", "words", "length"})
    ask = not sure
    for field in importer.CHOICES:
        value = (heard["details"].get(field) or "").strip()
        if not value or value.lower() in PLACEHOLDERS | {"unknown"}:
            continue
        offered = found["options"][field]
        option = next((o for o in offered if importer.same_value(field, o["value"], value)), None)
        if option is None:
            option = {"value": value[:200], "sources": [], "rating": 0, "facts": []}
            offered.append(option)
        ask = ask or ("Your library" not in option["sources"] and (track[field] or "").strip().lower() not in ("", "unknown"))
        option["sources"].append(LISTENED)
        option["rating"], option["facts"] = max(option["rating"], 3 if sure else 1), facts
        offered.sort(key=lambda o: -o["rating"])
    found["note"] = HEARD_SURE if sure else HEARD_LIKELY
    return ask


def _named_by_file(track: sqlite3.Row) -> bool:
    """Whether the title is only the file's name, such as "Merise Merise Video Song", and not one the user or a source gave."""
    name = songfiles.title_from_name(Path(track["filename"]))
    return track["title"].strip() in (name, name.split("｜")[0].strip())


def _fill(track: sqlite3.Row, found: dict[str, Any]) -> bool:
    """Put the best answers into the song's empty details and unedited title. `guessed` in `found` names the doubtful ones and their values."""
    chosen, guessed = {}, {}
    for field in ("title", *FILLED_IN):
        offered = [o for o in found["options"][field] if o["rating"] and o["value"].lower() != "unknown"]
        empty = _named_by_file(track) if field == "title" else (track[field] or "").strip().lower() in ("", "unknown")
        if not empty or not offered or "Your library" in offered[0]["sources"]:
            continue
        best = offered[0]
        for option in found["options"][field]:  # the library's own until now: the file's name, or "Unknown"
            option["sources"] = ["File name" if s == "Your library" else s for s in option["sources"]]
        found["options"][field] = [o for o in found["options"][field] if o["value"].lower() != "unknown"]
        chosen[field] = best["value"]
        best["sources"].append("Your library")
        if best["rating"] < 2 or found["note"] == WRONG_VIDEO or sum(o["rating"] == best["rating"] for o in offered) > 1:
            guessed[field] = best["value"]
    if guessed:
        found["guessed"] = {**found.get("guessed", {}), **guessed}
    with get_conn() as conn:
        filled = 0
        for field, value in chosen.items():  # the user may have filled it in meanwhile
            filled += conn.execute(
                f"UPDATE tracks SET {field} = ? WHERE id = ? AND (lower(trim({field})) IN ('', 'unknown') OR ('title' = '{field}' AND title = ?))",
                (value, track["id"], track["title"]),
            ).rowcount
        name = chosen.get("music_director") or chosen.get("singer")
        if filled and name:  # the one name shown under a song
            marks = ", ".join("?" for _ in PLACEHOLDERS)
            conn.execute(f"UPDATE tracks SET artist = ? WHERE id = ? AND lower(artist) IN ({marks})", (name, track["id"], *PLACEHOLDERS))
        conn.execute("UPDATE tracks SET fill_details = ? WHERE id = ?", (FILLED if filled else 0, track["id"]))
    return bool(filled)


def _next() -> tuple[sqlite3.Row | None, bool]:
    """(the next song, whether to listen to it). Listening comes last, because it takes minutes."""
    with get_conn() as conn:
        song = conn.execute("SELECT * FROM tracks WHERE fill_details = ? AND missing = 0 ORDER BY id LIMIT 1", (WAITING,)).fetchone()
        if not song and _checking:
            song = conn.execute(
                "SELECT t.* FROM tracks t LEFT JOIN reviews r ON r.track_id = t.id WHERE r.track_id IS NULL AND t.missing = 0 ORDER BY t.id LIMIT 1"
            ).fetchone()
        if song:
            return song, False
        return conn.execute("SELECT * FROM tracks WHERE fill_details = ? AND missing = 0 ORDER BY id LIMIT 1", (LISTEN,)).fetchone(), True


def _earlier_guesses(track: sqlite3.Row) -> dict[str, str]:
    """What an earlier fetch only guessed and the song still has: it is in the library now, but no more certain."""
    with get_conn() as conn:
        row = conn.execute("SELECT found FROM reviews WHERE track_id = ? AND state != 'done'", (track["id"],)).fetchone()
    guessed = json.loads(row["found"]).get("guessed", {}) if row else {}
    return {field: value for field, value in guessed.items() if track[field] == value}


def _save(track_id: int, state: str, found: dict[str, Any], fetched: bool = False) -> None:
    with get_conn() as conn:
        done = conn.execute("SELECT 1 FROM reviews WHERE track_id = ? AND state = 'done'", (track_id,)).fetchone()
        if done and not fetched:
            return
        if done:
            found.pop("kept", None)  # the user answered: don't ask about it again
        conn.execute(  # the song may have been deleted meanwhile
            "INSERT OR REPLACE INTO reviews(track_id, state, found) SELECT id, ?, ? FROM tracks WHERE id = ?",
            (state, json.dumps(found, ensure_ascii=False), track_id),
        )


def _work() -> None:
    global _working
    try:
        _check_songs()
    finally:
        _working = False
        importer._wake.set()


def _check_songs() -> None:
    global _problem
    while not _stop.is_set():
        importer._wake.set()  # the lyrics of the song before this one can be looked for now
        track, listen = _next()
        if track is None:
            return
        try:
            found = compare(track, patient=True)
            if earlier := _earlier_guesses(track):
                found["guessed"] = earlier
            ask = found["note"] == WRONG_VIDEO
            if listen:
                ask = _listen(track, found)
                if _stop.is_set():
                    return
            if track["fill_details"] == WAITING and _unknown(track, found):
                with get_conn() as conn:
                    conn.execute("UPDATE tracks SET fill_details = ? WHERE id = ? AND fill_details = ?", (LISTEN, track["id"], WAITING))
            else:
                _fill(track, found)
            ask = ask or "guessed" in found or differs(found["options"])
        except catalogue.CatalogueUnavailable as exc:
            print(f"[review] {exc}", flush=True)
            _problem = "Apple's catalogue could not be reached. Try again later to continue"
            return
        except joint.Busy as exc:  # not this song's fault
            if _stop.is_set():
                return
            print(f"[review] {exc}", flush=True)
            _problem = "Spoken commands needed the graphics card. Choose Continue fetching to go on"
            return
        except Exception as exc:  # one odd song must not stop the rest
            if _stop.is_set():
                return
            print(f"[review] {track['title']}: {type(exc).__name__}: {exc}", flush=True)
            _save(track["id"], "same", {})
            with get_conn() as conn:
                conn.execute("UPDATE tracks SET fill_details = 0 WHERE id = ? AND fill_details IN (?, ?)", (track["id"], WAITING, LISTEN))
            continue
        fetched = track["fill_details"] in (WAITING, LISTEN)
        if ask and fetched:
            ask, found["kept"] = False, True  # fetching asks nothing. "Check my songs" shows these
        _save(track["id"], "open" if ask else "same", found, fetched)


def waiting_for() -> tuple[int, ...]:
    """Values of tracks.fill_details of songs whose lyrics must wait, because their real name may still be found."""
    return (WAITING, LISTEN) if _working else ()


def heard_title(track_id: int) -> str:
    """The title that listening was sure of, while the user hasn't chosen one yet."""
    with get_conn() as conn:
        row = conn.execute("SELECT found FROM reviews WHERE track_id = ? AND state != 'done'", (track_id,)).fetchone()
    titles = (json.loads(row["found"]).get("options") or {}).get("title") or [] if row else []
    return next((o["value"] for o in titles if LISTENED in o["sources"] and o["rating"] >= 3), "")


def sung_in(track_id: int, language: str) -> str:
    """The song's language, or "" if it was only guessed: lyrics written for the wrong language are useless, so it is heard instead."""
    with get_conn() as conn:
        guess = conn.execute(
            "SELECT 1 FROM reviews WHERE track_id = ? AND state != 'done' AND json_extract(found, '$.guessed.language') = ?", (track_id, language)
        ).fetchone()
    return "" if guess else language


def ask_missing(more: bool = False) -> None:
    """Have the worker fill in the empty details of every song that has some; with `more` only of those that stop() set aside."""
    with get_conn() as conn:
        if more:
            for waiting, stopped in STOPPED.items():  # the user may have filled in some meanwhile
                conn.execute(f"UPDATE tracks SET fill_details = CASE WHEN {GAPS} THEN ? ELSE 0 END WHERE fill_details = ?", (waiting, stopped))
            return
        conn.execute("UPDATE tracks SET fill_details = 0 WHERE fill_details IN (?, ?, ?)", (FILLED, *STOPPED.values()))
        conn.execute(f"UPDATE tracks SET fill_details = ? WHERE missing = 0 AND {GAPS}", (WAITING,))


def resume() -> None:
    """Continue filling in details after a restart."""
    with get_conn() as conn:
        waiting = conn.execute("SELECT 1 FROM tracks WHERE fill_details IN (?, ?) AND missing = 0 LIMIT 1", (WAITING, LISTEN)).fetchone()
    if waiting:
        start(check=False)


def start(again: bool = False, check: bool = True) -> None:
    """Check every song not checked yet; `again` also those checked before, except ones still waiting for an answer.

    Without `check`, only fill in details of the songs that ask_missing() chose."""
    global _worker, _problem, _checking, _working
    if not check:
        joint.halted.clear()
    with _lock:
        if check:
            with get_conn() as conn:
                conn.execute("UPDATE reviews SET state = 'open' WHERE state = 'same' AND json_extract(found, '$.kept')")
        _checking = check or (_checking and bool(_worker and _worker.is_alive()))
        if _worker and _worker.is_alive():
            _stop.clear()
            return
        if again:
            with get_conn() as conn:
                conn.execute("DELETE FROM reviews WHERE state != 'open'")
        _problem = ""
        _stop.clear()
        _working = True
        _worker = threading.Thread(target=_work, name="song-reviews", daemon=True)
        _worker.start()


def stop() -> None:
    _stop.set()
    with get_conn() as conn:
        for waiting, stopped in STOPPED.items():
            conn.execute("UPDATE tracks SET fill_details = ? WHERE fill_details = ?", (stopped, waiting))


def fetch_progress() -> dict[str, Any]:
    """`details` counts the songs not looked up yet, also those set aside by stop()."""
    stopped = ", ".join(map(str, STOPPED.values()))
    with get_conn() as conn:
        gaps, details, filled = conn.execute(
            f"SELECT COALESCE(SUM({GAPS}), 0), COALESCE(SUM(fill_details IN ({WAITING}, {LISTEN}) OR (fill_details IN ({stopped}) AND {GAPS})), 0), COALESCE(SUM(fill_details = {FILLED}), 0)"
            " FROM tracks WHERE missing = 0"
        ).fetchone()
    return {"fetching": _running() and not _checking, "gaps": gaps, "details": details, "filled": filled, "problem": _problem}


def _running() -> bool:
    return bool(_worker and _worker.is_alive() and not _stop.is_set())


def progress(limit: int = 50) -> dict[str, Any]:
    with get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) FROM tracks WHERE missing = 0").fetchone()[0]
        counts = {r["state"]: r["n"] for r in conn.execute("SELECT state, COUNT(*) AS n FROM reviews GROUP BY state")}
        rows = conn.execute(
            "SELECT t.id, t.title, t.artist, t.movie, t.music_director, t.singer, t.language, r.found FROM reviews r"
            " JOIN tracks t ON t.id = r.track_id WHERE r.state = 'open' AND t.missing = 0 ORDER BY t.title COLLATE NOCASE LIMIT ?", (limit,)
        ).fetchall()
    items = [{**{k: r[k] for k in r.keys() if k != "found"}, **json.loads(r["found"])} for r in rows]
    running = _running()
    return {"checking": running and _checking, "checked": sum(counts.values()), "total": total, "open": counts.get("open", 0),
            "problem": _problem, "items": items}


def close(*track_ids: int) -> None:
    with get_conn() as conn:
        conn.executemany("UPDATE reviews SET state = 'done' WHERE track_id = ?", [(track_id,) for track_id in track_ids])
