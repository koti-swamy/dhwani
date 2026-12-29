"""Place LRCLIB's timed lyrics in an MP3 that is another version of the song: longer, shorter, or a little faster.

LRCLIB's spacing is right inside each part of the song; only the breaks between the parts differ. So the parts are looked for
in which the singing and the lyrics are the same number of seconds apart, and every line keeps LRCLIB's distance to the lines
of its part, also one that nobody could make out. All times are in seconds.
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Callable

from rapidfuzz import fuzz

import align
from sounds import sound_key

STEADY = 1.0  # seconds the distance may change from one line to the next inside a part,
DRIFT = 0.04  # and per second between them, for versions that are a little faster or slower,
MOST_DRIFT = 2.5  # but never more than this
DRIFT_COST = 0.15  # per second of change, so that of two repeats of a line the one in step is chosen
FEW = 3  # lines that prove a part,
CLEAR = 78  # or two, if both were heard this well
AROUND = 2  # heard lines on either side that a line's distance is averaged with
SOUND_SECONDS = 0.09
SHORTEST = 0.8  # seconds between two lines at a break
SHOWN = 0.2  # lines' worth of proof for showing a line that wasn't heard, rather than leaving it out
OTHER_HEARD = 0.45  # what was heard is less like a line than this, 0 to 1: other words are sung there,
OTHER_SOUNDS = 0.5  # if there are at least this many sounds for each of the line's
UNHEARD = 0.35  # so much of any line is heard by chance
MOVED = 0.3  # seconds
BREAK = 1.0  # seconds; shorter ones would only flicker
SILENT = 3  # lines in a row without a voice: the lyrics go on, but the MP3 doesn't

Line = tuple[float, str]
Spot = tuple[int, float, float, float]  # line, its time in the lyrics, its time in the MP3, how well it was heard


@dataclass
class Placed:
    lines: list[tuple[float, int]]  # when each line is sung, and which one it is; lines that aren't in the MP3 are missing
    heard: int = 0  # lines that were heard where they are placed
    parts: int = 0


def _path(spots: list[Spot]) -> list[list[Spot]]:
    """The likeliest way through all places where lines were heard, cut into parts of the song."""
    best: list[float] = []
    back: list[tuple[int, bool]] = []
    for i, (line, at, when, score) in enumerate(spots):
        worth = 0.5 + (score - align.MIN_SCORE) / (100 - align.MIN_SCORE)
        top, prev, jumped = worth, -1, True
        for j in range(i):
            line2, at2, when2, _ = spots[j]
            if line2 >= line or when2 >= when:
                continue
            change = (when - at) - (when2 - at2)
            jump = abs(change) > min(MOST_DRIFT, STEADY + DRIFT * (at - at2))
            cost = (align.CHANGE_COST if change > 0 else align.SKIP_COST) if jump else DRIFT_COST * abs(change)
            if best[j] + worth - cost > top:
                top, prev, jumped = best[j] + worth - cost, j, jump
        best.append(top)
        back.append((prev, jumped))
    parts: list[list[Spot]] = []
    i = max(range(len(spots)), key=lambda n: best[n], default=-1)
    new = True
    while i >= 0:
        if new:
            parts.append([])
        parts[-1].append(spots[i])
        i, new = back[i]
    return [part[::-1] for part in reversed(parts)]


def _proven(part: list[Spot]) -> bool:
    return len(part) >= FEW or len(part) == 2 and min(spot[3] for spot in part) >= CLEAR


def _joined(parts: list[list[Spot]]) -> list[list[Spot]]:
    out: list[list[Spot]] = []
    for part in filter(_proven, parts):
        if out:
            a, b = out[-1][-1], part[0]
            if abs((b[2] - b[1]) - (a[2] - a[1])) <= min(MOST_DRIFT, STEADY + DRIFT * (b[1] - a[1])):
                out[-1] = out[-1] + part
                continue
        out.append(part)
    return out


def _shift(part: list[Spot], at: float) -> float:
    """How many seconds later than in the lyrics something at `at` is sung, going by the lines heard around it."""
    shifts = [median(s[2] - s[1] for s in part[max(0, n - AROUND) : n + AROUND + 1]) for n in range(len(part))]
    if at <= part[0][1]:
        return shifts[0]
    for (a, first), (b, second) in zip(zip(part, shifts), zip(part[1:], shifts[1:])):
        if at <= b[1]:
            return first + (second - first) * (at - a[1]) / max(0.01, b[1] - a[1])
    return shifts[-1]


def _found(text: str, at: float, words: list[tuple]) -> tuple[float, float]:
    """How much what was heard at a time is like a line, 0 to 1, and how many sounds were heard for each of the line's."""
    key = sound_key(text)
    end = at + SOUND_SECONDS * len(key)
    near = "".join(sound_key(w[2]) for w in words if at - 1.0 <= w[0] <= end + 1.0)
    inside = sum(len(sound_key(w[2])) for w in words if at - 0.5 <= w[0] <= end + 0.5)
    return (fuzz.ratio(key, near) / 100 if near else 0.0), inside / max(1, len(key))


