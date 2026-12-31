"""Keep each song's lyrics, and the uncut MP3 of every song that was trimmed to fit them."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import time
from typing import Any

from mutagen.mp3 import MP3

from indexer import SONGS_DIR, get_conn
from lyrics import LyricsUnavailable
from letters import english_letters
from sounds import sound_key

ORIGINALS_DIR = SONGS_DIR / ".originals"  # the library scan doesn't look in here
MISS_DAYS = 30
RETRY_HOURS = (1, 4, 16, 48)
JOINT = "joint"
WORDS_TRIES = 3  # a song that crashes Whisper must not hold up the others forever
WRITER_TRIES = 3
CHECKED = "sections"  # writer of LRCLIB's lyrics that were compared with the singing line by line
TIMED = "state IN ('fits', 'partial', 'trimmed')"
RETIMED = "Times corrected from the singing"
FILLED = "Missing parts written from the singing"
WRITTEN = ("heard", "unclear", "placed")  # LRCLIB has no timed lyrics for these yet. "placed": it has them without times
UNTIMED = f"words = '' AND lines != '[]' AND words_tries < {WORDS_TRIES}"


OLD_WRITER = f"state IN ('heard', 'unclear') AND writer = '' AND writer_tries < {WRITER_TRIES}"
TO_CHECK = f"({TIMED} OR state = 'placed') AND writer = '' AND words != '' AND writer_tries < {WRITER_TRIES}"
AHEAD = 5  # songs to listen to at once; a newly added song waits until they are done
LEAST = 0.5  # of the different words that the old lyrics had


# Songs that "Fetch details and lyrics" looks for lyrics of. Lyrics the user corrected are theirs, even if they removed every line
MISSING = "t.missing = 0 AND (l.track_id IS NULL OR (l.lines = '[]' AND l.state != 'edited'))"
WAITING, LOOKED, FAILED = 1, 2, 3  # values of lyrics.asked


class SongInUse(Exception):
    """Windows keeps a file locked while it is being played."""


def _rename(path: Path, target: Path) -> None:
    for attempt in range(10):
        try:
            path.rename(target)
            return
        except PermissionError as exc:
            if attempt == 9:
                raise SongInUse("This song is in use. Stop it on your other devices and try again.") from exc
            time.sleep(0.3)


def _due(result: Any, tries: int) -> str | None:
    """When to look again, as an SQLite time offset; None if there is nothing left to look for."""
    if result is None:  # LRCLIB or Whisper had a problem
        return f"+{RETRY_HOURS[min(tries, len(RETRY_HOURS) - 1)]} hours"
    if result.state == "none":
        return "+0 days"  # next: write them from the singing
    return f"+{MISS_DAYS} days" if result.state in WRITTEN else None  # LRCLIB may have them by then


def save(conn: sqlite3.Connection, track_id: int, result: Any, trimmed: bool, tries: int = 0) -> str:
    """Store what prepare() found (None: it failed, try later). Returns a message for the user."""
    message = result.message if result else "Lyrics could not be checked now. Dhwani tries again later"
    lines = (result.lines if trimmed else result.before) if result else []
    conn.execute(
        """
        INSERT INTO lyrics(track_id, state, record_id, raw, lines, lines_uncut, cuts, message, tries, words, writer, next_try)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now', ?))
        ON CONFLICT(track_id) DO UPDATE SET
            state = excluded.state, record_id = excluded.record_id, raw = excluded.raw, lines = excluded.lines,
            lines_uncut = excluded.lines_uncut, cuts = excluded.cuts, message = excluded.message,
            tries = excluded.tries, next_try = excluded.next_try, words = excluded.words, words_tries = 0, writer = excluded.writer, written = '[]'
        """,
        (
            track_id, result.state if result else "later", result.record_id if result else None, result.raw if result else "",
            json.dumps(lines, ensure_ascii=False), json.dumps(result.before if result else [], ensure_ascii=False),
            json.dumps(result.cuts if trimmed else []), message, tries + 1,
            json.dumps(result.words) if result and result.words and not trimmed else "", result.writer if result else "", _due(result, tries),
        ),
    )
    if lines:
        conn.execute("UPDATE tracks SET lyrics_version = lyrics_version + 1 WHERE id = ?", (track_id,))
    return message


def stream_url(track_id: int, audio_version: int) -> str:
    """Unchanged songs keep their old address, so copies saved on phones stay valid."""
    return f"/api/stream/{track_id}" + (f"?v={audio_version}" if audio_version else "")


def get(track_id: int) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT l.state, l.lines, l.words, l.message, l.written, t.lyrics_version, t.audio_version FROM lyrics l JOIN tracks t ON t.id = l.track_id WHERE t.id = ?",
            (track_id,),
        ).fetchone()
    if not row:
        return None
    return {
        "track_id": track_id, "stream_url": stream_url(track_id, row["audio_version"]), "message": row["message"],
        "lines": json.loads(row["lines"]),
        "words": json.loads(row["words"] or "null"),  # for each line: when each of its words is sung, or null
        "auto": row["state"] == "heard",  # written by Whisper, so expect mistakes
        "written": json.loads(row["written"]),  # numbers of the lines that LRCLIB doesn't have
        "editable": row["state"] in ("heard", "edited") or row["written"] != "[]",
    }


def edit(track_id: int, lines: list[tuple[float, str]]) -> bool:
    """Replace lyrics that were written from the singing, even if only in part, with corrected ones. Returns False if the song has none."""
    import trim

    lines = sorted(lines)
    text = json.dumps(lines, ensure_ascii=False)
    with get_conn() as conn:
        row = conn.execute("SELECT cuts FROM lyrics WHERE track_id = ?", (track_id,)).fetchone()
        cuts = [(a, b) for a, b, _ in json.loads(row["cuts"])] if row else []
        uncut = json.dumps([(round(trim.before_cuts(at, cuts), 2), line) for at, line in lines], ensure_ascii=False)
        done = conn.execute(
            """
            UPDATE lyrics SET state = 'edited', lines = ?, lines_uncut = ?, words = '', words_tries = 0, message = 'Lyrics corrected by you', next_try = NULL,
                   written = '[]'
            WHERE track_id = ? AND (state IN ('heard', 'edited') OR written != '[]')
            """,
            (text, uncut, track_id),
        ).rowcount
        if done:
            conn.execute("UPDATE tracks SET lyrics_version = lyrics_version + 1 WHERE id = ?", (track_id,))
    return bool(done)


def save_words(track_id: int, lines: list[Any], words: list[Any]) -> bool:
    """Store when each word is sung. Returns False if the lyrics are no longer the `lines` these times were made for."""
    with get_conn() as conn:
        row = conn.execute("SELECT lines FROM lyrics WHERE track_id = ?", (track_id,)).fetchone()
        if not row or json.loads(row["lines"]) != json.loads(json.dumps(lines)):
            return False
        done = conn.execute(
            "UPDATE lyrics SET words = ? WHERE track_id = ? AND lines = ?", (json.dumps(words), track_id, row["lines"])
        ).rowcount
        if done:
            conn.execute("UPDATE tracks SET lyrics_version = lyrics_version + 1 WHERE id = ?", (track_id,))
    return bool(done)


def next_untimed() -> sqlite3.Row | None:
    """Claim a song that has lyrics but no word times yet, newest first. The try is counted now, in case listening ends in a crash."""
    with get_conn() as conn:
        row = conn.execute(
            f"""
            SELECT t.id, t.title, t.filename, t.language, l.lines, l.words_tries FROM lyrics l JOIN tracks t ON t.id = l.track_id
            WHERE {UNTIMED} ORDER BY l.words_tries, t.id DESC LIMIT 1
            """
        ).fetchone()
        if row:
            conn.execute("UPDATE lyrics SET words_tries = words_tries + 1 WHERE track_id = ?", (row["id"],))
        return row


def time_song(row: sqlite3.Row) -> bool:
    """Listen to a song from next_untimed() and store when its words are sung."""
    import review
    import wordtimes

    lines = json.loads(row["lines"])
    return save_words(row["id"], lines, wordtimes.listen(SONGS_DIR / row["filename"], lines, review.sung_in(row["id"], row["language"])))


def _write(path: Path, song: sqlite3.Row) -> Any:
    """Lyrics from the singing, for a song LRCLIB has no timed ones for."""
    import hear
    import joint
    from prepare import Prepared
    import review

    language = review.sung_in(song["id"], song["language"])
    if joint.available():
        found = joint.write(path, song["title"], song["artist"], song["movie"], language, float(song["duration"] or 0))
        lines = found.lines
        if found.record:
            return Prepared("placed", "Lyrics from LRCLIB, timed to the singing", found.record["id"], found.record["plainLyrics"],
                            before=lines, lines=lines, words=found.words)  # check() looks for what they leave out
        if lines:
            return Prepared("heard", "Lyrics written from the singing. They may have mistakes",
                            before=lines, lines=lines, words=found.words, writer=JOINT)
        return Prepared("unclear", "No lyrics found, and the singing is too unclear to write them", writer=JOINT)
    lines = hear.write(path, language)
    if not lines:
        return Prepared("unclear", "No lyrics found, and the singing is too unclear to write them")
    return Prepared("heard", "Lyrics written from the singing. They may have mistakes", before=lines, lines=lines)


def _after(song: int) -> list[tuple[Path, str]]:
    """The songs that next_unchecked() will claim next, after the one it just did."""
    import review

    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT t.id, t.filename, t.language FROM lyrics l JOIN tracks t ON t.id = l.track_id
            WHERE {TO_CHECK} AND t.id != ? ORDER BY l.writer_tries, t.id DESC LIMIT ?
            """,
            (song, AHEAD - 1),
        ).fetchall()
    return [(SONGS_DIR / row["filename"], review.sung_in(row["id"], row["language"])) for row in rows]


