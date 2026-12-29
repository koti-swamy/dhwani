"""Write a song's lyrics with several models, each doing what it is best at.

1. Demucs separates the voices, and Indic-Transcribe writes what it hears in them (indic.py, a program of its own).
2. The full Whisper model writes the parts sung in English.
3. If LRCLIB has the song's lyrics without times, their words are used instead, and only the times come from the singing.

Step 1 leaves just enough of a 4 GB graphics card for spoken commands. If there isn't enough for both after all, commands go
first: step 1 is stopped, and starts again afterwards.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from typing import Any

import align
import hear
import indic
import lyrics
from sounds import sound_key
import untimed
import voice

SECONDS = 1200  # a song takes 1 to 2 minutes; longer than this means it hangs
QUIET_SECONDS = 20  # without spoken commands before starting again
STOPS = 5  # then the song waits for another day
VERSION = indic.VERSION
MIN_PLACED = 0.7  # how clearly the words were placed in time: 0.74 and more for songs, up to 0.6 for words made up over music
MIN_SURE = -0.5  # how sure the model was of its writing (log); songs with known lyrics gave -0.14 to -0.39
CODES = {**align.LANGUAGES, "bengali": "bn", "gujarati": "gu", "odia": "or", "assamese": "as", "urdu": "ur", "nepali": "ne"}
NAMES = {code: name.capitalize() for name, code in CODES.items()}


class Busy(Exception):
    """The graphics card was needed for something else. Try again later."""


class Stopped(Busy):
    """The user stopped the work on songs."""


halted = threading.Event()  # the user chose "Stop fetching": no work on songs until they ask for some again


def stop() -> None:
    halted.set()
    voice._stop_guest()  # _run() sees `halted` before it would start the program again


@dataclass
class Written:
    lines: list[tuple[float, str]] = field(default_factory=list)
    words: list[Any] = field(default_factory=list)  # for each line: when each of its words is sung, or None
    record: dict[str, Any] | None = None  # the LRCLIB record that the words are from
    why: str = ""  # nothing was written


def python() -> Path:
    """The Python that has the models' packages: one of its own, or the one that DHWANI_INDIC_PYTHON names (Docker)."""
    named = os.environ.get("DHWANI_INDIC_PYTHON")
    return Path(named) if named else indic.HOME / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def available() -> bool:
    return python().is_file() and indic.folder() is not None and voice.has_graphics_card()


def _run(program: str, *arguments: str, seconds: float = 0) -> Any:
    """What a program of the lyrics writer's own Python prints. It gets the graphics card meanwhile."""
    command = [str(python()), program, *arguments]
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "PYTHONWARNINGS": "ignore", "PYTHONIOENCODING": "utf-8", "DHWANI_PARENT": str(os.getpid())}
    last = ""
    voice.forget_model(hear.MODEL)  # listen() may have left it there for the next song
    for _ in range(STOPS):
        if not halted.is_set():
            voice.wait_until_quiet(QUIET_SECONDS)
        if halted.is_set():
            raise Stopped("stopped by the user")
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as problems:
            process = voice.lend_graphics_card(lambda: subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=out, stderr=problems, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            ))
            try:
                process.wait(seconds or SECONDS)
            except subprocess.TimeoutExpired:
                raise RuntimeError("the lyrics writer took too long") from None
            finally:
                stopped = voice.take_back_graphics_card(process)
            if stopped:
                continue
            out.seek(0)
            problems.seek(0)
            if not process.returncode:
                return json.loads(out.read().decode("utf-8"))
            last = "".join(problems.read().decode("utf-8", "replace").strip().splitlines()[-1:])
            if process.returncode != indic.NO_ROOM and "out of memory" not in last.lower():
                raise RuntimeError(last or "the lyrics writer failed")
            voice.free_graphics_memory()
    raise Busy(last or "spoken commands needed the graphics card")


def _kept(place: Path, code: str | None) -> dict[str, Any] | None:
    """What is kept in a file about a song, if it is still good."""
    try:
        found = json.loads(place.read_text("utf-8"))
        if found["label"] == code and found["version"] == VERSION and place.with_suffix(".flac").is_file():
            return {**found, "words": [tuple(w) for w in found["words"]]}
    except (OSError, ValueError, KeyError):
        pass  # not heard yet
    return None


def heard_ahead(source: Path, language: str = "") -> bool:
    """Whether listen_ahead() has listened to a song that listen() wasn't asked for yet."""
    try:
        return _kept(indic.kept(source).with_suffix(".heard"), CODES.get(language.strip().lower())) is not None
    except OSError:
        return False


