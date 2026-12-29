"""Find out when each word of a timed lyric line is sung, so its letters can light up with the singing.

Whisper hears words with times but often spells them differently, or misses some. The words it
heard around a line are compared with that line by sound; a word it missed is timed from its
neighbours. The lyrics themselves and the times of the lines are never changed.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from rapidfuzz import fuzz
from rapidfuzz.distance import Indel

import align
from align import Word
from sounds import sound_key

EARLY = 0.8  # seconds before its line a word may be heard
LATE = 0.5  # seconds after the next line has started
SHOWN_EARLY = 0.15  # the app moves on to a line this much before its time (see lineAt in lyrics.ts)
MIN_SAME = 0.5  # of a word's sounds must be heard to trust its time
MIN_HEARD = 0.5  # of a line's sounds must be in trusted words, or the line gets no word times
APART = 0.6  # seconds; sounds further from the rest of their word belong to another one
LETTER_SECONDS = 0.09  # for words that nothing around them gives a time for
MIN_LINES = 0.5  # with fewer of the lines heard, the song may be in another language than its label says
WINDOW = 28.0  # seconds Whisper hears at once, and a little less
LAST_LINE = 10.0  # seconds the last line may take

Times = list[tuple[float, float]]


def _heard_at(key: str, near: list[Word]) -> dict[int, tuple[float, float]]:
    """For each sound of `key` that was heard: from when to when."""
    text, times = "", []
    for start, end, word in near:
        sounds = sound_key(word)
        step = (end - start) / max(1, len(sounds))
        text += sounds
        times += [(start + step * i, start + step * (i + 1)) for i in range(len(sounds))]
    if not text:
        return {}
    begin, stop = 0, len(text)
    if len(text) > len(key):  # words of the lines around it are in there too
        best = fuzz.partial_ratio_alignment(key, text)
        begin, stop = max(0, best.dest_start - 2), min(len(text), best.dest_end + 2)
    return {
        block.a + i: times[begin + block.b + i]
        for block in Indel.opcodes(key, text[begin:stop]).as_matching_blocks()
        for i in range(block.size)
    }


def _together(sounds: Times) -> Times:
    """The most sounds of a word that were heard without a long gap in between."""
    groups: list[Times] = []
    for sound in sounds:
        if groups and sound[0] - groups[-1][-1][1] <= APART:
            groups[-1].append(sound)
        else:
            groups.append([sound])
    return max(groups, key=len, default=[])


def _line(at: float, limit: float, text: str, near: list[Word]) -> Times | None:
    words = text.split()
    keys = [sound_key(w) for w in words]
    size = sum(map(len, keys))
    if not size:
        return None
    heard = _heard_at("".join(keys), near)
    times: list[tuple[float, float] | None] = []
    trusted = first = 0
    for key in keys:
        same = _together([heard[i] for i in range(first, first + len(key)) if i in heard])
        first += len(key)
        known = bool(key) and len(same) >= MIN_SAME * len(key)
        trusted += len(key) if known else 0
        start = min(limit, max(at, same[0][0])) if known else 0.0
        times.append((start, min(limit, max(start, same[-1][1]))) if known else None)
    if trusted < MIN_HEARD * size:
        return None

    i = 0
    while i < len(times):
        if times[i]:
            i += 1
            continue
        j = next((n for n in range(i, len(times)) if times[n]), len(times))
        sizes = [len(w) for w in words[i:j]]
        after = times[i - 1][1] if i else at
        before = times[j][0] if j < len(times) else min(limit, after + LETTER_SECONDS * sum(sizes))
        if i == 0:  # sung right before the first word heard, not from the start of a long pause
            after = max(after, before - 2 * LETTER_SECONDS * sum(sizes))
        for n in range(i, j):
            step = max(0.0, before - after) * sizes[n - i] / sum(sizes)
            start = after + max(0.0, before - after) * sum(sizes[: n - i]) / sum(sizes)
            times[n] = (start, start + step)
        i = j
    done: Times = []
    for n, (start, end) in enumerate(times):
        follows = times[n + 1][0] if n + 1 < len(times) else limit
        start = max(start, done[-1][1] if done else at)
        done.append((round(start, 2), round(max(start, min(end, follows)), 2)))
    return done


def time_words(lines: list[tuple[float, str]], heard: list[Word]) -> list[Times | None]:
    """[(from, to)] for each word of each line, split at spaces. None for a line that wasn't heard well enough."""
    result: list[Times | None] = []
    for n, (at, text) in enumerate(lines):
        after = next((when for when, _ in lines[n + 1 :] if when > at), at + LAST_LINE)
        near = [w for w in heard if w[1] > at - EARLY and w[0] < after + LATE]
        result.append(_line(at, max(at, after - SHOWN_EARLY), text, near))
    return result


def _missed(lines: list[tuple[float, str]], times: list[Times | None], length: float) -> list[tuple[float, float]]:
    """Parts of the song, at most a Whisper window long, with lines that got no word times."""
    parts: list[tuple[float, float]] = []
    joins = False
    for n, (at, text) in enumerate(lines):
        if times[n] or not sound_key(text) or at >= length:
            joins = False
            continue
        after = next((when for when, _ in lines[n + 1 :] if when > at), at + LAST_LINE)
        start, end = max(0.0, at - EARLY), min(length, after + LATE, at + WINDOW)
        if joins and end - parts[-1][0] <= WINDOW:
            parts[-1] = (parts[-1][0], end)
        else:
            parts.append((start, end))
        joins = True
    return parts


def _fill(audio: Any, language: str | None, model: Any, lines: list[tuple[float, str]], times: list[Times | None]) -> None:
    """Listen once more to the lines that were missed: starting at another moment, Whisper often hears what it skipped."""
    for start, end in _missed(lines, times, len(audio) / 16000):
        words = align.listen(audio[int(start * 16000) : int(end * 16000)], language, model)
        again = time_words(lines, [(start + a, start + b, word) for a, b, word in words])
        times[:] = [old or new for old, new in zip(times, again)]


def listen(source: Path, lines: list[tuple[float, str]], language: str = "") -> list[Times | None]:
    """Word times for the `lines` of a song, heard from its MP3."""
    from faster_whisper import decode_audio

    import voice

    model = voice.get_model()
    audio = decode_audio(str(source))
    labelled = align.LANGUAGES.get(language.strip().lower())
    best = time_words(lines, align.listen(audio, labelled, model))
    if sum(map(bool, best)) < MIN_LINES * sum(bool(sound_key(text)) for _, text in lines):
        for code in [c for c in align.likely_languages(audio, model) if c != labelled][:1]:
            other = time_words(lines, align.listen(audio, code, model))
            if sum(map(bool, other)) > sum(map(bool, best)):
                best, labelled = other, code
    _fill(audio, labelled, model, lines, best)
    return best