def next_unchecked() -> sqlite3.Row | None:
    """Claim a song with lyrics from LRCLIB that weren't compared with its singing line by line yet."""
    import joint

    if not joint.available():
        return None
    with get_conn() as conn:
        row = conn.execute(
            f"""
            SELECT t.*, l.state, l.raw, l.lines, l.cuts, l.message, l.written FROM lyrics l JOIN tracks t ON t.id = l.track_id
            WHERE {TO_CHECK} ORDER BY l.writer_tries, t.id DESC LIMIT 1
            """
        ).fetchone()
        if row:
            conn.execute("UPDATE lyrics SET writer_tries = writer_tries + 1 WHERE track_id = ?", (row["id"],))
        return row


def check(row: sqlite3.Row) -> str:
    """Listen to a song from next_unchecked(), put its lines where they are sung, and write the sung parts that LRCLIB doesn't have."""
    import joint
    import lyrics
    import review
    import sections
    import trim
    import untimed

    language = review.sung_in(row["id"], row["language"])
    try:
        path, after = SONGS_DIR / row["filename"], _after(row["id"])
        if not joint.heard_ahead(path, language):
            joint.listen_ahead([(path, language), *after])
        found = joint.listen(path, language, more=bool(after) and joint.heard_ahead(*after[0]))
        written = set(json.loads(row["written"]))  # by an earlier check; they are looked for again
        old = [(at, text) for n, (at, text) in enumerate(json.loads(row["lines"])) if n not in written]
        if row["state"] == "placed":  # LRCLIB's words without times; other lines among them were only heard
            given, own = [], set(untimed.split(row["raw"], language))
        else:
            given, own = [(at, english_letters(text, language)) for at, text in lyrics.parse_lrc(row["raw"])], None
        done = sections.compare(given, old, own, found, float(row["duration"] or 0), joint.NAMES.get(found["language"], ""))
    except joint.Busy:  # not this song's fault
        with get_conn() as conn:
            conn.execute("UPDATE lyrics SET writer_tries = writer_tries - 1 WHERE track_id = ?", (row["id"],))
        raise
    with get_conn() as conn:
        now = conn.execute("SELECT state, lines FROM lyrics WHERE track_id = ?", (row["id"],)).fetchone()
        if not now or (now["state"], now["lines"]) != (row["state"], row["lines"]):
            return "changed meanwhile"
        cuts = [(a, b) for a, b, _ in json.loads(row["cuts"])]
        uncut = [(round(trim.before_cuts(at, cuts), 2), text) for at, text in done.lines]
        message = row["message"].replace(f". {RETIMED}", "").replace(f". {FILLED}", "")
        message += (f". {RETIMED}" if done.moved else "") + (f". {FILLED}" if done.written else "")
        conn.execute(
            "UPDATE lyrics SET lines = ?, lines_uncut = ?, words = ?, written = ?, writer = ?, message = ? WHERE track_id = ?",
            (json.dumps(done.lines, ensure_ascii=False), json.dumps(uncut, ensure_ascii=False), json.dumps(done.words),
             json.dumps(done.written), CHECKED, message, row["id"]),
        )
        conn.execute("UPDATE tracks SET lyrics_version = lyrics_version + 1 WHERE id = ?", (row["id"],))
    return f"{'lines moved' if done.moved else 'times kept'}, {len(done.written)} lines written"