def place(lines: list[Line], words: list[align.Word], length: float, voice: list[tuple[float, float]] | None = None) -> Placed:
    """When each of the timed `lines` is sung in an MP3 of `length` seconds in which `words` were heard.

    `voice` says from when to when somebody sings, also where no words could be made out."""
    keys = [sound_key(text) for _, text in lines]
    words = [w[:3] for w in words]
    parts = _joined(_path(sorted(align._positions(lines, words), key=lambda s: (s[0], s[2]))))
    if not parts:
        return Placed([])
    text, when = "", []
    for start, end, word in words:
        key = sound_key(word)
        text += key
        when += [start + (end - start) * i / len(key) for i in range(len(key))]
    sung = voice if voice is not None else [(a - 1.0, b + 1.0) for a, b, _ in words]

    def heard(n: int, at: float) -> float:
        """How much of a line was heard at a time, 0 to 1. Half of it is what chance gives."""
        near = "".join(ch for ch, t in zip(text, when) if at - 1.0 <= t <= at + 1.0 + SOUND_SECONDS * len(keys[n]))
        return max(0.0, fuzz.ratio(keys[n], near) / 50 - 1) if keys[n] and near else 0.0

    def has_voice(at: float, n: int) -> bool:
        return any(a < at + max(1.5, SOUND_SECONDS * len(keys[n])) and b > at - 0.3 for a, b in sung)

    def unknown(at: float, n: int) -> float:
        """1 if somebody sings there and no words were made out; -1 if other words were heard."""
        like, sounds = _found(lines[n][1], at, words)
        return 0.0 if not has_voice(at, n) else -1.0 if sounds >= OTHER_SOUNDS and like < OTHER_HEARD else 1.0

    out: list[tuple[float, int]] = []
    for n, part in enumerate(parts):
        out += [(lines[i][0] + _shift(part, lines[i][0]), i) for i in range(part[0][0], part[-1][0] + 1)]
        if n + 1 == len(parts):
            break
        # The lines between two parts belong to either of them, or to something that this MP3 leaves out
        after = parts[n + 1]
        between = range(part[-1][0] + 1, after[0][0])
        early = [lines[i][0] + _shift(part, lines[i][0]) for i in between]
        late = [lines[i][0] + _shift(after, lines[i][0]) for i in between]
        end, begin = out[-1][0] + SHORTEST, after[0][1] + _shift(after, after[0][1]) - SHORTEST
        gain_early = [heard(i, t) + SHOWN * unknown(t, i) if t <= begin else None for i, t in zip(between, early)]
        gain_late = [heard(i, t) + SHOWN * unknown(t, i) if t >= end else None for i, t in zip(between, late)]
        best, choice = -1.0, (0, len(between))
        total = 0.0
        for j in range(len(between) + 1):
            if j:
                if gain_early[j - 1] is None:
                    break
                total += gain_early[j - 1]
            rest = 0.0
            for m in range(len(between), j - 1, -1):
                if m < len(between):
                    if gain_late[m] is None or j and late[m] < early[j - 1] + SHORTEST:
                        break
                    rest += gain_late[m]
                if total + rest > best + 1e-9:
                    best, choice = total + rest, (j, m)
        out += [(early[i], between[i]) for i in range(choice[0])] + [(late[i], between[i]) for i in range(choice[1], len(between))]

    def beyond(order: range, part: list[Spot]) -> list[tuple[float, int]]:
        """Lines before the first or after the last part, until nobody sings any more."""
        found: list[tuple[float, int]] = []
        quiet = 0
        for i in order:
            at = lines[i][0] + _shift(part, lines[i][0])
            if not 0 <= at < length - 0.5:
                break
            quiet = 0 if not keys[i] or has_voice(at, i) else quiet + 1
            found.append((at, i))
            if quiet == SILENT:
                return found[:-SILENT]
        return found

    out = beyond(range(parts[0][0][0] - 1, -1, -1), parts[0])[::-1] + out + beyond(range(parts[-1][-1][0] + 1, len(lines)), parts[-1])
    return Placed([(round(at, 2), n) for at, n in out], sum(len(p) for p in parts), len(parts))


