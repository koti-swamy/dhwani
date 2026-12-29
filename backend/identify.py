"""Find out which song a file is, when all there is is the file. Changes nothing in the library.

Joins what Dhwani already has, cheapest first:
1. songfiles and indexer read the tags, the name and the length.
2. review compares a usable name with YouTube and Apple.
3. joint (or hear, without the graphics card) listens to the singing.
4. New here: phrases that are sung again and again usually hold the title, and so do single words. They are searched on LRCLIB,
   Apple and YouTube.
5. soundmatch compares the file's sound with Apple's previews, and then with YouTube's videos, if no lyrics proved the song.
6. websearch looks for whole lines on the web if those sites don't know the song. It needs a key, and is left out without one.
7. untimed compares the lyrics found with what is sung. Only that, the same sound, or several sources agreeing, counts as proof.

    python identify.py "C:\\Music\\track 01.mp3" [--light]
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sys
from typing import Any

from rapidfuzz import fuzz

import align
import catalogue
import hear
import importer
import indexer
from letters import english_letters
import lyrics
import review
import songfiles
import soundmatch
from sounds import sound_key
import untimed
import voice
import websearch

MOST_PHRASES = 6
LONGEST = 4  # words in a phrase
LEAST_SOUNDS = 5  # shorter phrases are in every song
MOST_WORDS = 12  # searched alone. In 49 songs with a one-word title it was among these in 92%
VIDEO_WORDS = 5  # of them, also searched on YouTube
PREVIEWS = 12  # of Apple's, compared for one song
ABOUT = 30  # seconds that another edition of a song may be longer or shorter
ENDING = re.compile(r"(?<=m)e$|(?<=\w{4})(?:lo|ni|ku|ki|tho)$")  # Telugu: "rahasyame" is "rahasyam" said with force
PAUSE = 1.0  # seconds; words further apart aren't one phrase
SUNG = 85  # of 100: a title was heard in the singing
SAME_LENGTH = 3  # seconds
VIDEOS = 5
MORE_VIDEOS = 20  # for each phrase, when their sound is compared
COMPARED = 10  # videos whose sound is compared
VIDEO_SECONDS = (60, 900)
WEB_LINES = 3  # searches of the web for one song
LINE_WORDS = (4, 10)
MIXED_UP = {"ta": "te", "te": "ta"}  # languages that Whisper takes for each other
SURE, LIKELY, UNSURE = "sure", "likely", "unsure"

PROOF = {"words", "sound"}

Heard = tuple[float, float, str, float]


@dataclass
class Match:
    title: str
    source: str
    movie: str = ""
    singer: str = ""
    language: str = ""
    video: str = ""
    album: bool = False  # `movie` is only the name of an album, which may be no film
    preview: str = ""  # address of Apple's
    apart: float = 0.0  # seconds longer or shorter than the file
    record: dict[str, Any] | None = None  # LRCLIB's
    facts: set[str] = field(default_factory=set)  # words (the lyrics are what is sung) | title (it is sung) | length
    # | sound (the same recording) | similar (nearly) | page (the lyrics on a web page are what is sung, but its title isn't)


def by_name(details: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """(what review offers for the file's own name and tags, whether it is surely the song)."""
    found = review.compare({**details, "yt_id": details["yt_id"] or "local", "id": 0}, patient=True)
    best = [o for o in found["options"]["title"] if set(o["sources"]) - {"Your library"}]
    return found, not found["note"] and bool(best) and best[0]["rating"] >= 3


@voice.one_at_a_time
def listen(path: Path, language: str = "", light: bool = False) -> tuple[list[Heard], str]:
    """(words heard, language). `light` uses only the small Whisper model on the processor, and leaves the graphics card alone."""
    import joint

    if not light and joint.available():
        found = joint.listen(path, language)
        if not language and (found["language"] == "ur" or not found["words"]):
            hindi = joint.listen(path, "Hindi")  # sung Hindi is often taken for Urdu, which gives no words
            found = hindi if hindi["words"] else found
        return found["words"], joint.NAMES.get(found["language"], "")
    from faster_whisper import decode_audio

    audio = decode_audio(str(path))
    model = voice.get_model(force_cpu=light)
    names = {code: name.capitalize() for name, code in align.LANGUAGES.items()}
    labelled = align.LANGUAGES.get(language.strip().lower())
    codes = [labelled] if labelled else align.likely_languages(audio, model)[:1]
    if not labelled and codes and codes[0] in MIXED_UP:
        codes.append(MIXED_UP[codes[0]])
    heard = [(hear.listen(audio, code, model), code) for code in codes or [None]]
    words, code = max(heard, key=lambda h: hear.certainty(h[0]))
    return words, names.get(code or "", "")


def _says_something(text: str) -> bool:
    """Whether a phrase is more than "ha ha ha" or "la la la"."""
    return len(sound_key(" ".join(dict.fromkeys(text.lower().split())))) >= LEAST_SOUNDS


def phrases(words: list[Heard], language: str = "") -> list[str]:
    """What is sung most often, in English letters and likeliest title first."""
    said = [english_letters(w[2], language).strip(" .,!?-\"'").lower() for w in words]
    counts: dict[str, list[Any]] = {}
    for size in range(1, LONGEST + 1):
        last: dict[str, int] = {}
        for at in range(len(words) - size + 1):
            if any(words[n + 1][0] - words[n][1] > PAUSE for n in range(at, at + size - 1)):
                continue
            text = " ".join(filter(None, said[at : at + size]))
            key = sound_key(text)
            if len(key) < LEAST_SOUNDS or not _says_something(text) or at < last.get(key, -size) + size:  # overlaps itself
                continue
            last[key] = at
            counts.setdefault(key, [0, text])[0] += 1
    again = {key: found for key, found in counts.items() if found[0] >= 2}
    # A part of a longer phrase says nothing new, unless it is also sung without the rest
    own = {k: f for k, f in again.items() if not any(k != o and k in o and f[0] <= g[0] for o, g in again.items())}
    ranked = sorted(own.items(), key=lambda f: -f[1][0] * min(len(f[0]), 14))
    out: list[str] = []
    for _, (_, text) in ranked:
        if not any(fuzz.ratio(sound_key(text), sound_key(o)) >= SUNG for o in out):
            out.append(text)
    return out[:MOST_PHRASES]


def title_words(words: list[Heard], language: str = "") -> list[str]:
    """Single words that may be the title, likeliest first. A search for a whole line often misses a title of one word."""
    counts: dict[str, list[Any]] = {}
    for _, line in hear.to_lines(hear.tidy(words), language):
        for place, word in enumerate(line.split()):
            text = word.strip(" .,!?-\"'").lower()
            if language == "Telugu":
                text = ENDING.sub("", text)
            if len(sound_key(text)) >= LEAST_SOUNDS:
                counts.setdefault(sound_key(text), [0, text])[0] += 2 if place == 0 else 1  # a title often starts its line
    return [text for _, (_, text) in sorted(counts.items(), key=lambda c: (-c[1][0], -len(c[0])))][:MOST_WORDS]


def is_sung(title: str, heard: str) -> bool:
    """Whether a title is in what was heard (a sound key)."""
    key = sound_key(english_letters(title))
    return _says_something(english_letters(title)) and len(key) <= len(heard) and fuzz.partial_ratio(key, heard) >= SUNG


def _videos(term: str, most: int = VIDEOS) -> list[dict[str, Any]]:
    """YouTube's first answers: title, duration and id of each."""
    with importer._ydl(skip_download=True, extract_flat=True) as ydl:
        return [v for v in (ydl.extract_info(f"ytsearch{most}:{term}", download=False) or {}).get("entries") or [] if v]


def _from_lyrics(phrase: str, words: list[Heard], length: float, language: str) -> list[Match]:
    found = []
    for r in lyrics.shortlist(lyrics.search(phrase), phrase, "", "", length):
        text = r.get("plainLyrics") or "\n".join(line for _, line in lyrics.parse_lrc(r.get("syncedLyrics") or ""))
        if untimed.alike(untimed.split(text, language), words) >= untimed.SAME_SONG:
            album = catalogue.SOUNDTRACK.sub("", r.get("albumName") or "")
            title = lyrics.clean_title(r.get("trackName") or "")
            named = indexer.parse_movie(r.get("trackName") or "") or indexer.parse_movie(album) or (album if album != (r.get("albumName") or "") else "")
            film = named or album
            found.append(Match(title, "LRCLIB", "" if catalogue.alike(catalogue._bare(film), title) else film, r.get("artistName") or "", record=r, album=not named, facts={"words"}))
    return found


def _from_apple(phrase: str, length: float) -> list[Match]:
    found = []
    for r in catalogue._search(phrase, True):
        apart = abs((r.get("trackTimeMillis") or 0) / 1000 - length)
        if apart <= ABOUT and not catalogue._OTHER_VERSION.search(r.get("trackName") or ""):
            d = catalogue._details(r)
            facts = {"length"} if apart <= SAME_LENGTH else set()
            found.append(Match(d["title"], "Apple", d["movie"], d["artist"], d["language"], preview=r.get("previewUrl") or "", apart=apart, facts=facts))
    return found


def _from_youtube(phrase: str, length: float, language: str, heard: str) -> list[Match]:
    found = []
    for v in _videos(f"{phrase} {language} song"):
        if abs((v.get("duration") or 0) - length) > SAME_LENGTH:
            continue
        d = importer.describe(v)
        title = next((n for n in catalogue.names(v, d["movie"]) if is_sung(n, heard)), d["title"])
        found.append(Match(title, "YouTube", d["movie"], d["singer"], d["language"], v.get("id") or "", facts={"length"}))
    return found


def clear_lines(words: list[Heard], language: str = "") -> list[str]:
    """The lines to look for on the web: long enough to be of one song only, and sung again or heard well."""
    lines = [t.strip(" .,!?") for _, t in hear.to_lines(hear.tidy(words), language)]
    good = [t for t in dict.fromkeys(lines) if LINE_WORDS[0] <= len(t.split()) <= LINE_WORDS[1] and len(set(t.lower().split())) >= LINE_WORDS[0]]

    def again(line: str) -> int:
        return sum(fuzz.ratio(sound_key(line), sound_key(other)) >= SUNG for other in lines)

    out: list[str] = []
    for line in sorted(good, key=lambda t: (-again(t), -len(t))):
        if not any(fuzz.ratio(sound_key(line), sound_key(o)) >= SUNG for o in out):
            out.append(line)
    return out[:WEB_LINES]


def _from_web(line: str, words: list[Heard], language: str, heard: str, seen: set[str]) -> list[Match]:
    for page in websearch.search(line, language):
        if page["url"] in seen:
            continue
        seen.add(page["url"])
        if websearch.alike(websearch.read(page["url"]), words, language) < untimed.SAME_SONG:
            continue
        film = importer.find_movie({"title": page["title"]})
        names = catalogue.names({"title": page["title"]}, film)
        title = next((n for n in names if is_sung(n, heard)), "")
        if title or names:
            return [Match(title or names[0], "Web", film, facts={"words", "title"} if title else {"page"})]
    return []


def by_preview(path: Path, matches: list[Match], heard: str, done: set[str]) -> bool:
    """Whether Apple's preview of one of the songs is the same recording. Previews in `done` were compared before."""
    ours = None
    for m in sorted((m for m in matches if m.preview and is_sung(m.title, heard)), key=lambda m: m.apart):
        if m.preview in done or len(done) >= PREVIEWS:
            continue
        done.add(m.preview)
        ours = soundmatch.fingerprint(path) if ours is None else ours
        if soundmatch.preview(ours, m.preview) >= soundmatch.SAME:
            m.facts.add("sound")
            return True
    return False


def by_words(path: Path, words: list[Heard], length: float, language: str, heard: str, matches: list[Match]) -> tuple[list[Match], list[str]]:
    """(songs on Apple whose title is a single word that is sung, problems). Stops when a preview proves one."""
    done: set[str] = set()
    found: list[Match] = []
    try:
        if by_preview(path, matches, heard, done):
            return [], []
        for word in title_words(words, language):
            new = [m for m in _from_apple(word, length) if is_sung(m.title, heard)]
            for m in new:
                m.facts.add("title")
            proven = by_preview(path, new, heard, done)
            found += [m for m in new if "sound" in m.facts or "length" in m.facts]
            if proven:
                break
    except (catalogue.CatalogueUnavailable, importer.ImportProblem) as exc:
        return found, [f"Apple: {exc}"]
    return found, []


def _video_of(m: Match, length: float) -> list[Match]:
    """A video of a song that is known already: for its link, and for the people it names."""
    for v in _videos(f"{m.title} {m.singer}"):
        if abs((v.get("duration") or 0) - length) <= SAME_LENGTH and any(catalogue.alike(n, m.title) for n in catalogue.names(v, m.movie)):
            return [Match(m.title, "YouTube", m.movie, video=v.get("id") or "", facts={"length"})]
    return []


def candidates(words: list[Heard], length: float, language: str, heard: str) -> tuple[list[dict[str, Any]], list[str]]:
    """(videos whose sound is worth comparing, likeliest first, problems)."""
    terms = [f"{t} {language} song" for t in dict.fromkeys([*title_words(words, language)[:VIDEO_WORDS], *phrases(words, language), *clear_lines(words, language)])]
    problems: list[str] = []

    def look(term: str) -> list[dict[str, Any]]:
        try:
            return _videos(term, MORE_VIDEOS)
        except Exception as exc:
            problems.append(f"YouTube: {importer._friendly(exc)[:120]}")
            return []

    found: dict[str, tuple[dict[str, Any], list[int]]] = {}
    with ThreadPoolExecutor(soundmatch.AT_ONCE) as pool:
        for videos in pool.map(look, terms):
            for place, v in enumerate(videos):
                if v.get("id") and VIDEO_SECONDS[0] <= (v.get("duration") or 0) <= VIDEO_SECONDS[1]:
                    found.setdefault(v["id"], (v, []))[1].append(place)

    def fit(entry: tuple[dict[str, Any], list[int]]) -> float:
        v, places = entry
        apart = abs(v["duration"] - length)
        score = 3.0 if apart <= SAME_LENGTH else 1.5 if apart <= 20 else 0.0
        score += 2.0 * any(is_sung(n, heard) for n in catalogue.names(v, ""))
        return score + min(2.0, 0.5 * len(places)) + 1 / (1 + min(places))

    return [v for v, _ in sorted(found.values(), key=fit, reverse=True)[:COMPARED]], problems


def by_sound(path: Path, words: list[Heard], length: float, language: str, heard: str) -> tuple[list[Match], list[str]]:
    """(the video with the same recording, or nearly the same ones, problems)."""
    videos, problems = candidates(words, length, language, heard)
    scored, more = soundmatch.find(path, videos)
    matches = []
    for score, v in scored:
        if score < soundmatch.SIMILAR:
            break
        d = importer.describe(v)
        title = next((n for n in catalogue.names(v, d["movie"]) if is_sung(n, heard)), d["title"])
        same = score >= soundmatch.SAME
        matches.append(Match(title, "YouTube", d["movie"], d["singer"], d["language"], v["id"], facts={"sound" if same else "similar"}))
        if same:
            break
    best = f"{scored[0][0]:.0%}" if scored else "none"
    return matches, [*problems, *(f"YouTube: {p}" for p in more), *([] if matches else [f"Sound: {len(scored)} videos compared, best {best}"])]


def by_singing(words: list[Heard], length: float, language: str = "", path: Path | None = None) -> tuple[list[Match], list[str]]:
    """(songs it may be, problems), from what is sung. Stops as soon as one is proven. With `path` its sound is compared too."""
    heard = sound_key(english_letters(" ".join(w[2] for w in words), language))
    matches: list[Match] = []
    problems: list[str] = []
    for phrase in phrases(words, language):
        for name, look in (
            ("LRCLIB", lambda: _from_lyrics(phrase, words, length, language)),
            ("YouTube", lambda: _from_youtube(phrase, length, language, heard)),
            ("Apple", lambda: _from_apple(phrase, length)),
        ):
            try:
                found = look()
            except Exception as exc:  # one site that is down must not stop the others
                problems.append(f"{name}: {type(exc).__name__}: {str(exc)[:120]}")
                continue
            for m in found:
                if is_sung(m.title, heard):
                    m.facts.add("title")
                if "words" in m.facts or m.facts >= {"title", "length"} or (m.preview and "title" in m.facts):
                    matches.append(m)
        if any("words" in m.facts for m in matches):
            break
    # YouTube's and Apple's names lead to lyrics that the phrase alone didn't find
    if not any("words" in m.facts for m in matches):
        for title in list(dict.fromkeys(m.title for m in matches))[:3]:
            try:
                matches += _from_lyrics(title, words, length, language)
            except lyrics.LyricsUnavailable as exc:
                problems.append(f"LRCLIB: {exc}")
    if path and not any("words" in m.facts for m in matches):
        for look in (by_words, by_sound):
            found, more = look(path, words, length, language, heard, *([matches] if look is by_words else []))
            matches += found
            problems += more
            if any("sound" in m.facts for m in matches):
                break
        for m in [m for m in matches if m.facts & {"sound", "similar"}][:1]:  # its title may lead to the lyrics and a video
            for name, look in (("LRCLIB", lambda: _from_lyrics(m.title, words, length, language)), ("YouTube", lambda: [] if m.video else _video_of(m, length))):
                try:
                    matches += look()
                except Exception as exc:
                    problems.append(f"{name}: {type(exc).__name__}: {str(exc)[:120]}")
    matches = [m for m in matches if not m.preview or m.facts & {"length", "sound"}]  # others were only for their previews
    if not any(m.facts & PROOF for m in matches):
        if not websearch.key():
            return matches, [*problems, "Web: not searched, because DHWANI_SEARCH_KEY is not set"]
        seen: set[str] = set()
        for line in clear_lines(words, language):
            try:
                found = _from_web(line, words, language, heard, seen)
            except websearch.SearchUnavailable as exc:
                problems.append(f"Web: {exc}")
                break
            matches += found
            if found:
                break
    return matches, problems


def _same(a: Match, b: Match) -> bool:
    return catalogue.alike(a.title, b.title) and (not a.movie or not b.movie or a.album or b.album or catalogue.same_film(a.movie, b.movie))


def decide(matches: list[Match]) -> tuple[list[Match], str]:
    """(everything found about the likeliest song, how sure). Two songs that fit equally well are never sure."""
    groups: list[list[Match]] = []
    for m in sorted(matches, key=lambda m: (-len(m.facts), not m.movie)):
        group = next((g for g in groups if _same(g[0], m)), None)
        group.append(m) if group else groups.append([m])

    def weight(group: list[Match]) -> tuple[bool, int, int]:
        return any(m.facts & PROOF for m in group), any(m.facts & {"page", "similar"} for m in group) + len({m.source for m in group}), len(set().union(*(m.facts for m in group)))

    groups.sort(key=weight, reverse=True)
    if not groups:
        return [], UNSURE
    best = weight(groups[0])
    if len(groups) > 1 and weight(groups[1]) == best and not catalogue.alike(groups[0][0].title, groups[1][0].title):
        return groups[0], UNSURE
    return groups[0], SURE if best[0] else LIKELY if best[1] >= 2 or any(m.facts & {"page", "similar"} for m in groups[0]) else UNSURE


def _film_of(group: list[Match], info: dict[str, Any]) -> str:
    """The film that a source names. An album counts only if the video names it too, and it isn't a singer or a channel."""
    if film := next((m.movie for m in sorted(group, key=lambda m: m.source == "YouTube") if m.movie and not m.album), ""):
        return film
    said = catalogue._plain(f"{info.get('title') or ''} {info.get('description') or ''}")
    people = [info.get("channel") or "", *(p for m in group for p in importer._people(m.singer))]
    return next((m.movie for m in group if m.movie and len(catalogue._plain(m.movie)) >= 4 and catalogue._plain(m.movie) in said
                 and not any(p and catalogue.same_film(m.movie, p) for p in people)), "")


def describe(group: list[Match], length: float, language: str) -> dict[str, Any]:
    """The usual details and choices for a song that was found, by the lookups that new songs get."""
    title = min(group, key=lambda m: ("Apple", "YouTube").index(m.source) if m.source in ("Apple", "YouTube") else 2).title  # anyone can write on LRCLIB
    info: dict[str, Any] = {}
    video = next((m.video for m in group if m.video), "")
    if video:
        try:
            info = importer._look_up(video)
        except importer.ImportProblem:
            pass  # what the search said is enough
    film = _film_of(group, info)
    info = info or {"title": f"{title} | {film}" if film else title}
    info["duration"] = length
    chosen = {k: v for k, v in (("title", title), ("movie", film), ("language", language)) if v}
    details = importer.suggest(info, chosen, patient=True)
    details["singer"] = details["singer"] or next((", ".join(importer.singers_in(m.singer)) for m in group if m.singer), "")
    return {**details, "youtube_url": f"https://www.youtube.com/watch?v={video}" if video else ""}


def identify(path: Path, light: bool = False, named: bool = True) -> dict[str, Any]:
    """{how: name | singing | "", sure, details, facts, heard, phrases, others, problems}. `details` is empty if nothing fits.

    Without `named`, the name and tags were looked up already."""
    song = songfiles.read(path)
    if song is None:
        raise ValueError("This file can't be played")
    own = indexer._describe(path.name, path, song, {}, {})
    result: dict[str, Any] = {"how": "", "sure": UNSURE, "details": {}, "facts": [], "heard": 0, "language": "", "phrases": [], "others": [], "problems": []}
    try:
        found, good = by_name(own) if named else ({}, False)
        if good:
            picked = {f: o[0]["value"] for f, o in found["options"].items() if o and o[0]["rating"] >= 2}
            return {**result, "how": "name", "sure": SURE, "details": picked, "facts": found["options"]["title"][0]["facts"]}
    except catalogue.CatalogueUnavailable as exc:
        result["problems"].append(f"Apple: {exc}")
    known = "" if own["language"] == "Unknown" else own["language"]
    words, language = listen(path, known, light)
    matches, problems = by_singing(words, song.duration, language, path)
    group, sure = decide(matches)
    result |= {"heard": len(words), "language": language, "phrases": phrases(words, language), "text": [t for _, t in hear.to_lines(hear.tidy(words), language)]}
    result["problems"] += problems
    if sure == UNSURE:
        group = []  # a guess is only mentioned
    result["others"] = list(dict.fromkeys(f"{m.title} ({m.movie or '?'}, {m.source})" for m in matches if m not in group))[:5]
    if group:
        result |= {"how": "singing", "sure": sure, "details": describe(group, song.duration, language),
                   "facts": sorted({f"{m.source}: {fact}" for m in group for fact in m.facts})}
    return result


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    files = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not files:
        sys.exit(__doc__)
    for name in files:
        print(json.dumps(identify(Path(name), "--light" in sys.argv), ensure_ascii=False, indent=1))