def next_rewrite() -> sqlite3.Row | None:
    """Claim a song whose lyrics were written before joint.py could do it. The try is counted now, in case it ends in a crash."""
    import joint

    if not joint.available():
        return None
    with get_conn() as conn:
        row = conn.execute(
            f"""
            SELECT t.*, l.state, l.lines, l.tries FROM lyrics l JOIN tracks t ON t.id = l.track_id
            WHERE {OLD_WRITER} ORDER BY l.writer_tries, l.state, t.id DESC LIMIT 1
            """
        ).fetchone()
        if row:
            conn.execute("UPDATE lyrics SET writer_tries = writer_tries + 1 WHERE track_id = ?", (row["id"],))
        return row


def worse(old: list[Any], result: Any) -> bool:
    """Whether new lyrics have so much less than the old ones that something must have gone wrong."""
    def different(lines: list[Any]) -> int:
        return len({sound_key(word) for _, text in lines for word in text.split()} - {""})

    return result.state == "unclear" or different(result.lines) < LEAST * different(old)


def rewrite(row: sqlite3.Row) -> str:
    """Write a song from next_rewrite() again. Its old lyrics stay if the new ones are doubtful, or if they were corrected meanwhile."""
    import joint

    try:
        result = _write(SONGS_DIR / row["filename"], row)
    except (LyricsUnavailable, joint.Busy):  # not this song's fault
        with get_conn() as conn:
            conn.execute("UPDATE lyrics SET writer_tries = writer_tries - 1 WHERE track_id = ?", (row["id"],))
        raise
    keep = row["state"] == "heard" and worse(json.loads(row["lines"]), result)
    with get_conn() as conn:
        now = conn.execute("SELECT state, lines FROM lyrics WHERE track_id = ?", (row["id"],)).fetchone()
        if not now or (now["state"], now["lines"]) != (row["state"], row["lines"]):
            return "changed meanwhile"
        if keep or result.state == "unclear":
            conn.execute("UPDATE lyrics SET writer = ? WHERE track_id = ?", (JOINT, row["id"]))
            return "kept" if keep else "unclear"
        save(conn, row["id"], result, False, row["tries"])
    return result.state


