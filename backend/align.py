"""Check that a song's singing matches its timed lyrics, and by how much the times differ.

Whisper hears words with times. Each lyric line is looked for by sound, and lyrics are
accepted only if many lines agree on the same time shift. All times are in seconds of
the MP3 that was listened to; shift = time in the MP3 - time in the lyrics.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from statistics import median
from typing import Any

from rapidfuzz import fuzz

from sounds import sound_key

MIN_KEY = 8  # shorter lines ("Hey") sound like too many things
MIN_SCORE = 62
SAME_SHIFT = 2.0
TYPED_BONUS = 15.0  # lyrics typed in English letters read better, so they may differ this many seconds more
MIN_RUN = 3  # lines in a row needed to believe a different shift
MIN_AGREE = 6  # another song's lyrics never got more than 4 in tests
MIN_SHARE = 0.15  # of the lines long enough to compare
STRONG = 75  # two lines this clear are enough after a missing part, where nothing gets cut
SURE_SHARE = 0.75  # below this, the song may be in another language than its label says
TALK_WORDS = 5  # different words
WORD_SURE = 0.7  # a clearly heard word
SAME_LINE = 75  # a lyric line is heard in a part that was going to be cut
LONG_KEY = 16  # a line this long is rarely matched by chance,
SAME_LONG_LINE = 70  # so it may be heard less exactly
OTHER_STARTS = (-0.2, 0.2)  # seconds; Whisper can get stuck on one sound, and starting a little earlier or later frees it
TALK_SURE = 0.8
LINE_SECONDS = 4.0  # how long a sung line may last
MIN_EXTRA = 3.0  # shorter differences only move the lyrics
MIN_TAIL = 5.0  # songs fade out differently, so a few seconds at the end mean nothing
CHANGE_COST = 2.2  # lines' worth of proof needed for an extra part
SKIP_COST = 1.5  # less for a missing part, where nothing gets cut

LANGUAGES = {"telugu": "te", "tamil": "ta", "hindi": "hi", "marathi": "mr", "sanskrit": "sa", "punjabi": "pa",
             "kannada": "kn", "malayalam": "ml", "english": "en"}

Word = tuple[float, float, str]


@dataclass
class Run:
    """Consecutive lyric lines sharing one shift."""
    shift: float
    lines: list[int]
    lyric_start: float
    lyric_end: float


@dataclass
class Match:
    agree: int = 0
    usable: int = 0
    runs: list[Run] = field(default_factory=list)
    extra: list[tuple[float, float, str]] = field(default_factory=list)  # (from, to, start|middle|end) in the MP3
    missing: list[tuple[str, float]] = field(default_factory=list)  # (start|middle|end, seconds)
    known_length: bool = False  # the lyrics record's own length could be used
    language: str | None = None  # the one the singing was understood in
    languages: list[str | None] = field(default_factory=list)  # all it was heard in
    tail: float = 0.0  # seconds the MP3 lasts beyond the end of the lyrics' version; negative if it ends sooner

    @property
    def right_lyrics(self) -> bool:
        return self.agree >= max(MIN_AGREE, MIN_SHARE * self.usable)

    @property
    def share(self) -> float:
        return self.agree / self.usable if self.usable else 0.0

    @property
    def misfit(self) -> float:
        """Seconds of difference between this MP3 and the version the lyrics were made for."""
        end = abs(self.tail) if self.known_length else sum(s for where, s in self.missing if where == "end")
        shifts = [0.0, *(r.shift for r in self.runs)]
        return sum(abs(b - a) for a, b in zip(shifts, shifts[1:])) + end


def _politely(segments: Any) -> Any:
    """Segments one by one, letting spoken commands use Whisper in between."""
    import voice

    segments = iter(segments)
    while True:
        voice.wait_until_free()
        segment = next(segments, None)
        if segment is None:
            return
        yield segment


def likely_languages(audio: Any, model: Any) -> list[str]:
    """Languages this could be sung in, likeliest first. Whisper mixes up related ones (Telugu and
    Tamil above all), so this only suggests what to try."""
    votes = dict.fromkeys(LANGUAGES.values(), 0.0)
    for part in (0.2, 0.4, 0.6, 0.8):
        at = int(len(audio) * part)
        _, _, chances = model.detect_language(audio[at : at + 16000 * 30])
        for code, chance in chances:
            if code in votes:
                votes[code] += chance
    return [code for code in sorted(votes, key=votes.__getitem__, reverse=True) if votes[code] >= 0.4]


def listen(audio: Any, language: str | None, model: Any) -> list[Word]:
    """Words sung in a song, with times."""
    segments, _ = model.transcribe(
        audio,
        language=language,
        beam_size=1,
        temperature=0.0,
        word_timestamps=True,
        condition_on_previous_text=False,
    )
    return [(float(w.start), float(w.end), w.word.strip()) for s in _politely(segments) for w in s.words or [] if w.word.strip()]


def find_talk(audio: Any, language: str | None, model: Any, lines: list[tuple[float, str]], found: Match,
              words: list[Word], length: float) -> list[Word]:
    """Listen again, more carefully, wherever no lyric line was heard, and add talking before the song to `found.extra`.

    Film videos often have dialogue over the music. It counts as talking only if Whisper is sure of
    several different words and they are not in the lyrics; over plain music it repeats one word
    or is unsure. Returns `words` with the second hearing filled in.
    """
    heard = sorted(lines[n][0] + run.shift for run in found.runs for n in run.lines)
    # Gaps inside a run change nothing, so only those at the ends and where the times jump are worth another listen
    jumps = {round(run.lyric_end + run.shift, 3) for run in found.runs[:-1]}
    weak = {round(lines[n][0] + run.shift, 3) for run in found.runs if len(run.lines) < MIN_RUN for n in run.lines}
    more = bool(found.runs) and any(text and at > found.runs[-1].lyric_end for at, text in lines)
    lyrics_key = sound_key(" ".join(text for _, text in lines))
    talk: list[tuple[float, float]] = []
    for before, after in zip([None, *heard], [*heard, None]):
        start = 0.0 if before is None else before + LINE_SECONDS
        end = length if after is None else after - 0.3
        inside = before is not None and after is not None and round(before, 3) not in jumps | weak
        if end - start < MIN_EXTRA or inside or (after is None and before is not None and not more):
            continue
        part = audio[int(start * 16000) : int(end * 16000)]
        segments, _ = model.transcribe(
            part, language=language, beam_size=5, temperature=0.0, word_timestamps=True, condition_on_previous_text=False
        )
        spoken = [(start + float(w.start), start + float(w.end), w.word.strip(), float(w.probability))
                  for s in _politely(segments) for w in s.words or [] if w.word.strip()]
        words = sorted([w for w in words if not start <= w[0] < end] + [w[:3] for w in spoken])
        groups: list[list[tuple[float, float, str, float]]] = []
        for w in spoken:
            if groups and w[0] - groups[-1][-1][1] < 2.5:
                groups[-1].append(w)
            else:
                groups.append([w])
        for group in groups:
            keys = [k for k in (sound_key(w[2]) for w in group) if k]
            sure = sum(w[3] for w in group) / len(group)
            if len(set(keys)) < TALK_WORDS or len(set(keys)) < len(keys) / 2 or sure < TALK_SURE:
                continue
            if fuzz.partial_ratio("".join(keys), lyrics_key) < MIN_SCORE:
                talk.append((group[0][0] - 0.2, group[-1][1] + 0.3))
    # Later in the song this may as well be a verse the lyrics leave out, so only the time before the first line counts
    found.extra += [(0.0, round(end, 2), "start") for _, end in talk if not heard or end <= heard[0]]
    joined: list[tuple[float, float, str]] = []
    for start, end, where in sorted(found.extra):
        if joined and start <= joined[-1][1]:
            joined[-1] = (joined[-1][0], max(end, joined[-1][1]), joined[-1][2])
        else:
            joined.append((start, end, where))
    found.extra = joined
    return words


def keep_singing(audio: Any, language: str | None, model: Any, lines: list[tuple[float, str]], found: Match,
                 words: list[Word] = ()) -> None:
    """Take parts out of `found.extra` that are sung: a repeated lyric line, or an ending the lyrics leave out.

    Talking and singing sound alike to Whisper, so in doubt the part stays in the song. `words` are those
    heard before; each part is listened to again, more than once if no lyric line is heard in it."""
    keys = [k for k in (sound_key(text) for _, text in lines) if len(k) >= MIN_KEY]

    def hear(start: float, end: float, code: str | None) -> list[Any]:
        segments, _ = model.transcribe(
            audio[int(max(0.0, start) * 16000) : int(end * 16000)], language=code, beam_size=1, temperature=0.0,
            word_timestamps=True, condition_on_previous_text=False,
        )
        return [w for s in _politely(segments) for w in s.words or [] if w.word.strip()]

    def in_lyrics(spoken: list[str]) -> bool:
        said = [k for k in map(sound_key, spoken) if k]
        text = "".join(said)
        return len(set(said)) >= 3 and len(text) >= MIN_KEY and any(
            fuzz.partial_ratio(k, text) >= (SAME_LONG_LINE if len(k) >= LONG_KEY else SAME_LINE)
            for k in keys if len(text) >= 0.8 * len(k)  # a word or two would fit into many lines
        )

    def is_clear(spoken: list[Any]) -> bool:
        sure = [k for k in (sound_key(w.word) for w in spoken if w.probability >= WORD_SURE) if k]
        return len(set(sure)) >= TALK_WORDS and len(sure) >= len(spoken) / 2

    kept = []
    for start, end, where in found.extra:
        def is_sung(by: float, code: str | None, any_words: bool = where == "end") -> bool:
            spoken = hear(start + by, end + by, code)
            return any_words and is_clear(spoken) or in_lyrics([w.word for w in spoken])

        tries = [(0.0, language), *((by, language) for by in OTHER_STARTS), *((0.0, c) for c in found.languages if c != language)]
        if in_lyrics([w[2] for w in words if start <= w[0] < end]) or any(is_sung(*one) for one in tries):
            continue
        # The part may be in yet another language. Clear words are no proof then: many videos end with "please subscribe"
        if not is_sung(0.0, None, False):
            kept.append((start, end, where))
    found.extra = kept


def _heard_well(found: Match, lines: list[tuple[float, str]], length: float) -> bool:
    """Whether most lines were heard, not counting lines from parts this MP3 doesn't have."""
    if found.share >= SURE_SHARE:
        return True
    inside = [n for n, (at, text) in enumerate(lines) if len(sound_key(text)) >= MIN_KEY
              and any(run.lyric_start <= at <= run.lyric_end for run in found.runs)]
    covered = sum(run.lyric_end - run.lyric_start for run in found.runs)
    return covered >= length / 2 and found.agree >= SURE_SHARE * len(inside)


