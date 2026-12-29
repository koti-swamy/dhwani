"""Give lyrics that have no times the times of the singing.

LRCLIB often has a song's lyrics without times. People wrote them, so their words are better than anything
heard from the singing. The words that Indic-Transcribe heard show whether the lyrics belong to the song, and when
each line is sung. All times are in seconds of the MP3.
"""
from __future__ import annotations

import re
from typing import Any

from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

from letters import english_letters
from sounds import sound_key

SAME_SONG = 0.25  # share of short sound sequences in common: 0.40 and more for the right lyrics in tests, up to 0.15 for others
FEW = 100  # sounds; so few can agree by chance
HEARD = 0.5  # of a line's sounds must be heard to trust its time
APART = 1.5  # seconds; sounds further from the rest of their line belong to another one
SOUND_SECONDS = 0.07
LINE_SECONDS = (0.8, 12.0)  # a line between two that were heard takes this long, or it isn't sung here
AGAIN = 10.0  # seconds of singing after a line that the lyrics don't have: often a chorus written only once
SAME_LINE = 70  # of 100
TWICE = 2.0  # seconds; a line isn't sung again this soon

Line = tuple[float, str]
Heard = tuple[float, float, str, float]


def split(text: str, language: str = "") -> list[str]:
    """The lines of lyrics, in English letters, without headings such as [Chorus]."""
    rows = [re.sub(r"[\[(]\s*(?:chorus|verse|bridge|intro|outro|hook|pre-chorus|music|instrumental)[^\])]*[\])]:?", "", row, flags=re.I).strip()
            for row in (text or "").splitlines()]
    return [english_letters(row, language) for row in rows if sound_key(english_letters(row, language))]


def alike(lines: list[str], words: list[Heard]) -> float:
    """How much of the shorter one is also in the other one, 0 to 1."""
    size = 5
    ours, theirs = (
        {key[i : i + size] for i in range(len(key) - size + 1)}
        for key in (sound_key(english_letters(" ".join(w[2] for w in words))), sound_key(" ".join(lines)))
    )
    if min(len(ours), len(theirs)) < FEW:
        return 0.0
    return len(ours & theirs) / min(len(ours), len(theirs))


def _spans(lines: list[str], words: list[Heard]) -> list[tuple[float, float] | None]:
    """From when to when each line is sung, or None where too little of it was heard."""
    heard, when = "", []
    for word in words:
        key = sound_key(english_letters(word[2]))
        heard += key
        when += [word[0] + (word[1] - word[0]) * i / len(key) for i in range(len(key))]
    keys = [sound_key(line) for line in lines]
    owner = [(n, i) for n, key in enumerate(keys) for i in range(len(key))]
    found: list[list[tuple[int, float]]] = [[] for _ in lines]
    for block in Levenshtein.opcodes("".join(keys), heard).as_matching_blocks():
        for i in range(block.size):
            n, place = owner[block.a + i]
            found[n].append((place, when[block.b + i]))
    spans: list[tuple[float, float] | None] = []
    for key, sounds in zip(keys, found):
        groups: list[list[tuple[int, float]]] = []
        for sound in sounds:
            if groups and sound[1] - groups[-1][-1][1] <= APART:
                groups[-1].append(sound)
            else:
                groups.append([sound])
        best = max(groups, key=len, default=[])
        spans.append((max(0.0, best[0][1] - SOUND_SECONDS * best[0][0]), best[-1][1]) if len(best) >= HEARD * len(key) else None)
    return spans


def _between(lines: list[str], spans: list[tuple[float, float] | None]) -> list[Line]:
    """All lines in order. One that wasn't heard goes between its neighbours if there is time for it, and is left out if not."""
    starts = [span and span[0] for span in spans]
    out: list[Line] = []
    n = 0
    while n < len(lines):
        if starts[n] is not None:
            at = starts[n] if not out or starts[n] > out[-1][0] else out[-1][0] + 0.01
            out.append((round(at, 2), lines[n]))
            n += 1
            continue
        end = next((i for i in range(n, len(lines)) if starts[i] is not None), len(lines))
        if out and end < len(lines):
            each = (starts[end] - out[-1][0]) / (end - n + 1)
            free = (starts[end] - spans[n - 1][1]) / (end - n) if spans[n - 1] else each  # the line before may last until the next one
            if LINE_SECONDS[0] <= min(each, free) and each <= LINE_SECONDS[1]:
                first = out[-1][0]
                out += [(round(first + each * (i - n + 1), 2), lines[i]) for i in range(n, end)]
        n = end
    return out


def _sung_again(lines: list[str], placed: list[Line], heard: list[Line]) -> list[Line]:
    """Fill long parts without lyrics with the lines `heard` there, spelled like the lyrics if they have such a line."""
    keys = [(sound_key(line), line) for line in dict.fromkeys(lines)]
    out = list(placed)
    for n, (at, text) in enumerate([(-1.0, ""), *placed]):
        end = placed[n][0] if n < len(placed) else float("inf")
        after = at + max(3.0, 0.12 * len(text)) if n else -1.0
        missing = [line for line in heard if after < line[0] < end - 1.0]
        if not missing:
            continue
        if missing[-1][0] - after < AGAIN:  # short, so only lines the lyrics have and that are nowhere yet
            for when, words in missing:
                score, line = max((fuzz.ratio(sound_key(words), k), t) for k, t in keys)
                if score >= SAME_LINE and line not in {text for _, text in out}:
                    out.append((when, line))
            continue
        for when, words in missing:
            key = sound_key(words)
            score, line = max((fuzz.ratio(key, k), t) for k, t in keys)
            if score >= SAME_LINE and n < len(placed) and line == placed[n][1] and end - when < TWICE:
                continue  # the next line itself: its start was heard a little earlier
            out.append((when, line if score >= SAME_LINE else words))
    return sorted(out)


def fit(records: list[dict[str, Any]], words: list[Heard], heard: list[Line], language: str = "") -> tuple[dict[str, Any], list[Line]] | None:
    """The LRCLIB record without times that belongs to this song, and its lines with times. None if there is none.

    `words` is what was heard, and `heard` the lines made of it."""
    found = [(alike(lines, words), n, r, lines) for n, r in enumerate(records) if (lines := split(r.get("plainLyrics") or "", language))]
    if not found:
        return None
    score, _, record, lines = max(found, key=lambda f: (f[0], -f[1]))
    if score < SAME_SONG:
        return None
    spans = _spans(lines, words)
    if sum(s is not None for s in spans) < max(4, 0.4 * len(lines)):
        return None  # another version of the song, or heard too badly to place its lines
    return record, _sung_again(lines, _between(lines, spans), heard)