def _file_changed(conn: sqlite3.Connection, track_id: int, path: Path, trimmed: bool) -> None:
    """The MP3 was replaced: devices must fetch it again, and its loudness is measured again."""
    info = MP3(str(path)).info
    conn.execute(
        """
        UPDATE tracks SET duration = ?, bitrate = ?, file_size = ?, gain_db = NULL, trimmed = ?,
               audio_version = audio_version + 1 WHERE id = ?
        """,
        (float(info.length or 0), int(info.bitrate or 0), path.stat().st_size, int(trimmed), track_id),
    )


def undo_trim(track_id: int) -> bool:
    """Put the uncut MP3 back. Returns False if there is none."""
    with get_conn() as conn:
        row = conn.execute("SELECT filename, trimmed FROM tracks WHERE id = ?", (track_id,)).fetchone()
    if not row or not row["trimmed"]:
        return False
    path, original = SONGS_DIR / row["filename"], ORIGINALS_DIR / row["filename"]
    if not original.is_file():
        return False
    short = ORIGINALS_DIR / f"{row['filename']}.trimmed"
    short.unlink(missing_ok=True)
    _rename(path, short)
    try:
        original.rename(path)
        with get_conn() as conn:
            _file_changed(conn, track_id, path, trimmed=False)
            conn.execute(
                "UPDATE lyrics SET lines = lines_uncut, words = '', words_tries = 0, cuts = '[]', message = 'Uncut version restored' WHERE track_id = ?", (track_id,)
            )
            conn.execute("UPDATE tracks SET lyrics_version = lyrics_version + 1 WHERE id = ?", (track_id,))
    except Exception:
        if path.exists():
            path.rename(original)
        short.rename(path)
        raise
    short.unlink(missing_ok=True)
    return True