def check_song(
    audio: Any, label: str, length: float, records: list[tuple[Any, list[tuple[float, str]], float]], model: Any,
    typed: Any = lambda record: False,
) -> tuple[Any, Match | None, list[Word]]:
    """(best record or None, how it fits, words heard). `records` holds (record, timed lines, length).

    The library's language label can be wrong, so if the match is weak the song is heard again in
    the language it sounds like, and the listen that agrees more with the lyrics counts.
    """
    labelled = LANGUAGES.get(label.strip().lower())
    best: tuple[Any, Match | None, list[Word]] = (None, None, [])
    tried: list[str | None] = [labelled]
    spoken = labelled
    for language in tried:
        words = listen(audio, language, model)
        found = pick([(record, match(lines, words, length, size)) for record, lines, size in records], typed)
        if found and (best[1] is None or found[1].share > best[1].share):
            best = (*found, words)
            spoken = language
        elif best[1] is None:
            best = (None, None, words)
        if len(tried) == 1 and (best[1] is None or not _heard_well(best[1], next(n for r, n, _ in records if r is best[0]), length)):
            tried += [code for code in likely_languages(audio, model) if code != labelled][:1]
    record, found, words = best
    if found:
        lines = next(lines for r, lines, _ in records if r is record)
        found.language, found.languages = spoken, tried
        words = find_talk(audio, spoken, model, lines, found, words, length)
        keep_singing(audio, spoken, model, lines, found, words)
    return record, found, words


