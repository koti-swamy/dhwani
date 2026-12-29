"""Local-library search for typed and spoken requests.

A request is split into four independent constraints:

  who/what  "prabhas", "radhe shyam", "anirudh"   -> title/movie/cast/singer/composer
  vibe      "mass", "gym", "late night", "sad"    -> category + mood
  language  "telugu", "hindi"
  year      "2024"

Every constraint must hold (AND). If that leaves nothing, the year, then the vibe,
then the language is dropped; the who/what part never is. Works without Ollama.
"""
from __future__ import annotations

import random
import re
from typing import Any, Optional

from rapidfuzz import fuzz

from sounds import phonetic_key

# Common speech recognition mistakes for names in this kind of library
WHISPER_ALIASES: dict[str, str] = {
    "proper": "prabhas",
    "prabas": "prabhas",
    "prabha": "prabhas",
    "probas": "prabhas",
    "prabhass": "prabhas",
    "the raw": "devara",
    "debra": "devara",
    "devar": "devara",
    "radheshyam": "radhe shyam",
    "radiation": "radhe shyam",
    "radish yam": "radhe shyam",
    "radey shyam": "radhe shyam",
    "radhi shyam": "radhe shyam",
    "rade shyam": "radhe shyam",
    "rade sham": "radhe shyam",
    "radhe sham": "radhe shyam",
    "bahubali": "baahubali",
    "allu": "allu arjun",
    "mahesh": "mahesh babu",
    "pavan kalyan": "pawan kalyan",
    "pawankalyan": "pawan kalyan",
    "ramcharan": "ram charan",
    "rajamuli": "rajamouli",
    "rajmuli": "rajamouli",
    "anirud": "anirudh",
    "aniruddh": "anirudh",
    "ar rahman": "a r rahman",
    "rehman": "rahman",
    "thaman": "thaman s",
    "taman": "thaman s",
    "chuta malay": "chuttamalle",
    "chuttamalay": "chuttamalle",
    "chutamalle": "chuttamalle",
    "previous songs": "prabhas songs",
    "prevast": "prabhas",
    "world songs": "old songs",
    "100 songs": "anirudh songs",
    "hundred songs": "anirudh songs",
    "our lord john": "allu arjun",
    "a lodzun": "allu arjun",
}


def apply_aliases(query: str) -> str:
    q = (query or "").strip()
    low = q.lower()
    for wrong, right in WHISPER_ALIASES.items():
        if right in low:
            continue  # already correct: never turn "mahesh babu" into "mahesh babu babu"
        fixed = re.sub(rf"\b{re.escape(wrong)}\b", right, low)
        if fixed != low:
            q = low = fixed
    return q


FILLER = set(
    """a an the and or of for from by with in on to me my i you we some any all please can could would will want
    wanna need like hear listen play playing put start give show find search make add song songs music track tracks
    mix playlist list hit hits best top new latest movie movies film films cinema cinemas sinima sinimaa hero heroine actor actress singer composer
    director album vibe vibes beats mood type kind high hey dhwani something anything everything random""".split()
)