@voice.one_at_a_time
def listen_ahead(songs: list[tuple[Path, str]]) -> None:
    """Do the longest part of listen() for several songs at once, which is much faster. Problems are left to listen()."""
    todo: list[str] = []
    for source, language in songs:
        code = CODES.get(language.strip().lower())
        try:
            place = indic.kept(source)
        except OSError:
            continue
        if _kept(place.with_suffix(".json"), code) or _kept(place.with_suffix(".heard"), code):
            continue
        place.with_suffix(".heard").unlink(missing_ok=True)  # for another language or version
        todo += [str(source), code or "-"]
    if len(todo) > 2:
        try:
            _run(indic.__file__, "--ahead", *todo, seconds=SECONDS * len(todo) / 2)
        except RuntimeError as exc:
            print(f"[lyrics] listening ahead: {exc}", flush=True)


@voice.one_at_a_time
def listen(source: Path, language: str = "", more: bool = False) -> dict[str, Any]:
    """What is sung in `source`, English parts included: {"language", "words", "sure", "sung", "talk", "sounds"}.

    A song that was heard before isn't listened to again. With `more`, Whisper stays loaded for the next song."""
    code = CODES.get(language.strip().lower())
    kept = None
    try:
        kept = indic.kept(source).with_suffix(".json")
    except OSError:
        pass
    if kept and (found := _kept(kept, code)):
        return {**found, "sounds": _sounds(kept, more=more)}
    ahead = kept.with_suffix(".heard") if kept else None
    found = (_kept(ahead, code) if ahead else None) or _run(indic.__file__, str(source), *([code] if code else []))
    found["words"] = [tuple(w) for w in found["words"]]
    model = voice.lyrics_model(hear.MODEL) if found["english"] else None
    try:
        if model:
            from faster_whisper import decode_audio

            found["words"] = indic.finish(decode_audio(str(source)), found, model)
        if kept and kept.parent.is_dir():
            kept.write_text(json.dumps({**found, "label": code, "version": VERSION}, ensure_ascii=False), "utf-8")
            ahead.unlink(missing_ok=True)
        return {**found, "sounds": _sounds(kept, model, more)}
    finally:
        del model
        if not more:
            voice.forget_model(hear.MODEL)


def _sounds(kept: Path | None, model: Any = None, more: bool = False) -> Any:
    """What repeats.py needs, from the kept voices of a song; kept too. None if that isn't possible."""
    import numpy as np

    import repeats

    voices = kept.with_suffix(".flac") if kept else None
    if not voices or not voices.is_file():
        return None
    place = kept.with_suffix(".npy")
    try:
        return np.load(place)
    except (OSError, ValueError):
        pass  # not made yet
    own = model is None
    try:
        from faster_whisper import decode_audio

        sounds = repeats.listen(decode_audio(str(voices)), model or voice.lyrics_model(hear.MODEL))
        np.save(place, sounds)
        return sounds
    except Exception as exc:  # the lyrics are good without it, only less complete
        print(f"[lyrics] sounds of {kept.name}: {type(exc).__name__}: {exc}", flush=True)
        return None
    finally:
        model = None
        if own and not more:
            voice.forget_model(hear.MODEL)


def doubt(found: dict[str, Any], lines: list[Any]) -> str:
    """Why what was heard shouldn't be shown, or "" if it can be."""
    words = found["words"]
    if len({sound_key(w[2]) for w in words} - {""}) < hear.MIN_DIFFERENT or len(lines) < hear.MIN_LINES:
        return "too few words"
    if indic.certainty(words) < MIN_PLACED or found["sure"] < MIN_SURE:
        return "too unclear"
    return ""


def write(source: Path, title: str, artist: str = "", movie: str = "", language: str = "", length: float = 0.0) -> Written:
    """Timed lyrics for `source`. Raises lyrics.LyricsUnavailable if LRCLIB can't be asked now."""
    records = [r for r in lyrics.search(title, artist, movie) if r.get("plainLyrics") and not r.get("syncedLyrics")]
    found = listen(source, language)
    sung = NAMES.get(found["language"], "")
    lines = hear.to_lines(hear.tidy(found["words"]), sung)
    known = untimed.fit(lyrics.shortlist(records, title, artist, movie, length), found["words"], lines, sung)
    result = Written(known[1], record=known[0]) if known else Written(lines, why=doubt(found, lines))
    if result.why:
        return Written(why=result.why)
    import wordtimes

    result.words = wordtimes.time_words(result.lines, [w[:3] for w in found["words"]])
    return result
