"""Whether a song from a phone is in the library already. A similar title never counts: remakes share titles."""
from __future__ import annotations

import hashlib
from pathlib import Path
import sqlite3
from typing import Any, Optional

import importer
from indexer import SONGS_DIR, get_conn
import soundmatch

NEAR = 10  # seconds two copies of a recording may differ in length
CUT = 90  # the same, where the laptop cut the song to fit its lyrics


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def by_file(conn: sqlite3.Connection, size: int, sha256: str) -> Optional[int]:
    """The song with exactly this file."""
    for row in conn.execute("SELECT id, filename FROM tracks WHERE file_size = ? AND missing = 0", (size,)).fetchall():
        try:
            if digest(SONGS_DIR / row["filename"]) == sha256.lower():
                return row["id"]
        except OSError:
            continue  # the next scan notices
    return None


def _print_of(row: sqlite3.Row) -> Any:
    """The fingerprint of a song in the library, made once for each version of its file."""
    with get_conn() as conn:
        kept = conn.execute("SELECT data FROM fingerprints WHERE track_id = ? AND file_size = ?", (row["id"], row["file_size"])).fetchone()
    if kept:
        return soundmatch.np.frombuffer(kept["data"], dtype="<u4")
    made = soundmatch.fingerprint(SONGS_DIR / row["filename"])
    with get_conn() as conn:
        conn.execute("INSERT OR REPLACE INTO fingerprints(track_id, file_size, data) SELECT id, ?, ? FROM tracks WHERE id = ?",
                     (row["file_size"], made.tobytes(), row["id"]))
    return made


def by_sound(path: Path, seconds: float) -> Optional[int]:
    """The song that is the same recording, perhaps at another quality. None if there is none or it can't be told."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, filename, file_size FROM tracks WHERE missing = 0 AND ABS(duration - ?) <= CASE WHEN trimmed THEN ? ELSE ? END ORDER BY ABS(duration - ?)",
            (seconds, CUT, NEAR, seconds),
        ).fetchall()
    if not rows:
        return None
    try:
        ours = soundmatch.fingerprint(path)
        for row in rows:
            if soundmatch.alike(ours, _print_of(row)) >= soundmatch.SAME:
                return row["id"]
    except (importer.ImportProblem, OSError, soundmatch.subprocess.SubprocessError) as exc:
        print(f"[same song] {path.name}: {exc}", flush=True)
    return None
