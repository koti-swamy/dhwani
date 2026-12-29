"""Write a song's lyrics from its singing, for songs that LRCLIB has no lyrics for.

Uses the full Whisper model, which hears singing much better than the faster one used for
voice commands. Mistakes are normal, so nothing is ever cut from a song because of it.

Over music without singing Whisper makes words up, and is just as sure of them as of real ones.
What gives them away is that it repeats itself, so repetitive parts are thrown out.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import settings  # noqa: F401  (reads .env first)
import align
import voice
from letters import english_letters
from sounds import sound_key

MODEL = os.environ.get("WHISPER_LYRICS_MODEL", "large-v3")
PAUSE = 0.7  # seconds of silence that end a line
LINE_LETTERS = 44
LINE_SECONDS = 9.0
MIN_LINES = 6
MIN_DIFFERENT = 20  # words
MIN_SURE = 0.6  # average certainty of the words
MAX_REPEATS = 4.0  # compression ratio: singing gave up to 3.2 in tests, made-up words 8.6 and more
GAP = 6.0  # seconds without words that are worth a second listen
JOIN_SECONDS = 2.0  # a word alone may be this far from the line it belongs to
STUCK_WORDS = 5  # the same word this often in a row
STUCK = 3  # the same line more often than this in a row is Whisper repeating itself

Heard = tuple[float, float, str, float]  # from, to, word, how sure


def listen(audio: Any, language: str | None, model: Any) -> list[Heard]:
    segments, _ = model.transcribe(
        audio, language=language, beam_size=1, temperature=0.0, word_timestamps=True, condition_on_previous_text=False
    )
    return [
        (float(w.start), float(w.end), w.word.strip(), float(w.probability))
        for s in align._politely(segments) if s.compression_ratio <= MAX_REPEATS for w in s.words or [] if w.word.strip()
    ]


def fill_gaps(audio: Any, language: str | None, model: Any, words: list[Heard]) -> list[Heard]:
    """Listen again where nothing was heard: starting at another moment, Whisper often hears what it skipped."""
    ends = [0.0, *(w[1] for w in words)]
    starts = [*(w[0] for w in words), len(audio) / 16000]
    more: list[Heard] = []
    for a, b in zip(ends, starts):
        if b - a >= GAP:
            part = listen(audio[int(a * 16000) : int(b * 16000)], language, model)
            if certainty(part) >= MIN_SURE:
                more += [(a + w[0], a + w[1], *w[2:]) for w in part]
    return sorted(words + more)


def certainty(words: list[Heard]) -> float:
    """Average certainty; long words count for more, because short ones are easy guesses."""
    letters = sum(len(w[2]) for w in words)
    return sum(w[3] * len(w[2]) for w in words) / letters if letters else 0.0


def tidy(words: list[Heard]) -> list[Heard]:
    """Shorten a word that is written again and again: a model that is stuck does that. Singers rarely do it so often."""
    out: list[Heard] = []
    at = 0
    while at < len(words):
        key, end = sound_key(words[at][2]), at + 1
        while end < len(words) and key and sound_key(words[end][2]) == key and words[end][0] - words[end - 1][1] < PAUSE:
            end += 1
        out += words[at : at + 2] if end - at >= STUCK_WORDS else words[at:end]
        at = end
    return out


def _letters(line: list[Heard]) -> int:
    return sum(len(w[2]) + 1 for w in line) - 1


def _cut(line: list[Heard]) -> list[list[Heard]]:
    """Split a line that is too long: at a short pause or the end of a sentence, and not far from its middle."""
    if len(line) < 2 or _letters(line) <= LINE_LETTERS and line[-1][1] - line[0][0] <= LINE_SECONDS:
        return [line]

    def good(at: int) -> float:
        before, after = line[at - 1], line[at]
        starts = after[2][:1].isascii() and after[2][:1].isupper() and not after[2].startswith("I")
        apart = abs(_letters(line[:at]) - _letters(line[at:])) / _letters(line)
        return max(0.0, after[0] - before[1]) + 0.5 * (before[2][-1:] in ".?!,") + 0.5 * starts - apart

    at = max(range(1, len(line)), key=good)
    return _cut(line[:at]) + _cut(line[at:])


def _joined(groups: list[list[Heard]]) -> list[list[Heard]]:
    """Put a line of one word on the nearer of the lines beside it, if it fits there."""
    groups = [list(g) for g in groups]
    at = 0
    while at < len(groups):
        near = []
        for other in (at - 1, at + 1):
            if len(groups[at]) == 1 and 0 <= other < len(groups):
                first, second = groups[min(at, other)], groups[max(at, other)]
                both, gap = first + second, second[0][0] - first[-1][1]
                if gap <= JOIN_SECONDS and _letters(both) <= LINE_LETTERS and both[-1][1] - both[0][0] <= LINE_SECONDS + JOIN_SECONDS:
                    near.append((gap, min(at, other), both))
        if near:
            _, first_at, both = min(near)
            groups[first_at : first_at + 2] = [both]
            at = first_at
        else:
            at += 1
    return groups


def to_lines(words: list[Heard], language: str = "") -> list[tuple[float, str]]:
    """Words joined into lines at pauses, in English letters."""
    groups: list[list[Heard]] = []
    for w in words:
        if groups and w[0] - groups[-1][-1][1] < PAUSE:
            groups[-1].append(w)
        else:
            groups.append([w])
    lines: list[tuple[float, str]] = []
    keys: list[str] = []
    for group in _joined([line for group in groups for line in _cut(group)]):
        text = english_letters(" ".join(w[2] for w in group).replace("\ufffd", ""), language)  # Whisper may cut a letter in half
        key = sound_key(text)
        if not key or keys[-STUCK:] == [key] * STUCK:
            continue
        keys.append(key)
        lines.append((round(group[0][0], 2), text[:1].upper() + text[1:]))
    return lines


@voice.one_at_a_time
def write(source: Path, language: str = "", model: Any = None) -> list[tuple[float, str]]:
    """Lyric lines timed to `source`, or none if the singing couldn't be made out."""
    from faster_whisper import decode_audio

    audio = decode_audio(str(source))
    own = model is None
    if own:
        model = voice.lyrics_model(MODEL)
    try:
        labelled = align.LANGUAGES.get(language.strip().lower())
        spoken = labelled
        words = listen(audio, labelled, model) if labelled else []
        if certainty(words) < MIN_SURE:  # the label may be wrong or missing
            for code in [c for c in align.likely_languages(audio, model) if c != labelled][:1]:
                other = listen(audio, code, model)
                if certainty(other) > certainty(words):
                    words, spoken = other, code
        if words:  # none at all: an instrumental
            words = fill_gaps(audio, spoken, model, words)
    finally:
        if own:
            del model
            voice.forget_model(MODEL)  # a small graphics card has no room to keep it
    lines = to_lines(words, language)
    different = len({sound_key(w[2]) for w in words} - {""})
    return lines if certainty(words) >= MIN_SURE and different >= MIN_DIFFERENT and len(lines) >= MIN_LINES else []
