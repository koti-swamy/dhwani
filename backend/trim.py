"""Make a shorter copy of an MP3 without re-encoding it. The source file is only ever read."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np
from mutagen.mp3 import MP3

import align
from importer import ffmpeg_dir

RATE = 8000
NEARBY = 0.35  # how far an edge may move to reach a quiet spot
MAX_AUTO = 0.25
MIN_AUTO_LINES = 8

Range = tuple[float, float]


class TrimProblem(Exception):
    """The copy could not be made, or did not come out right."""


@dataclass
class Cut:
    start: float
    end: float
    where: str  # start | middle | talk | end
    automatic: bool  # safe enough to do without asking


def _run(tool: str, *args: str) -> subprocess.CompletedProcess:
    folder = ffmpeg_dir()
    if not folder:
        raise TrimProblem("FFmpeg is not installed. Run: winget install --id Gyan.FFmpeg")
    exe = next(Path(folder).glob(f"{tool}*"), None) or tool
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run([str(exe), "-hide_banner", *args], capture_output=True, timeout=120, creationflags=flags)


def _loudness(path: Path, start: float, end: float) -> tuple[float, np.ndarray]:
    """(start, energy of each 10 ms) of part of a song."""
    start = max(0.0, start)
    done = _run("ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{max(0.1, end - start):.3f}", "-i", str(path),
                "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-")
    sound = np.frombuffer(done.stdout, dtype=np.float32)
    step = RATE // 100
    blocks = sound[: len(sound) // step * step].reshape(-1, step)
    energy = np.sqrt((blocks**2).mean(axis=1)) if len(blocks) else np.zeros(1)
    return start, np.convolve(energy, np.ones(5) / 5, mode="same")


def _quietest(path: Path, at: float, low: float, high: float) -> float:
    """The quietest moment near `at`."""
    start, energy = _loudness(path, max(low, at - NEARBY), min(high, at + NEARBY))
    return start + (int(energy.argmin()) + 0.5) / 100


def plan(path: Path, found: align.Match, lines: list[tuple[float, str]], length: float) -> list[Cut]:
    """Cuts that would make the song fit its lyrics. `lines` are the lyrics with their own times."""
    matched = [run.shift + t for run in found.runs for t in (lines[n][0] for n in run.lines)]
    cuts: list[Cut] = []
    for start, end, where in found.extra:
        if where == "start":
            start, end = 0.0, _quietest(path, end, 0.5, length)
        elif where == "end":
            start, end = _quietest(path, start, 0.0, length - 0.5), length
        else:  # keep the length of the cut, and slide it a little to where both edges are quiet
            base, energy = _loudness(path, start - NEARBY, end + 0.1)  # singing starts right after
            n = round((end - start) * 100)
            size, spare = end - start, len(energy) - n
            if spare > 0:
                start = base + (int((energy[:spare] + energy[n:]).argmin()) + 0.5) / 100
            end = start + size
        cuts.append(Cut(round(start, 3), round(end, 3), where, False))
    total = sum(c.end - c.start for c in cuts)
    for cut in cuts:
        clear = not any(cut.start - 0.2 < t < cut.end - 0.2 for t in matched)
        cut.automatic = clear and found.agree >= MIN_AUTO_LINES and total <= length * MAX_AUTO
    return cuts


def kept_parts(cuts: list[Range], length: float) -> list[Range]:
    parts, at = [], 0.0
    for start, end in sorted(cuts):
        if start - at > 0.05:
            parts.append((at, start))
        at = max(at, end)
    if length - at > 0.05:
        parts.append((at, length))
    return parts


def before_cuts(at: float, cuts: list[tuple[float, float]]) -> float:
    """The time in the uncut song for a time in the trimmed one."""
    for start, end in sorted(cuts):
        if at >= start:
            at += end - start
    return at


def after_cuts(at: float, cuts: list[Range]) -> float | None:
    """Where a moment of the original is in the shorter copy; None if it was cut out."""
    removed = 0.0
    for start, end in sorted(cuts):
        if at >= end:
            removed += end - start
        elif at >= start:
            return None
    return at - removed


def make_copy(source: Path, target: Path, cuts: list[Range]) -> list[Range]:
    """Write `source` without `cuts` to `target`, a new file. Returns the cuts exactly as made."""
    source, target = Path(source), Path(target)
    if source.resolve() == target.resolve():
        raise TrimProblem("The edited copy needs its own file name")
    audio = MP3(str(source)).info
    frame = (1152 if audio.sample_rate >= 32000 else 576) / audio.sample_rate  # an MP3 can only be cut between frames
    exact = [(round(max(0.0, a) / frame) * frame, audio.length if b >= audio.length - frame else round(b / frame) * frame) for a, b in cuts]
    parts = kept_parts(exact, audio.length)
    wanted = sum(b - a for a, b in parts)
    if not parts or wanted < 1:
        raise TrimProblem("That would remove the whole song")
    with tempfile.TemporaryDirectory(prefix="dhwani-trim-") as folder:
        made = Path(folder) / "made.mp3"
        name = str(source.resolve()).replace("\\", "/").replace("'", "'\\''")
        rows = ["ffconcat version 1.0"]
        for a, b in parts:
            rows.append(f"file '{name}'")
            if a > 0:
                rows.append(f"inpoint {a:.6f}")
            if b < audio.length:
                rows.append(f"outpoint {b:.6f}")
        plan_file = Path(folder) / "parts.txt"
        plan_file.write_text("\n".join(rows), encoding="utf-8")
        done = _run("ffmpeg", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(plan_file), "-map", "0:a:0", "-c", "copy", str(made))
        if done.returncode or not made.is_file():
            raise TrimProblem(f"FFmpeg could not cut this song: {done.stderr.decode(errors='replace')[-200:]}")
        length = MP3(str(made)).info.length
        if abs(length - wanted) > 0.15:
            raise TrimProblem(f"The cut song is {length:.1f} s long instead of {wanted:.1f} s")
        if _run("ffmpeg", "-v", "error", "-xerror", "-i", str(made), "-f", "null", "-").returncode:
            raise TrimProblem("The cut song does not play cleanly")
        shutil.move(str(made), str(target))
    return exact