# word or phrase -> [(field, value, weight)]
VIBES: dict[str, list[tuple[str, str, int]]] = {
    "late night": [("mood", "Late Night", 3)],
    "road trip": [("mood", "Journey", 3), ("mood", "Drive", 1)],
    "night": [("mood", "Late Night", 3)],
    "chill": [("mood", "Late Night", 3), ("category", "Melody", 1)],
    "calm": [("mood", "Late Night", 3), ("category", "Melody", 1)],
    "relax": [("mood", "Late Night", 3), ("category", "Melody", 1)],
    "sleep": [("mood", "Late Night", 3), ("category", "Melody", 1)],
    "slow": [("mood", "Late Night", 2), ("category", "Melody", 2)],
    "sad": [("mood", "Late Night", 2), ("category", "Melody", 2)],
    "breakup": [("mood", "Late Night", 2), ("category", "Melody", 2)],
    "break up": [("mood", "Late Night", 2), ("category", "Melody", 2)],
    "heartbreak": [("mood", "Late Night", 2), ("category", "Melody", 2)],
    "romantic": [("mood", "Romantic", 3), ("category", "Melody", 2)],
    "love": [("mood", "Romantic", 3), ("category", "Melody", 2)],
    "melody": [("category", "Melody", 2)],
    "melodies": [("category", "Melody", 2)],
    "gym": [("mood", "Gym", 3), ("category", "Mass", 1)],
    "workout": [("mood", "Gym", 3), ("category", "Mass", 1)],
    "energy": [("mood", "Gym", 2), ("category", "Mass", 1)],
    "mass": [("category", "Mass", 3), ("mood", "Gym", 1)],
    "party": [("mood", "Party", 3), ("category", "Party", 3), ("category", "Beat", 2)],
    "dance": [("mood", "Party", 3), ("category", "Beat", 2)],
    "beat": [("category", "Beat", 3)],
    "journey": [("mood", "Journey", 3)],
    "travel": [("mood", "Journey", 3), ("mood", "Drive", 1)],
    "drive": [("mood", "Drive", 3), ("mood", "Journey", 2)],
    "morning": [("mood", "Morning", 3)],
    "devotional": [("category", "Devotional", 3)],
    "bhakti": [("category", "Devotional", 3)],
    "god": [("category", "Devotional", 3)],
    "classic": [("category", "Classic", 3)],
    "old": [("category", "Classic", 3), ("category", "Retro", 3)],
    "retro": [("category", "Retro", 3), ("category", "Classic", 2)],
    "bgm": [("category", "BGM", 3)],
    "theme": [("category", "BGM", 3)],
    "instrumental": [("category", "BGM", 3)],
    "focus": [("mood", "Focus", 3), ("category", "BGM", 1)],
    "study": [("mood", "Focus", 3), ("category", "BGM", 1)],
}
LANGUAGES = {
    "telugu", "tamil", "hindi", "marathi", "sanskrit", "kannada", "malayalam", "english", "punjabi", "bengali",
}
ENTITY_FIELDS = ("title", "movie", "cast", "singer", "music_director", "artist")
MIN_COVERAGE = 0.6
MIN_MIX = 5


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", (text or "").lower())


DECADE_WORDS = {"seventies": "197", "eighties": "198", "nineties": "199"}


def _year_prefix(word: str) -> str:
    """'2025' and '25' -> '2025'; '90', '90s' and '1990s' -> '199' (the whole decade)."""
    if word in DECADE_WORDS:
        return DECADE_WORDS[word]
    if re.fullmatch(r"(?:19|20)\d\d", word):
        return word
    if re.fullmatch(r"(?:19|20)\d0s", word):
        return word[:3]
    m = re.fullmatch(r"(\d\d)(s?)", word)
    if not m:
        return ""
    if int(m[1]) >= 40:
        return "19" + m[1][0]
    return "20" + (m[1][0] if m[2] else m[1])


def known_tags(tracks: list[dict[str, Any]]) -> set[str]:
    return {str(t.get(f) or "").lower() for t in tracks for f in ("category", "mood") if len(str(t.get(f) or "")) >= 3}


def parse_query(query: str, known_tags: Optional[set[str]] = None) -> dict[str, Any]:
    """Split a request into who/what text, vibes, languages and year (no LLM)."""
    text = " ".join(_words(query))
    vibes: list[str] = []
    phrases = sorted(set(VIBES) | (known_tags or set()), key=len, reverse=True)
    for phrase in phrases:
        new = re.sub(rf"\b{re.escape(phrase)}\b", " ", text)
        if new != text:
            vibes.append(phrase)
            text = new
    languages: list[str] = []
    year = ""
    rest: list[str] = []
    for w in text.split():
        if w in LANGUAGES:
            languages.append(w)
        elif _year_prefix(w):
            year = _year_prefix(w)
        elif w == "s" and year:
            continue  # "90's"
        elif w not in FILLER:
            rest.append(w)
    return {
        "text": " ".join(rest),
        "vibes": vibes,
        "languages": languages,
        "year": year,
        "year_label": f"{year}0s" if len(year) == 3 else year,
    }