GAP = 2.5  # seconds without lyrics that are worth filling, or without words between two sung parts
REACH = 0.3  # seconds a missing word may reach into the lines around it: where those begin and end isn't known exactly
WRITTEN_SURE = 0.65  # how clearly the words of a written part were placed in time
WRITTEN_SECONDS = 5.0  # of a line that are judged as sung or spoken
WRITTEN_WORDS = 4  # different words in it
LONGEST = 12.0  # seconds that one line lasts
EARLY = 0.3  # seconds; words this little before a line belong to it
SAME_LINE = 65  # of 100; how much heard words must sound like one of LRCLIB's lines to be shown as that line
SHORT_LINE, SAME_SHORT = 16, 75  # shorter lines, in sounds, are alike by chance more often, so they need more
OWN_WORDS = 60  # of 100; how much they must sound like the line's own text, when it is known by how it was misheard before
NEXT_LINE = 60  # and like the line beside it to be that line, heard a moment early or late


def _known(placed: list[Line], ends: list[float], words: list[tuple]) -> list[tuple[str, str]]:
    """How each line of the lyrics sounds, as (sounds, line): as it is written, and as it was heard where it is placed.
    The models mishear a line in the same way each time it is sung, so a repeat is known by that too."""
    known = {(key, text): None for _, text in placed if len(key := sound_key(text)) >= align.MIN_KEY}
    for n, ((at, text), end) in enumerate(zip(placed, ends)):
        after = placed[n + 1][0] if n + 1 < len(placed) else end + 1
        heard = sound_key(" ".join(w[2] for w in words if at - EARLY <= w[0] < min(after - EARLY, end + 1)))
        if len(heard) >= align.MIN_KEY and fuzz.ratio(heard, sound_key(text)) >= 100 * OTHER_HEARD:
            known[heard, text] = None
    return list(known)


