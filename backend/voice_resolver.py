"""Turn what speech recognition heard into a request the local library can answer.

Everything is matched against the songs, films and people in dhwani.db:
  1. exact or lightly misspelled names
  2. corrections the user confirmed earlier (voice_learned table)
  3. names that sound alike
  4. otherwise up to three "Did you mean...?" suggestions
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re
import sqlite3
from typing import Any, Iterable
import unicodedata

import search as library_search
import spaces
from indexer import get_conn
from sounds import key_similarity, phonetic_key, romanize, skeleton, sound_key

STRONG = 80.0  # play without asking
CERTAIN = 88.0  # below this, listen once more with name hints before playing
SURE_ON_REPEAT = 90.0  # a second listen in another language guesses more, so ask unless it is near perfect
SUGGEST = 54.0  # worth offering as "Did you mean...?"
CLEAR_LEAD = 6.0
WORD_MATCH = 0.9  # 0-1 spelling likeness

# "Hey" is required, so talking about Dhoni (often heard as "Dhwani") doesn't wake it.
# Keep in step with WAKE_RE in frontend/src/App.tsx.
_NAME = r"(?:dhwani|dhvani|dvani|dwani)"
_GAP = r"[\s,.!-]"
WAKE_RE = re.compile(
    rf"(?:(?:hey|hay|hi){_GAP}*(?:{_NAME}|dwany|dhwoni|dwan|dhoni|doni|dani|dany|hwani|wani|twani|vani|johnny|joni|tony)"
    rf"|(?:he|a|k|ye|ya|ed|e|i){_GAP}+{_NAME}"  # weak "hey": only with a clear "Dhwani"
    r"|hedvani|hedwani|hetwani|heyvani|khedwan|edvene|edouanei|edvanei|hidwani|idwani|edhwani"  # run together
    rf"|(?:హేయ్|హే|हेय|हे|है){_GAP}*(?:ధ్వని|ధవని|ద్వని|ध्वनि|ध्वनी|ध्वन|द्वनि))(?![\w\u0900-\u0d7f])",
    re.IGNORECASE,
)
REPEATED_WAKE_RE = re.compile(rf"\b(?:hey|hay|hi){_GAP}+{_NAME}\b", re.IGNORECASE)
# Short commands speech recognition gets wrong. Only used when they are the whole request.
MISHEARD_PAUSE = re.compile(r"pass?|paws|pose|bye(?: bye)?")
MISHEARD_NEXT = re.compile(r"(?:(?:l[aei] ?)?n[aei] ?(?:xt?|st?|cks?|is)|l[aei]n(?:s|x|es)|text) song")  # "Lenes song"
FILM_RE = re.compile(r"\b(?:movies?|films?|cinemas?|sinimaa?)\b", re.IGNORECASE)
# Playback, theme and "Did you mean...?" answers: never a song search
CONTROL_RE = re.compile(
    r"(?:pause|stop|resume|continue|play|next|skip|previous|prev|back|go back|shuffle)(?: (?:the )?(?:song|track|music))?"
    r"|play (?:the )?(?:next|previous)(?: (?:song|track))?"
    r"|(?:yes|yeah|yep|correct|right|no|nope|cancel|first|second|third|one|two|three)(?: one)?"
    r"|(?:morning|afternoon|evening|night|auto) (?:theme|mode)"
    # Sleep timer and repeat, understood by frontend/src/lib/sleepTimer.ts
    r"|(?:stop|pause|sleep|turn off|(?:set |start )?(?:a |the )?(?:sleep )?timer)\b.{0,30}"
    r"\b(?:minutes?|mins?|hours?|half an hour|(?:after|end of|when) (?:this|the) (?:song|track)(?: ends| is over)?)"
    r"|(?:cancel|stop|turn off|remove|clear) (?:the |my )?(?:sleep )?timer|(?:sleep )?timer off"
    r"|repeat(?: on| off| one)?|repeat (?:this |the )?(?:song|track)|(?:turn off|stop|cancel|don'?t|do not|no) repeat(?:ing)?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Name:
    kind: str  # title | movie | person
    text: str
    key: str


def consonants(text: str) -> str:
    """Consonants by sound, with v and b as one (Pravas, Prabhas)."""
    return skeleton(sound_key(re.sub(r"[vw]", "b", romanize(text).lower())))


def short_title(title: str) -> str:
    return re.split(r"[(\[|｜]| - ", title or "")[0].strip(" -:") or (title or "").strip()


def people_in(track: Any) -> list[str]:
    names = []
    for field in ("cast", "singer", "music_director", "artist"):
        for part in re.split(r"[,&/]", str(track[field] or "")):
            name = part.strip(" #@.-")
            if len(name) >= 4 and name.lower() not in ("various artists", "unknown artist", "traditional"):
                names.append(name)
    return names


class Library:
    """Snapshot of every name that can be asked for."""

    def __init__(self, tracks: Iterable[Any], learned: Iterable[Any] = ()):
        self.tracks = [dict(t) for t in tracks]
        names: dict[tuple[str, str], Name] = {}
        self.people: Counter[str] = Counter()
        for t in self.tracks:
            found = [("title", short_title(t["title"]))]
            if len(t["movie"] or "") >= 3:
                found.append(("movie", t["movie"]))
            found += [("person", p) for p in people_in(t)]
            self.people.update(set(people_in(t)))
            for kind, text in found:
                key = sound_key(text)
                if len(key) >= 2:
                    names.setdefault((key, "title" if kind == "title" else "other"), Name(kind, text, key))
        self.names = list(names.values())
        self.learned = {row["heard_key"]: row["meant"] for row in learned}

    @classmethod
    def load(cls, scope: spaces.Scope = "all") -> "Library":
        """The names in the whole library, or only those in the space that asks."""
        with get_conn() as conn:
            return cls(
                spaces.songs(conn, scope), conn.execute("SELECT * FROM voice_learned").fetchall()
            )

    def find(self, name: str) -> Name | None:
        key = sound_key(name)
        return next((n for n in self.names if n.text.lower() == name.lower().strip()), None) or next(
            (n for n in self.names if n.key == key), None
        )

    def sounds_like(self, phrases: Iterable[str]) -> list[tuple[float, Name]]:
        keys = {k for k in map(sound_key, phrases) if len(k) >= 3}
        scored = []
        for name in self.names:
            best = max((key_similarity(k, name.key) for k in keys), default=0.0)
            if len(name.key) < 4 and best < 100:
                continue  # very short names match almost anything
            scored.append((best, name))
        scored.sort(key=lambda x: -x[0])
        return scored


def strip_wake(text: str) -> tuple[bool, str]:
    rest = (text or "").strip().lstrip(" ,.:;!?-")
    # Two requests in one breath ("...songs. Hey Dhwani, play..."): the last one counts
    parts = [p.strip(" ,.:;!?-") for p in REPEATED_WAKE_RE.split(rest)]
    if len(parts) > 1:
        return True, next((p for p in reversed(parts) if p), "")
    woke = False
    while m := WAKE_RE.match(rest):
        woke = True
        rest = rest[m.end():].lstrip(" ,.:;!?-")
    if not woke:  # "Dhwani, play..." after tapping the mic: drop the name, but it is not a wake-up
        rest = re.sub(rf"^{_NAME}\b[\s,.:;!?-]+(?=\S)", "", rest, flags=re.IGNORECASE)
    return woke, rest.strip(" ,.:;!?-")


def misheard_command(command: str, library: "Library") -> str:
    plain = unicodedata.normalize("NFKD", command).encode("ascii", "ignore").decode().lower()
    plain = re.sub(r"[^a-z ]", "", plain).strip()
    plain = plain.removeprefix("play ")  # "Play pass" is a misheard "pause" too
    meant = "pause" if MISHEARD_PAUSE.fullmatch(plain) else "next song" if MISHEARD_NEXT.fullmatch(plain) else ""
    return "" if meant and any(n.text.lower() in (plain, plain.removesuffix(" song")) for n in library.names) else meant


def _command_for(name: Name, extras: Iterable[str] = ()) -> str:
    if name.kind == "title":
        return f"play {name.text}"
    return " ".join(["play", name.text, *extras, "songs"])


def interpret(text: str, library: Library) -> dict[str, Any]:
    """Best reading of one transcript. `confidence` (0-100) lets callers compare transcripts."""
    woke, command = strip_wake(text)
    out: dict[str, Any] = {
        "raw": (text or "").strip(),
        "wake_detected": woke,
        "command": command,
        "corrected": command,
        "heard": "",
        "best_name": "",
        "missing": "",  # a film that was asked for by name but is not in the library
        "extras": "",
        "suggestions": [],
        "confidence": 0.0,
    }
    if command.lower() in ("", "hey", "hi", "ok", "okay", "hello"):
        out.update(command="", corrected="", confidence=100.0 if woke else 0.0)
        return out
    fixed = "" if CONTROL_RE.fullmatch(command) else misheard_command(command, library)
    if fixed or CONTROL_RE.fullmatch(command):
        out.update(corrected=fixed or command, confidence=100.0)
        return out

    latin = library_search.apply_aliases(romanize(command))
    parsed = library_search.parse_query(latin, library_search.known_tags(library.tracks))
    phrase = re.sub(r"^(?:please )?(?:play|put on|start)\b\s*", "", latin.lower()).strip()
    whole = [phrase, re.sub(r"\s*\b(?:songs?|music)$", "", phrase)]
    rest = parsed["text"]
    film, _ = library_search.exact_film(latin, library.tracks)
    if film and re.search(r"[a-z]", latin.lower()):
        found = library_search.search_library(latin, library.tracks)["parsed"]
        extras = [*found["vibes"], *found["languages"], *([found["year_label"]] if found["year"] else [])]
        out.update(corrected=" ".join(["play", film, *extras, "songs"]), heard=film, best_name=film, extras=" ".join(extras), confidence=100.0)
        return out
    ranked_whole = library.sounds_like(whole)

    # "Fear Song" or "Love Me Again": the words of a real title are not filler or moods
    if ranked_whole and ranked_whole[0][0] >= 92 and (rest or len(phrase.split()) > 1):
        top = ranked_whole[0][1]
        if top.kind == "title" or not (parsed["vibes"] or parsed["languages"] or parsed["year"]):
            out.update(corrected=_command_for(top), heard=rest or phrase, confidence=ranked_whole[0][0])
            return out
    if not re.search(r"[a-z]{2}", latin.lower()):
        return out  # only digits: a misheard name, so listen again rather than match "17.30" to "3.0"
    if not rest:
        out.update(corrected=latin, confidence=95.0)  # moods, languages and years only
        return out

    extras = [*parsed["vibes"], *parsed["languages"], *([parsed["year_label"]] if parsed["year"] else [])]
    out.update(heard=rest, extras=" ".join(extras))
    # "argent" may be "arjun": also try g before e/i as j
    said = [rest, re.sub(r"g(?=[ei])", "j", rest)]
    ranked = library.sounds_like(said)
    plural = phrase.endswith("songs")  # "Pushpa songs" means the film or person, not one title
    coverage = max(library_search.match_entity(rest, library.tracks).values(), default=0.0)
    if coverage >= WORD_MATCH and not trust_words(rest, ranked):
        coverage = 0.0
    if coverage >= 0.95:
        name = named_by(rest, ranked, plural)
        out.update(corrected=_command_for(name, extras) if name else latin, best_name=name.text if name else "", confidence=96.0)
        return out
    meant = library.learned.get(sound_key(rest))
    known = library.find(meant) if meant else None
    if known:
        out.update(corrected=_command_for(known, extras), confidence=98.0)
        return out

    # Nearly every letter right ("pushpaw"): trust the word over names that only sound similar
    name = named_by(rest, ranked, plural) if coverage >= WORD_MATCH and (not ranked or ranked[0][0] < CERTAIN) else None
    if (name or plural) and coverage >= WORD_MATCH and len(rest) >= 6 and (not ranked or ranked[0][0] < CERTAIN):
        out.update(corrected=_command_for(name, extras) if name else latin, confidence=90.0)
        return out

    if FILM_RE.search(latin) and (not ranked or ranked[0][0] < CERTAIN):
        # "Mirchi movie songs" must not play Mirai: say it is missing and only suggest similar films
        out.update(missing=rest.title(), confidence=min(ranked[0][0] if ranked else 0.0, STRONG - 1))
        out["suggestions"] = suggest([(s, n) for s, n in ranked if n.kind == "movie"])
        return out

    if not extras and ranked_whole and (not ranked or ranked_whole[0][0] > ranked[0][0] + 5):
        ranked = ranked_whole
    if not ranked:
        return out
    best, name = ranked[0]
    runner_up = next((s for s, n in ranked[1:] if n.key != name.key), 0.0)
    out["confidence"] = best
    out["best_name"] = name.text
    # In a short name one different consonant is a different name (Mirchi, Mirai)
    other_name = best < CERTAIN and len(name.key) <= 6 and all(consonants(r) != consonants(name.text) for r in said)
    if best >= 92 or (best >= STRONG and best - runner_up >= CLEAR_LEAD and not other_name):
        out["corrected"] = _command_for(name, extras)
    else:
        out["suggestions"] = suggest(ranked)
    return out


def trust_words(text: str, ranked: list[tuple[float, Name]]) -> bool:
    """False when one word said over and over ("walla walla walla") is all that matched a longer name."""
    words = text.split()
    once = list(dict.fromkeys(words))
    if len(once) == len(words):
        return True
    said_once = sound_key(" ".join(once))
    return any(score >= STRONG or key_similarity(said_once, name.key) >= STRONG for score, name in ranked)


def named_by(text: str, ranked: list[tuple[float, Name]], plural: bool) -> Name | None:
    """The closest-sounding name that really contains every word of `text`."""
    words = phonetic_key(library_search.apply_aliases(text)).split()
    if any(len(w) < 2 for w in words):
        return None  # "3" is in "Mere Dholna 3.0" too: leave it to the library search
    for _, name in ranked:
        if plural and name.kind == "title":
            continue
        parts = phonetic_key(name.text).split()
        if words and all(any(library_search.token_score(w, p) >= WORD_MATCH for p in parts) for w in words):
            return name
    return None


def suggest(ranked: list[tuple[float, Name]], limit: int = 3) -> list[str]:
    options: list[str] = []
    for score, name in ranked:
        if score < SUGGEST or len(options) == limit:
            break
        if name.text.lower() not in (o.lower() for o in options):
            options.append(name.text)
    return options


def libraries(scope: spaces.Scope) -> tuple[Library, Library | None]:
    """The songs to choose from and, when those are only a space's, all songs."""
    return Library.load(scope), Library.load("all") if scope == "space" else None


