"""Find where a line is sung again by its sound alone, for parts in which nobody can make out the words.

Whisper's encoder turns the voices into numbers that describe the sounds. Where a line is sung again, they are nearly the
same, even when the words are misheard. All times are in seconds.
"""
from __future__ import annotations

from typing import Any

import numpy as np
from rapidfuzz import fuzz

from sounds import sound_key

FPS = 25  # of the sounds that are kept
SIZE = 96  # numbers for each of them; Whisper gives 1280
RATE = 16000
PIECE, AROUND = 20, 5  # seconds listened to at once, and before and after them, up to Whisper's 30
LIKE = 0.26  # 0 is the same sound: how different a repeat may be,
LOOSE, VOTES, AGREE = 0.48, 3, 0.4  # or so much if this many places of the line find it at the same moment, in seconds
SHORTEST, LONGEST = 1.2, 6.0  # seconds of a line that are looked for
LEAST_SOUNDS = 12  # in a line; shorter ones are found by chance
SAME_WORDS = 85  # of 100; a shorter form of a line agrees with it too
SOUND_SECONDS = 0.09
APART = 0.8  # seconds between two places
OVERLAP = 0.4  # seconds that a repeat may reach into the lines around it

Line = tuple[float, str]


def listen(voices: Any, whisper: Any) -> np.ndarray:
    """The sounds of a song's voices, FPS a second, as rows of SIZE numbers. `whisper` is a faster-whisper model."""
    from ctranslate2 import DataType, StorageView
    from faster_whisper.audio import pad_or_trim

    out = []
    for at in range(0, len(voices), PIECE * RATE):
        begin = max(0, at - AROUND * RATE)
        heard = whisper.feature_extractor(voices[begin : at + (PIECE + AROUND) * RATE])
        heard = np.ascontiguousarray(pad_or_trim(heard, 3000)[None], dtype=np.float32)
        rows = np.array(whisper.model.encode(StorageView.from_array(heard), to_cpu=True).to(DataType.float32))[0]
        first = (at - begin) // 320  # Whisper has 50 a second
        out.append(rows[first : first + min(PIECE * RATE, len(voices) - at) // 320])
    return shrink(np.concatenate(out))


def shrink(rows: np.ndarray) -> np.ndarray:
    """Every two rows as one, and in each the SIZE directions in which this song's sounds differ most."""
    rows = rows[: len(rows) // 2 * 2].reshape(-1, 2, rows.shape[1]).mean(1)
    rows = rows - rows.mean(0)
    rows /= rows.std(0) + 1e-6
    _, ways = np.linalg.eigh(rows.T @ rows / len(rows))
    rows = rows @ ways[:, -SIZE:]
    return (rows / (np.linalg.norm(rows, axis=1, keepdims=True) + 1e-6)).astype(np.float16)


def _again(part: np.ndarray, rows: np.ndarray, most: float) -> list[tuple[float, float, float]]:
    """Where `part` comes again in `rows`, sung up to twice as fast or slow: (from, to, how different), the likest first."""
    if len(rows) < 3 or not len(part):  # a line may be placed after the sound's end
        return []
    cost = 1 - part @ rows.T
    here = np.arange(len(rows))

    def later(x: np.ndarray, by: int, fill: float) -> np.ndarray:
        return np.concatenate([np.full(by, fill, x.dtype), x[:-by]])

    before: tuple[np.ndarray, np.ndarray] | None = None
    now = (cost[0], here)
    for n in range(1, len(part)):
        ways = [(later(now[0], by, 1e9), later(now[1], by, 0)) for by in (1, 2)]
        if before:
            ways.append((later(before[0], 1, 1e9) + cost[n - 1], later(before[1], 1, 0)))
        sums = np.stack([x[0] for x in ways])
        best = sums.argmin(0)
        before, now = now, (sums[best, here] + cost[n], np.stack([x[1] for x in ways])[best, here])
    different = now[0] / len(part)
    out: list[tuple[float, float, float]] = []
    for end in np.argsort(different):
        if different[end] > most:
            break
        begin = now[1][end] / FPS
        if all(abs(begin - x[0]) >= APART for x in out):
            out.append((float(begin), (int(end) + 1) / FPS, float(different[end])))
    return out


def find(lines: list[Line], ends: list[float], known: list[int], rows: np.ndarray) -> list[Line]:
    """Lines that are sung again where `lines` has nothing. `ends` says when each line ends, and `known` which of them
    were heard at their place, so that their sound can be trusted."""
    rows = rows.astype(np.float32)
    keys = [sound_key(text) for _, text in lines]
    # Slowly sung lines last as long as their words; what nobody heard is taken to be as long as usual
    usual = [end if n in known else min(end, at + SOUND_SECONDS * len(key) + 0.5) for n, ((at, _), key, end) in enumerate(zip(lines, keys, ends))]
    places: dict[int, list[tuple[float, float, float]]] = {}
    for n, (at, _) in enumerate(lines):
        end = min(ends[n], at + LONGEST)
        if end - at >= SHORTEST and len(keys[n]) >= LEAST_SOUNDS:
            places[n] = _again(rows[int(at * FPS) : int(end * FPS)], rows, max(LIKE, LOOSE))
    trusted = set(known)  # and lines that nobody could make out, but that sound like a known one with the same words
    trusted |= {n for n, found in places.items() for begin, _, different in found if different <= LIKE
                for m in known if m != n and keys[m] == keys[n] and abs(lines[m][0] - begin) <= AGREE}
    free = [(begin, stop, different, n) for n, found in places.items() if n in trusted for begin, stop, different in found
            if all(min(stop, b) - max(begin, a) <= OVERLAP for (a, _), b in zip(lines, usual)) and all(abs(begin - a) >= APART for a, _ in lines)]
    found: list[tuple[float, float, float, str]] = []
    for begin, stop, different, n in free:
        votes = {m for other, _, _, m in free if abs(other - begin) <= AGREE and fuzz.partial_ratio(keys[m], keys[n]) >= SAME_WORDS}
        if different <= LIKE or len(votes) >= VOTES:
            found.append((begin, stop, different, lines[n][1]))
    # Of places that overlap, those that are longer and more alike
    found.sort(key=lambda x: x[1])
    best: list[tuple[float, int, bool]] = []  # up to each: how good, the one before it, whether it is used
    for n, (begin, stop, different, _) in enumerate(found):
        last = next((m for m in range(n - 1, -1, -1) if found[m][1] <= begin + OVERLAP and found[m][0] + APART <= begin), -1)
        worth = (max(LIKE, LOOSE) + 0.05 - different) * (stop - begin) + (best[last][0] if last >= 0 else 0.0)
        best.append((worth, last, True) if n == 0 or worth > best[n - 1][0] else (best[n - 1][0], n - 1, False))
    out, n = [], len(found) - 1
    while n >= 0:
        _, last, used = best[n]
        if used:
            out.append((round(found[n][0], 2), found[n][3]))
        n = last
    return out[::-1]