def token_score(q: str, v: str) -> float:
    if q == v:
        return 1.0
    if len(q) < 4 or len(v) < 4:
        return 0.0
    r = fuzz.ratio(q, v) / 100.0
    return r if r >= 0.8 else 0.0


def _entity_score(q_tokens: list[str], track: dict[str, Any]) -> float:
    """0..1: how much of the who/what text this track accounts for."""
    values = [phonetic_key(str(track.get(f) or "")) for f in ENTITY_FIELDS]
    values = [v for v in values if len(v) >= 2]
    v_tokens = {t for v in values for t in v.split()}
    coverage = sum(max((token_score(q, v) for v in v_tokens), default=0.0) for q in q_tokens) / len(q_tokens)
    # Merged/split words: "radheshyam" <-> "Radhe Shyam"
    compact = "".join(q_tokens)
    if len(compact) >= 5 and coverage < 1:
        for v in values:
            for part in {v, *v.split(",")}:
                r = fuzz.ratio(compact, part.replace(" ", "")) / 100.0
                if r >= 0.86:
                    coverage = max(coverage, r)
    return coverage


def match_entity(text: str, tracks: list[dict[str, Any]]) -> dict[int, float]:
    """Best-matching tracks for a who/what phrase, as {track id: score}."""
    aliased = apply_aliases(text)
    tokens = list(dict.fromkeys(phonetic_key(aliased).split()))
    tokens = [t for t in tokens if len(t) >= 2] or tokens
    if not tokens:
        return {}
    scores = {t["id"]: _entity_score(tokens, t) for t in tracks}
    best = max(scores.values(), default=0.0)
    if best < MIN_COVERAGE:
        return {}
    return {i: s for i, s in scores.items() if s >= max(MIN_COVERAGE, best - 0.12)}


def _whole_title_match(query: str, tracks: list[dict[str, Any]]) -> dict[int, float]:
    """'play love me again' is a title, not a request for love songs."""
    phrase = phonetic_key(re.sub(r"^\s*(?:please\s+)?play\s+|\s+songs?\s*$", "", query.lower().strip()))
    if len(phrase.split()) < 2:
        return {}
    out = {}
    for t in tracks:
        title = re.split(r"[(\[|]| - ", t.get("title") or "")[0]
        if fuzz.ratio(phrase, phonetic_key(title)) >= 93 or fuzz.ratio(phrase, phonetic_key(t.get("movie") or "")) >= 93:
            out[t["id"]] = 1.0
    return out


_NUMBERS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}


def _spelled(text: str) -> list[str]:
    """Words with numbers as digits and spelled-out letters as letters: "triple R" and "are are are" -> r r r."""
    s = " ".join(_NUMBERS.get(w, w) for w in _words(text))
    s = re.sub(r"\b(double|triple) (?:([a-z])|are|ar)\b", lambda m: " ".join([m[2] or "r"] * (2 if m[1] == "double" else 3)), s)
    return re.sub(r"\b(?:r|are|ar)(?: (?:r|are|ar))+\b", lambda m: " ".join("r" * len(m[0].split())), s).split()


def exact_film(query: str, tracks: list[dict[str, Any]]) -> tuple[str, str]:
    """(film, rest of the request) for film names that fuzzy matching gets wrong, else ("", "").

    Those have digits, filler words ("Hit - 3") or too few sounds ("RRR"). Every other word of the
    request must be filler, a mood, a language or a year, so "Devara 3" is never just "3".
    """
    films = {}
    for name in {str(t.get("movie") or "") for t in tracks}:
        words = _spelled(name)
        odd = re.search(r"\d", name) or set(words) & FILLER or len(phonetic_key(name).replace(" ", "")) < 3
        if odd and not set(words) <= FILLER:
            films["".join(words)] = name
    words = _spelled(query)
    for size in range(len(words), 0, -1):
        for start in range(len(words) - size + 1):
            film = films.get("".join(words[start:start + size]))
            rest = " ".join(words[:start] + words[start + size:])
            if film and not parse_query(rest, known_tags(tracks))["text"]:
                return film, rest
    return "", ""