def ask_missing(more: bool = False) -> int:
    """Look for lyrics of every song without any as soon as possible; with `more` only of those that stop_missing() set aside.

    Returns how many songs were added to the line.

    Songs that have lyrics are left alone, and no song found this way is ever cut."""
    with get_conn() as conn:
        if not more:
            conn.execute("UPDATE lyrics SET asked = 0 WHERE asked IN (?, ?)", (LOOKED, FAILED))
        songs = conn.execute(
            f"SELECT t.id FROM tracks t LEFT JOIN lyrics l ON l.track_id = t.id WHERE {MISSING} AND COALESCE(l.asked, 0) != ?"
            + (" AND t.lyrics_left" if more else ""), (WAITING,)
        ).fetchall()
        conn.execute("UPDATE tracks SET lyrics_left = 0 WHERE lyrics_left")
        conn.executemany(
            """
            INSERT INTO lyrics(track_id, state, message, next_try, asked, keep_audio) VALUES (?, 'later', 'Lyrics are being looked for', datetime('now'), ?, 1)
            ON CONFLICT(track_id) DO UPDATE SET next_try = excluded.next_try, asked = excluded.asked, keep_audio = 1
            """,
            [(song["id"], WAITING) for song in songs],
        )
    return len(songs)


def ask_one(track_id: int) -> bool | None:
    """Look for one song's lyrics, before those of all songs that wait. Like ask_missing(), it never cuts the song.

    False if it is being worked on now, None if the song has lyrics or doesn't exist."""
    with get_conn() as conn:
        song = conn.execute(
            f"""
            SELECT l.asked = {WAITING} AND l.next_try > datetime('now') AS working
            FROM tracks t LEFT JOIN lyrics l ON l.track_id = t.id WHERE t.id = ? AND {MISSING}
            """,
            (track_id,),
        ).fetchone()
        if not song:
            return None
        if song["working"]:
            return False
        conn.execute(
            """
            INSERT INTO lyrics(track_id, state, message, next_try, asked, keep_audio)
            VALUES (?, 'later', 'Lyrics are being looked for', datetime('now', '-1 year'), ?, 1)
            ON CONFLICT(track_id) DO UPDATE SET next_try = excluded.next_try, asked = excluded.asked, keep_audio = 1
            """,
            (track_id, WAITING),
        )
        conn.execute("UPDATE tracks SET lyrics_left = 0 WHERE id = ?", (track_id,))
        return True


def stop_missing() -> None:
    """Take the songs of ask_missing() out of the line, also one that a restart left claimed. lyrics_left remembers them."""
    due = f"asked IN ({WAITING}, {FAILED})"
    with get_conn() as conn:
        conn.execute(f"UPDATE tracks SET lyrics_left = 1 WHERE id IN (SELECT track_id FROM lyrics WHERE {due})")
        conn.execute(f"DELETE FROM lyrics WHERE {due} AND state = 'later' AND tries = 0")
        conn.execute(f"UPDATE lyrics SET asked = 0, next_try = datetime('now', '+{MISS_DAYS} days') WHERE {due}")


def left() -> int:
    """Songs that stop_missing() set aside and that still have no lyrics."""
    with get_conn() as conn:
        return conn.execute(f"SELECT COUNT(*) FROM tracks t LEFT JOIN lyrics l ON l.track_id = t.id WHERE t.lyrics_left AND {MISSING}").fetchone()[0]


def missing_progress() -> dict[str, int]:
    """Songs without lyrics, and how the last "Fetch details and lyrics" is going."""
    with get_conn() as conn:
        return dict(conn.execute(
            f"""
            SELECT COALESCE(SUM({MISSING}), 0) AS missing, COALESCE(SUM(l.asked = {WAITING}), 0) AS waiting,
                   COALESCE(SUM(l.asked = {LOOKED} AND l.lines != '[]'), 0) AS found, COALESCE(SUM(l.asked = {FAILED}), 0) AS failed
            FROM tracks t LEFT JOIN lyrics l ON l.track_id = t.id WHERE t.missing = 0
            """
        ).fetchone())