def _repeats(group: list[tuple], known: list[tuple[str, str]]) -> list[tuple[int, int, str | None]]:
    """Cut heard words into lines that the lyrics have, and what lies between them: (first word, end, the line or None)."""
    keys = [sound_key(w[2]) for w in group]
    best: list[tuple[float, int, str | None]] = [(0.0, 0, None)]  # up to each word: how good, where its last piece begins, its line
    for end in range(1, len(group) + 1):
        top = (best[end - 1][0], end - 1, None)
        for start in range(end - 1, -1, -1):
            sounds = "".join(keys[start:end])
            if group[end - 1][0] - group[start][0] > LONGEST:
                break
            for key, text in known:
                if len(sounds) < SAME_LINE / 100 * len(key) or len(key) < SAME_LINE / 100 * len(sounds):
                    continue
                least = SAME_LINE if len(key) >= SHORT_LINE else SAME_SHORT
                like = fuzz.ratio(sounds, key, score_cutoff=least)
                if like and key != (own := sound_key(text)) and fuzz.ratio(sounds, own) < OWN_WORDS:
                    continue  # misheard alike, but something else is sung
                if like and best[start][0] + (like - SAME_LINE + 1) * len(sounds) > top[0]:
                    top = (best[start][0] + (like - SAME_LINE + 1) * len(sounds), start, text)
        best.append(top)
    out: list[tuple[int, int, str | None]] = []
    end = len(group)
    while end:
        _, start, line = best[end]
        if line is None and out and out[-1][2] is None:
            out[-1] = (start, out[-1][1], None)
        else:
            out.append((start, end, line))
        end = start
    return out[::-1]


def missing(placed: list[Line], ends: list[float], words: list[tuple], length: float, to_lines: Callable[[list[tuple]], list[Line]],
            is_sung: Callable[[float, float, bool], bool] = lambda start, end, own: True) -> list[tuple[float, str, bool]]:
    """Lines for the parts where words were heard but the lyrics have none: (time, text, whether it was only heard).

    `ends` says when each placed line ends. A line that the lyrics have elsewhere is given in their words. What is
    spoken, as in a film, is left out: `is_sung` tells for a part of the song, and whether its words were only heard."""
    known = _known(placed, ends, words)
    out: list[tuple[float, str, bool]] = []
    for n in range(len(placed) + 1):
        begin = ends[n - 1] if n else 0.0
        end = placed[n][0] if n < len(placed) else length
        if end - begin < GAP:
            continue
        inside = [w for w in words if w[0] >= begin - REACH and w[1] <= end + REACH]
        before = sound_key(placed[n - 1][1]) if n else ""
        after = sound_key(placed[n][1]) if n < len(placed) else ""
        groups: list[list[tuple]] = []
        for w in inside:  # a film scene and the singing after it are judged by themselves
            if groups and w[0] - groups[-1][-1][1] < GAP:
                groups[-1].append(w)
            else:
                groups.append([w])
        for group in groups:
            lines: list[tuple[float, float, str | None, str]] = []  # time, end, the lyrics' own line if it is one, what is shown
            for start, stop, line in _repeats(group, known):
                if line:
                    lines.append((group[start][0], group[stop - 1][1], line, line))
                    continue
                rest = to_lines(group[start:stop])
                until = [at for at, _ in rest[1:]] + [group[stop - 1][1]]
                lines += [(at, after, None, text) for (at, text), after in zip(rest, until)]
            # A pause after a line says nothing about it, so only its first seconds are judged
            sung = [(i, line) for i, line in enumerate(lines) if is_sung(line[0], min(line[1], line[0] + WRITTEN_SECONDS), not line[2])]
            # Judged without the spoken words, which would make humming beside them look like clear lyrics
            kept = [w for _, (at, until, line, _) in sung if not line for w in group if at - 0.01 <= w[0] < until]
            sure = sum(w[3] * len(w[2]) for w in kept) / max(1, sum(len(w[2]) for w in kept))
            clear = len({sound_key(w[2]) for w in kept} - {""}) >= WRITTEN_WORDS and sure >= WRITTEN_SURE
            for i, (at, _, line, text) in sung:
                if not line and not clear:
                    continue
                key = sound_key(text)
                if i == 0 and at - begin < GAP and fuzz.ratio(key, before) >= NEXT_LINE:
                    continue
                if i == len(lines) - 1 and end - at < GAP and fuzz.ratio(key, after) >= NEXT_LINE:
                    continue
                out.append((at, text, not line))
    return out


@dataclass
class Compared:
    lines: list[Line]
    words: list  # for each line: when each of its words is sung, or None
    written: list[int]  # numbers of the lines that LRCLIB doesn't have
    moved: bool  # the lines aren't where they were before