def _vibe_score(vibes: list[str], track: dict[str, Any]) -> int:
    category = (track.get("category") or "").lower()
    mood = (track.get("mood") or "").lower()
    total = 0
    for vibe in vibes:
        rules = VIBES.get(vibe) or [("category", vibe, 3), ("mood", vibe, 3)]
        total += max((w for f, v, w in rules if (category if f == "category" else mood) == v.lower()), default=0)
    return total


def search_library(
    query: str,
    tracks: list[dict[str, Any]],
    limit: int = 20,
    entity_hint: str = "",
) -> dict[str, Any]:
    """Return {tracks, parsed, entity_missing, relaxed}. `entity_hint` replaces the who/what text."""
    parsed = parse_query(query, known_tags(tracks))
    result: dict[str, Any] = {"tracks": [], "parsed": parsed, "entity_missing": False, "relaxed": [], "padded": False, "older": False}

    film, rest = exact_film(query, tracks)
    if film:
        parsed.update(parse_query(rest, known_tags(tracks)), text=film)
    titles = {} if film else _whole_title_match(query, tracks)
    if titles:
        result["tracks"] = [t for t in tracks if t["id"] in titles][:limit]
        parsed.update(text=" ".join(_words(query)), vibes=[], languages=[], year="", year_label="")
        return result

    if entity_hint:
        parsed["text"] = entity_hint
    entity: dict[int, float] = {}
    if film:
        entity = {t["id"]: 1.0 for t in tracks if t.get("movie") == film}
    elif parsed["text"]:
        entity = match_entity(parsed["text"], tracks)
        if not entity:
            result["entity_missing"] = True
            return result
    if not (entity or parsed["vibes"] or parsed["languages"] or parsed["year"]):
        result["tracks"] = random.sample(tracks, min(limit, len(tracks)))  # "play something"
        return result

    vibe = {t["id"]: _vibe_score(parsed["vibes"], t) for t in tracks}
    checks = {
        "language": lambda t: (t.get("language") or "").lower() in parsed["languages"],
        "vibe": lambda t: vibe[t["id"]] > 0,
        "year": lambda t: str(t.get("release_date") or "").startswith(parsed["year"]),
    }
    active = [k for k, on in (("language", parsed["languages"]), ("vibe", parsed["vibes"]), ("year", parsed["year"])) if on]
    base = [t for t in tracks if t["id"] in entity] if entity else list(tracks)

    def matching(keys: list[str]) -> list[dict[str, Any]]:
        return [t for t in base if all(checks[k](t) for k in keys)]

    hits = matching(active)
    # Relax only when a named artist/movie/song anchors the request.
    while not hits and active and entity:
        result["relaxed"].append(active.pop())
        hits = matching(active)

    if not hits and not entity and parsed["year"].startswith("19"):
        # Files rarely carry the original year, so fall back to what is tagged as old.
        hits = [t for t in base if (t.get("category") or "") in ("Classic", "Retro")]
        result["older"] = bool(hits)

    # Shuffle first so equally good songs vary between requests; sort() is stable.
    hits = random.sample(hits, len(hits))
    asked = _spelled(parsed["text"])

    def named_exactly(t: dict[str, Any]) -> bool:
        """"Jailer" before "Jailer 2", and "3 (Telugu) - ..." before "Hit - 3"."""
        by_number = len(asked) == 1 and asked[0].isdigit() and _words(t.get("title") or "")[:1] == asked
        return bool(asked) and (by_number or _spelled(t.get("movie") or "") == asked)

    hits.sort(key=lambda t: (-round(entity.get(t["id"], 0), 2), -vibe[t["id"]], not named_exactly(t)))
    if entity and "vibe" in active and len(hits) < MIN_MIX:
        # "Prabhas mass songs" with one mass song: play it first, then his other songs.
        chosen = {t["id"] for t in hits}
        more = [t for t in matching([k for k in active if k != "vibe"]) if t["id"] not in chosen]
        hits += random.sample(more, len(more))
        if more:
            result["padded"] = True
    result["tracks"] = hits[:limit]
    return result