def next_due() -> sqlite3.Row | None:
    """Claim a song whose lyrics should be looked for now. Songs without a row here are left alone.

    A claimed song comes back after an hour if the work on it never finishes. Details come first: they may tell a song's real name."""
    import review

    later = review.waiting_for()
    with get_conn() as conn:
        row = conn.execute(
            f"""
            SELECT t.*, l.state, l.tries, l.next_try, l.asked, l.keep_audio FROM lyrics l JOIN tracks t ON t.id = l.track_id
            WHERE l.next_try <= datetime('now') AND t.fill_details NOT IN ({', '.join('?' * len(later))}) ORDER BY l.next_try LIMIT 1
            """,
            later,
        ).fetchone()
        if row and not conn.execute(
            "UPDATE lyrics SET next_try = datetime('now', '+1 hour') WHERE track_id = ? AND next_try = ?", (row["id"], row["next_try"])
        ).rowcount:
            return None  # another copy of the app was faster
        return row


def look_under_new_title(track_id: int) -> bool:
    """The user corrected a song's title: LRCLIB may have the lyrics that were only written from the singing, or not found."""
    marks = ", ".join("?" * len(WRITTEN))
    with get_conn() as conn:
        return bool(conn.execute(
            f"UPDATE lyrics SET next_try = datetime('now') WHERE track_id = ? AND state IN ({marks})", (track_id, *WRITTEN)
        ).rowcount)


def look_again(row: sqlite3.Row) -> None:
    """Try a song once more, and trim it if its lyrics are there now. If LRCLIB has none, write them from the singing."""
    import joint
    from prepare import prepare
    import review

    row = {**dict(row), "title": review.heard_title(row["id"]) or row["title"], "language": review.sung_in(row["id"], row["language"])}
    path, work = SONGS_DIR / row["filename"], SONGS_DIR / ".incoming" / f"lyrics-{row['id']}.mp3"
    result, trimmed, in_use = None, False, False
    try:
        work.parent.mkdir(parents=True, exist_ok=True)
        result = prepare(path, work, row["title"], row["artist"], row["movie"], row["language"], None, not row["keep_audio"])
        if result.state == "none" and row["state"] not in WRITTEN:
            result = _write(path, row)
    except joint.Stopped:
        work.unlink(missing_ok=True)
        return
    except LyricsUnavailable as exc:
        print(f"[lyrics] {exc}", flush=True)
    except Exception as exc:
        print(f"[lyrics] {row['title']}: {type(exc).__name__}: {exc}", flush=True)
    original = ORIGINALS_DIR / row["filename"]
    try:
        with get_conn() as conn:
            now = conn.execute("SELECT state FROM lyrics WHERE track_id = ?", (row["id"],)).fetchone()
            if not now or now["state"] == "edited":
                return  # deleted or corrected by hand meanwhile
            if now["state"] in WRITTEN and (result is None or result.state == "none"):
                again = f"+{RETRY_HOURS[0]} hours" if result is None and row["asked"] == WAITING else f"+{MISS_DAYS} days"
                conn.execute("UPDATE lyrics SET next_try = datetime('now', ?) WHERE track_id = ?", (again, row["id"]))
                return  # nothing better yet
        if result and result.song:
            original.parent.mkdir(parents=True, exist_ok=True)  # the song may be in a folder of its own
            try:
                if not original.exists():
                    _rename(path, original)
                    trimmed = True
                    work.rename(path)
            except SongInUse:
                in_use = True  # its lyrics fit the uncut song meanwhile
        with get_conn() as conn:
            save(conn, row["id"], result, trimmed, row["tries"])
            if trimmed:
                _file_changed(conn, row["id"], path, trimmed=True)
            if in_use:
                conn.execute(
                    "UPDATE lyrics SET next_try = datetime('now', '+1 hour'), message = ? WHERE track_id = ?",
                    ("This song was playing. It will be trimmed later", row["id"]),
                )
    except Exception:
        if trimmed:
            path.unlink(missing_ok=True)
            original.rename(path)
        raise
    finally:
        work.unlink(missing_ok=True)
        with get_conn() as conn:
            conn.execute("UPDATE lyrics SET asked = ? WHERE track_id = ? AND asked != 0", (LOOKED if result else FAILED, row["id"]))
            if result:  # the user may have stopped meanwhile. Without a row, the result was not kept
                conn.execute("UPDATE tracks SET lyrics_left = 0 WHERE id = ? AND id IN (SELECT track_id FROM lyrics)", (row["id"],))