def _positions(lines: list[tuple[float, str]], words: list[Word]) -> list[tuple[int, float, float, float]]:
    """(line, lyric time, MP3 time, score) for every place a line may be sung. Choruses give several."""
    text, times = "", []
    for start, end, word in words:
        key = sound_key(word)
        text += key
        times += [start + (end - start) * i / len(key) for i in range(len(key))]
    found = []
    for n, (at, line) in enumerate(lines):
        key = sound_key(line)
        if len(key) < MIN_KEY:
            continue
        size = len(key)
        places: dict[int, float] = {}
        for left in range(0, max(1, len(text) - size // 2), max(4, size // 2)):
            hit = fuzz.partial_ratio_alignment(key, text[left : left + size * 2], score_cutoff=MIN_SCORE)
            if hit and hit.dest_end - hit.dest_start >= size * 0.6:
                begin = max(0, left + hit.dest_start - hit.src_start)
                places[begin] = max(hit.score, places.get(begin, 0))
        kept: list[float] = []
        for begin, score in sorted(places.items(), key=lambda x: -x[1]):
            when = times[min(begin, len(times) - 1)]
            if all(abs(when - k) > 1.5 for k in kept):
                kept.append(when)
                found.append((n, at, when, score))
            if len(kept) == 8:
                break
    return found


def _extra_start(lines: list[tuple[float, str]], words: list[Word], a: Run, b: Run) -> float:
    """Where the extra part between two runs begins: just before one of the lines
    in between, whichever leaves words that read most like the lyrics. This tells speech added
    to a video from lines that Whisper only half heard."""
    low, high = a.lyric_end + a.shift, b.lyric_start + b.shift
    change = b.shift - a.shift
    wanted = sound_key(" ".join(text for at, text in lines if a.lyric_end - 0.01 <= at <= b.lyric_start + 0.01))
    near = [w for w in words if low - 1 <= w[0] < high + 4]
    options = [at + a.shift - 0.15 for at, text in lines if text and a.lyric_end + 0.5 < at <= b.lyric_start + 0.01]

    def reads_like(t: float) -> float:
        left = "".join(sound_key(word) for start, _, word in near if not t - 0.1 <= start < t + change - 0.15)
        return fuzz.ratio(left, wanted)

    return max(options, key=reads_like, default=high - change - 0.15)


def match(lines: list[tuple[float, str]], words: list[Word], length: float, lyrics_length: float = 0) -> Match:
    """Compare timed lyrics with what was heard. `length` is the MP3's, `lyrics_length` the lyrics record's."""
    result = Match(usable=sum(len(sound_key(text)) >= MIN_KEY for _, text in lines))
    spots = sorted(_positions(lines, words), key=lambda s: (s[1], s[0], s[2]))
    if not spots:
        return result

    # Best path through the song: lines in order, changing shift as rarely as possible
    best: list[float] = []
    back: list[int] = []
    for i, (line, at, when, score) in enumerate(spots):
        worth = 0.5 + (score - MIN_SCORE) / 38
        top, prev = worth, -1
        for j in range(i):
            line2, at2, when2, _ = spots[j]
            if line2 == line or at2 >= at or when2 >= when:
                continue
            change = (when - at) - (when2 - at2)
            cost = 0.0 if abs(change) <= SAME_SHIFT / 2 else CHANGE_COST if change > 0 else SKIP_COST
            if best[j] + worth - cost > top:
                top, prev = best[j] + worth - cost, j
        best.append(top)
        back.append(prev)
    path, i = [], max(range(len(spots)), key=lambda n: (best[n], n))
    while i >= 0:
        path.append(spots[i])
        i = back[i]
    path.reverse()

    groups: list[list[tuple[int, float, float, float]]] = []
    for spot in path:
        shift = spot[2] - spot[1]
        if groups and abs(shift - median(s[2] - s[1] for s in groups[-1])) <= SAME_SHIFT:
            groups[-1].append(spot)
        else:
            groups.append([spot])
    merged: list[list[tuple[int, float, float, float]]] = []
    for group in groups:
        middle = median(s[2] - s[1] for s in group)
        skips = merged and middle < median(s[2] - s[1] for s in merged[-1]) - SAME_SHIFT
        if len(group) < MIN_RUN and not (skips and len(group) == 2 and min(s[3] for s in group) >= STRONG):
            continue
        if merged and abs(middle - median(s[2] - s[1] for s in merged[-1])) <= SAME_SHIFT / 2:
            merged[-1] += group
        else:
            merged.append(group)
    if not merged:
        return result

    for group in merged:
        result.runs.append(
            Run(round(median(s[2] - s[1] for s in group), 2), [s[0] for s in group], group[0][1], group[-1][1])
        )
    result.agree = sum(len(r.lines) for r in result.runs)
    if not result.right_lyrics:
        return result

    first, last = result.runs[0], result.runs[-1]
    if first.shift >= MIN_EXTRA:
        result.extra.append((0.0, first.shift, "start"))
    elif first.shift <= -MIN_EXTRA:
        result.missing.append(("start", -first.shift))
    for a, b in zip(result.runs, result.runs[1:]):
        change = b.shift - a.shift
        if change >= MIN_EXTRA:
            start = _extra_start(lines, words, a, b)
            result.extra.append((round(start, 2), round(start + change, 2), "middle"))
        elif change <= -MIN_EXTRA:
            result.missing.append(("middle", round(-change, 2)))
    # Some records state the wrong length: their own lyrics carry on after it
    if lyrics_length and max(at for at, _ in lines) <= lyrics_length + 1:
        result.known_length = True
        result.tail = round(length - (lyrics_length + last.shift), 2)
        if result.tail >= MIN_TAIL:
            result.extra.append((round(lyrics_length + last.shift, 2), length, "end"))
        elif result.tail <= -MIN_TAIL:
            result.missing.append(("end", -result.tail))
    late = [at + last.shift for at, text in lines if text and at + last.shift > length - 1]
    if late and not any(where == "end" for where, _ in result.missing):
        result.missing.append(("end", round(late[-1] - length + 1, 2)))
    return result


def pick(found: list[tuple[Any, Match]], typed: Any = lambda record: False) -> tuple[Any, Match] | None:
    """The record that fits best. Among about equally good ones: the version closest to this MP3,
    preferring one typed in English letters (`typed`)."""
    right = [(r, m) for r, m in found if m.right_lyrics]
    if not right:
        return None
    most = max(m.share for _, m in right)
    close = [(r, m) for r, m in right if m.share >= 0.85 * most]
    return min(close, key=lambda x: (x[1].misfit - (TYPED_BONUS if typed(x[0]) else 0), -x[1].agree))


def place(lines: list[tuple[float, str]], found: Match, length: float, words: list[Word] | None = None) -> list[tuple[float, str]]:
    """The lyric lines at their times in the MP3, without lines from parts the MP3 doesn't have."""
    if not found.runs:
        return []
    starts = [r.lyric_start for r in found.runs]
    placed: list[tuple[float, str]] = []
    before: list[tuple[tuple[float, str], bool]] = []  # lines before the first one heard, and whether anything is sung there
    after_: list[tuple[tuple[float, str], bool]] = []  # the same after the last one heard
    for at, text in lines:
        i = max(0, bisect_right(starts, at + 0.01) - 1)
        run = found.runs[i]
        doubtful = len(run.lines) < MIN_RUN  # two lines prove little
        when = at + run.shift
        if at > run.lyric_end and i + 1 < len(found.runs):
            after = found.runs[i + 1]
            doubtful = after.shift < run.shift  # may belong to the missing part
            # Between two runs a line may belong to either; if neither leaves room, it isn't in the MP3
            limit = after.lyric_start + after.shift
            limit = next((a for a, b, where in found.extra if where == "middle" and run.lyric_end + run.shift < a < limit), limit)
            if when >= limit - 0.8:
                when = at + after.shift
                if when <= run.lyric_end + run.shift + 0.3:
                    continue
        if doubtful and text and words and not any(when - 0.2 < start < when + 2.5 for start, _, _ in words):
            continue
        if 0 <= when < length:
            spot = (round(when, 2), text)
            sung = not words or any(when - 1 < start < when + 4 for start, _, _ in words)
            if text and at < starts[0]:
                before.append((spot, sung))
            elif text and at > found.runs[-1].lyric_end:
                after_.append((spot, sung))
            placed.append(spot)
    for side in (before[::-1], after_):  # going outwards from the singing we are sure of
        silent = 0
        for i, (_, sung) in enumerate(side):
            silent = 0 if sung else silent + 1
            if silent == MIN_RUN:  # one or two may just have been missed by Whisper
                gone = [spot for spot, _ in side[i + 1 - MIN_RUN :]]
                placed = [p for p in placed if p not in gone]
                break
    placed.sort(key=lambda x: x[0])
    return placed
