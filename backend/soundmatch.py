"""Whether two files are the same recording, and which YouTube video has the sound of a file.

FFmpeg's fingerprints (Chromaprint) are compared on this computer. They stay nearly the same at another quality, volume or
starting point, but not for a cover, a live version or a song at another speed. Downloaded sound is deleted after the comparison.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import tempfile
from typing import Any
from urllib.parse import urlparse

import httpx
import numpy as np

import importer

SAME = 0.80  # share of equal bits. A cut copy at low quality had 0.93; other songs 0.51 to 0.53, and chance alone gives 0.5
SIMILAR = 0.65
PER_SECOND = 7.8  # numbers in a fingerprint
PART = 40  # seconds
PARTS = (0.2, 0.5, 0.8)  # where in the song they are; a video may have talking before, between or after
PREVIEW_PART = 20  # seconds of the 30 that Apple lets everyone hear
AT_ONCE = 3  # downloads
MOST_BYTES = 30_000_000


def fingerprint(path: Path) -> np.ndarray:
    """The fingerprint of a file; empty if it can't be made."""
    folder = importer.ffmpeg_dir()
    if not folder:
        raise importer.ImportProblem("FFmpeg is not installed")
    done = subprocess.run(
        [os.path.join(folder, "ffmpeg"), "-v", "error", "-nostdin", "-i", str(path), "-vn", "-ac", "1", "-f", "chromaprint", "-fp_format", "raw", "-"],
        capture_output=True, timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return np.frombuffer(done.stdout[: len(done.stdout) // 4 * 4], dtype="<u4") if not done.returncode else np.zeros(0, "<u4")


def alike(ours: np.ndarray, theirs: np.ndarray) -> float:
    """0.5 for different songs, near 1 for the same recording: the middle one of three parts, each where it fits best."""
    size = min(int(PART * PER_SECOND), len(ours) // 2)
    if size < 10 * PER_SECOND or len(theirs) < size:
        return 0.0
    found = []
    for place in PARTS:
        at = int((len(ours) - size) * place)
        found.append(_best(ours[at : at + size], theirs))
    return float(sorted(found)[1])


def _best(part: np.ndarray, whole: np.ndarray) -> float:
    """How alike a part is to the place in the whole where it fits best."""
    windows = np.lib.stride_tricks.sliding_window_view(whole, len(part))
    return 1 - int(np.bitwise_count(windows ^ part).sum(axis=1, dtype=np.int64).min()) / (32 * len(part))


def preview(ours: np.ndarray, url: str) -> float:
    """How alike a song and Apple's preview of a song are; 0 if it can't be told."""
    parts = urlparse(url)
    if parts.scheme != "https" or not (parts.hostname or "").endswith(".apple.com"):
        return 0.0
    try:
        reply = httpx.get(url, timeout=20)
        reply.raise_for_status()
    except httpx.HTTPError:
        return 0.0
    with tempfile.TemporaryDirectory(prefix="dhwani-sound-") as folder:
        file = Path(folder) / "preview.m4a"
        file.write_bytes(reply.content)
        theirs = fingerprint(file)
    size = int(PREVIEW_PART * PER_SECOND)
    if len(theirs) < size or len(ours) < size:
        return 0.0
    at = (len(theirs) - size) // 2
    return float(_best(theirs[at : at + size], ours))


def _sound(video: str, folder: Path) -> Path | None:
    """The sound of a video, in its lowest quality."""
    with importer._ydl(format="worstaudio/worst", outtmpl=str(folder / "%(id)s.%(ext)s"), max_filesize=MOST_BYTES) as ydl:
        ydl.extract_info(f"https://www.youtube.com/watch?v={video}", download=True)
    return next(folder.glob(f"{video}.*"), None)


def find(path: Path, videos: list[dict[str, Any]]) -> tuple[list[tuple[float, dict[str, Any]]], list[str]]:
    """([(how alike, video)] best first, problems). Stops at the first video with the same recording."""
    ours = fingerprint(path)
    scored: list[tuple[float, dict[str, Any]]] = []
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="dhwani-sound-") as folder:

        def check(video: dict[str, Any]) -> tuple[float, dict[str, Any]] | str:
            try:
                file = _sound(video["id"], Path(folder))
                if file is None:
                    return f"{video['id']}: nothing was downloaded"
                try:
                    return alike(ours, fingerprint(file)), video
                finally:
                    file.unlink(missing_ok=True)
            except Exception as exc:  # one video that can't be played must not stop the others
                return f"{video['id']}: {importer._friendly(exc)[:120]}"

        with ThreadPoolExecutor(AT_ONCE) as pool:
            for at in range(0, len(videos), AT_ONCE):
                for got in pool.map(check, videos[at : at + AT_ONCE]):
                    problems.append(got) if isinstance(got, str) else scored.append(got)
                if any(score >= SAME for score, _ in scored):
                    break
    return sorted(scored, key=lambda s: -s[0]), problems
