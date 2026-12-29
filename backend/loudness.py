"""Measure how loud each song is, so loud ones can be played a little quieter. MP3 files are never changed."""
from __future__ import annotations

import re
import sqlite3
import subprocess
import threading
from pathlib import Path

from indexer import SONGS_DIR, get_conn

TARGET_LUFS = -14.0
RECHECK_SECONDS = 300

_start_lock = threading.Lock()
_worker: threading.Thread | None = None


def measure(path: Path, ffmpeg_folder: str) -> float | None:
    """Volume change in dB (0 or less) that brings the song to the common level, or None if it can't be read."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    try:
        run = subprocess.run(
            [str(Path(ffmpeg_folder) / "ffmpeg"), "-hide_banner", "-nostats", "-nostdin", "-threads", "1", "-i", str(path),
             "-vn", "-af", "ebur128", "-f", "null", "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, creationflags=flags,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return gain_from(run.stderr) if run.returncode == 0 else None


def gain_from(report: str) -> float | None:
    """Read the overall loudness from the end of FFmpeg's report."""
    summary = report.rpartition("Summary:")[2] if "Summary:" in report else ""
    found = re.search(r"\bI:\s*(-?[\d.]+|-?inf|nan) LUFS", summary)
    if not found:
        return None
    try:
        level = float(found[1])
    except ValueError:
        return None
    if not -70 < level < 20:
        return 0.0  # silence
    return round(min(0.0, TARGET_LUFS - level), 2)


def measure_missing(ffmpeg_folder: str, failed: set[int]) -> int:
    """Measure every song not measured yet, one at a time. Returns how many were done."""
    done = 0
    with get_conn() as conn:
        rows = conn.execute("SELECT id, filename FROM tracks WHERE gain_db IS NULL AND missing = 0").fetchall()
    for r in rows:
        if r["id"] in failed:
            continue
        gain = measure(SONGS_DIR / r["filename"], ffmpeg_folder)
        if gain is None:
            failed.add(r["id"])  # tried again after a restart
            continue
        with get_conn() as conn:
            conn.execute("UPDATE tracks SET gain_db = ? WHERE id = ?", (gain, r["id"]))
        done += 1
    return done


def _work() -> None:
    from importer import ffmpeg_dir  # importer uses this module too

    failed: set[int] = set()
    pause = threading.Event()
    while True:
        try:
            folder = ffmpeg_dir()
            done = measure_missing(folder, failed) if folder else 0
            if done:
                print(f"[loudness] measured {done} songs", flush=True)
        except sqlite3.Error as exc:
            print(f"[loudness] will try again: {exc}", flush=True)
        pause.wait(RECHECK_SECONDS)


def start() -> None:
    global _worker
    with _start_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="loudness", daemon=True)
            _worker.start()