def _support(lines: list[Line], words: list[tuple]) -> float:
    """How well lyrics fit what was heard: the sounds of the lines that were heard at their times."""
    return sum(len(sound_key(text)) * max(0.0, _found(text, at, words)[0] - UNHEARD) for at, text in lines)


def _ends(lines: list[Line], timed: list, length: float) -> list[float]:
    """When each line ends, by the times of its words if they are known."""
    ends = []
    for (at, text), t, after in zip(lines, timed, [*(at for at, _ in lines[1:]), length]):
        usual = SOUND_SECONDS * len(sound_key(text)) + 0.5
        # Words that seem much later belong to a line that the lyrics lack
        ends.append(min(t[-1][1] if t else at + usual, at + 2 * usual, after))
    return ends


def _breaks(breaks: list[float], lines: list[Line], ends: list[float], length: float) -> list[float]:
    """The lyrics' empty lines, which clear the screen while nobody sings: not before a line ends, nor just before the next."""
    out = []
    for at in breaks:
        n = sum(when <= at for when, _ in lines)
        at = max(at, round(ends[n - 1], 2) if n else 0.0)
        if (lines[n][0] if n < len(lines) else length) - at >= BREAK:
            out.append(at)
    return sorted(set(out))


def compare(given: list[Line], old: list[Line], own: set[str] | None, found: dict, length: float, language: str) -> Compared:
    """Lyrics as they are sung in an MP3. `given` is LRCLIB's timed text, `old` the lines shown until now, and `found`
    what joint.listen() heard. If the old lines fit the singing better, they stay.

    Without timed text only the old lines are used, and those that aren't in `own` were written from the singing."""
    import hear
    import repeats
    import talk
    import wordtimes

    words = found["words"]
    heard = [w[:3] for w in words]
    lines = [line for line in old if sound_key(line[1]) and (own is None or line[1] in own)]
    result = place(given, words, length, found.get("sung"))
    enough = result.heard >= max(align.MIN_AGREE, align.MIN_SHARE * sum(bool(sound_key(text)) for _, text in given))
    new = [(at, given[n][1]) for at, n in result.lines if sound_key(given[n][1])] if enough else []
    breaks = [at for at, text in old if not sound_key(text)]
    moved = False
    if new and _support(new, words) >= _support(lines, words):
        moved = [text for _, text in new] != [text for _, text in lines] or any(abs(a[0] - b[0]) > MOVED for a, b in zip(new, lines))
        lines = new
        breaks = [at for at, n in result.lines if not sound_key(given[n][1])]

    timed = wordtimes.time_words(lines, heard)
    ends = _ends(lines, timed, length)
    singing = found.get("talk")  # without it nobody knows what is spoken, so nothing is written

    def is_sung(start: float, end: float, own: bool = False) -> bool:
        return singing is not None and talk.is_sung(singing, start, end, found.get("music"), own)

    if found.get("sounds") is not None:  # first the lines that sound the same again: that needs no words and is exact
        known = [n for n, (at, text) in enumerate(lines) if _found(text, at, words)[0] >= OTHER_HEARD]
        again = [(at, text) for at, text in repeats.find(lines, ends, known, found["sounds"]) if is_sung(at, at + WRITTEN_SECONDS / 2)]
        if again:
            lines = sorted(lines + again)
            ends = _ends(lines, wordtimes.time_words(lines, heard), length)
    more = missing(lines, ends, words, length, lambda group: hear.to_lines(hear.tidy(group), language), is_sung)
    every = sorted([(at, text, False) for at, text in lines] + more, key=lambda x: x[0])
    shown = [(at, text) for at, text, _ in every]
    every = sorted(every + [(at, "", False) for at in _breaks(breaks, shown, _ends(shown, wordtimes.time_words(shown, heard), length), length)], key=lambda x: x[0])
    shown = [(at, text) for at, text, _ in every]
    return Compared(shown, wordtimes.time_words(shown, heard), [n for n, x in enumerate(every) if x[2]], moved)