def interpret_in(text: str, library: Library, everything: Library | None) -> dict[str, Any]:
    """As `interpret`, but a name that is clearly one of all songs is not guessed to be another one of the space's."""
    read = interpret(text, library)
    if everything and (read["suggestions"] or read["missing"]):
        other = interpret(text, everything)
        if other["confidence"] >= STRONG and not other["suggestions"] and not other["missing"]:
            return other
    return read


def resolve_transcript(text: str, scope: spaces.Scope = "all") -> dict[str, Any]:
    return interpret_in(text, *libraries(scope))


def learn(heard: str, meant: str) -> str:
    """Remember a confirmed "Did you mean...?" answer. Returns the library name it now maps to."""
    key = sound_key(heard)
    if len(key) < 3 or CONTROL_RE.fullmatch(heard.strip()):
        raise ValueError("That is too short or a playback command, so it can't be remembered")
    name = Library.load().find(meant)
    if name is None:
        raise ValueError("That name is not in your library")
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO voice_learned(heard_key, heard, meant) VALUES (?, ?, ?) "
            "ON CONFLICT(heard_key) DO UPDATE SET heard = excluded.heard, meant = excluded.meant",
            (key, heard.strip()[:120], name.text),
        )
    return name.text


BASE_PROMPT = "Hey Dhwani. Play songs, pause, resume, next, previous, shuffle."


def names_prompt(library: Library, limit: int = 25) -> str:
    """Whisper hint listing the people heard most often in this library."""
    names = [n for n, _ in library.people.most_common(limit)]
    return f"Hey Dhwani. Play {', '.join(names)} songs." if names else BASE_PROMPT
