"""Give a new song its lyrics and trim it to them, without anyone's help.

Everything but the LRCLIB search runs on this laptop: Whisper listens, fixed rules compare
what it hears with the lyrics, and FFmpeg cuts. The source file is never changed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import mutagen

import align
import lyrics
import trim
from letters import english_letters, has_indic

WHERE = {"start": "from the start", "middle": "from the middle", "end": "from the end"}


@dataclass
class Prepared:
    # fits | trimmed | partial (the MP3 lacks some of the song) | none (LRCLIB has no lyrics, singing not heard yet)
    # | placed (LRCLIB's words, with times from the singing) | heard (written from the singing) | unclear (the singing can't be made out)
    state: str
    message: str
    record_id: int | None = None
    raw: str = ""  # the lyrics as found, in their own script
    before: list[tuple[float, str]] = field(default_factory=list)  # lines timed to the source file
    lines: list[tuple[float, str]] = field(default_factory=list)  # lines timed to the finished file
    cuts: list[tuple[float, float, str]] = field(default_factory=list)  # in the source file's time
    agree: int = 0
    usable: int = 0
    words: list[Any] = field(default_factory=list)  # for each line: when each of its words is sung, or None
    writer: str = ""  # see indexer.py
    song: Path | None = None  # the trimmed copy, or None if the source needs no cutting


def prepare(source: Path, target: Path, title: str, artist: str = "", movie: str = "", language: str = "", model: Any = None, cut: bool = True) -> Prepared:
    """Find lyrics for `source`, check them, and write a trimmed copy to `target` if parts don't belong.

    Without `cut` the song stays whole, and its lyrics are timed to it as it is.

    Raises lyrics.LyricsUnavailable if LRCLIB can't be asked now, so the caller can try later.
    """
    from faster_whisper import decode_audio

    length = float(mutagen.File(str(source)).info.length)
    records = lyrics.shortlist(lyrics.search(title, artist, movie), title, artist, movie, length)
    timed = [(r, lyrics.parse_lrc(r["syncedLyrics"]), float(r.get("duration") or 0)) for r in records if r.get("syncedLyrics")]
    timed = [t for t in timed if t[1]]
    if not timed:
        return Prepared("none", "No timed lyrics found")
    if model is None:
        import voice

        model = voice.get_model()
    audio = decode_audio(str(source))
    record, found, words = align.check_song(
        audio, language, length, timed, model, lambda r: not has_indic(r["syncedLyrics"])
    )
    if record is None or found is None:
        return Prepared("none", "The lyrics found belong to another song")

    own = next(lines for r, lines, _ in timed if r is record)
    placed = [(at, english_letters(text, language)) for at, text in align.place(own, found, length, words)]
    cuts = [c for c in trim.plan(source, found, own, length) if c.automatic] if cut else []
    if cuts:  # the edges moved to quiet spots, so listen once more to exactly what would be removed
        found.extra = [(c.start, c.end, c.where) for c in cuts]
        align.keep_singing(audio, found.language, model, own, found)
        cuts = [c for c in cuts if (c.start, c.end, c.where) in found.extra]
    done = Prepared("fits", "Lyrics fit", record["id"], record["syncedLyrics"], placed, placed, agree=found.agree, usable=found.usable)
    notes = []
    if cuts:
        exact = trim.make_copy(source, target, [(c.start, c.end) for c in cuts])
        done.song = Path(target)
        done.cuts = [(a, b, c.where) for (a, b), c in zip(exact, cuts)]
        moved = [(trim.after_cuts(at, exact), text) for at, text in placed]
        done.lines = [(round(at, 2), text) for at, text in moved if at is not None]
        done.state = "trimmed"
        notes += [f"{b - a:.0f} s cut {WHERE[where]}" for a, b, where in done.cuts]
    if found.missing:
        done.state = "partial"
        notes.append("part of the full song is not in this MP3")
    if notes:
        done.message = ". ".join(n[0].upper() + n[1:] for n in notes)
    return done
