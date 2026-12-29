"""Compare names by how they sound, so "Suusay ki" finds "Sooseki"."""
from __future__ import annotations

import re

from rapidfuzz import fuzz

# Indian scripts share one Unicode layout, so a single table covers Devanagari, Telugu, Tamil, Gujarati...
_CONSONANTS = dict(
    zip(
        range(0x15, 0x3A),
        "k kh g gh n c ch j jh n t th d dh n t th d dh n n p ph b bh m y r r l l zh v sh sh s h".split(),
    )
)
_CONSONANTS.update(zip(range(0x58, 0x60), "k kh g z r r f y".split()))
_VOWELS = {
    0x05: "a", 0x06: "aa", 0x07: "i", 0x08: "i", 0x09: "u", 0x0A: "u", 0x0B: "ru", 0x0D: "e", 0x0E: "e", 0x0F: "e",
    0x10: "ai", 0x11: "o", 0x12: "o", 0x13: "o", 0x14: "au",
}
_SIGNS = {
    0x3E: "aa", 0x3F: "i", 0x40: "i", 0x41: "u", 0x42: "u", 0x43: "ru", 0x45: "e", 0x46: "e", 0x47: "e", 0x48: "ai",
    0x49: "o", 0x4A: "o", 0x4B: "o", 0x4C: "au",
}
_KEEPS_FINAL_A = range(0x0B80, 0x0D80)  # Tamil, Telugu, Kannada, Malayalam; northern scripts drop it


def romanize(text: str) -> str:
    """Write Indian-script words in Latin letters; anything else is unchanged."""
    text = text or ""
    out: list[str] = []
    for i, ch in enumerate(text):
        code = ord(ch)
        if not 0x0900 <= code < 0x0D80:
            out.append(ch)
            continue
        offset = code & 0x7F
        if offset in _CONSONANTS:
            out.append(_CONSONANTS[offset])
            following = ord(text[i + 1]) if i + 1 < len(text) else 0
            indic = 0x0900 <= following < 0x0D80
            if indic and ((following & 0x7F) in _SIGNS or (following & 0x7F) in (0x4D, 0x3C)):
                continue
            if indic or code in _KEEPS_FINAL_A:
                out.append("a")
        elif offset in _VOWELS:
            out.append(_VOWELS[offset])
        elif offset in _SIGNS:
            out.append(_SIGNS[offset])
        elif offset in (0x01, 0x02):
            out.append("n")
        elif 0x66 <= offset <= 0x6F:
            out.append(str(offset - 0x66))
    return "".join(out)


def phonetic_key(text: str) -> str:
    """Indian-English friendly spelling normalization (kept in step with fuzzySearch.ts)."""
    s = re.sub(r"[^a-z0-9\s]", " ", romanize(text).lower())
    s = re.sub(r"\s+", " ", s).strip()
    for src, dst in (
        ("ph", "f"), ("bh", "b"), ("dh", "d"), ("th", "t"), ("kh", "k"), ("gh", "g"), ("ch", "c"), ("sh", "s"),
        ("zh", "l"), ("aa", "a"), ("ee", "i"), ("oo", "u"), ("ou", "u"), ("ey", "e"), ("w", "v"),
    ):
        s = s.replace(src, dst)
    return re.sub(r"(.)\1+", r"\1", s)


def sound_key(text: str) -> str:
    """Coarser than phonetic_key: merges sounds speech recognition mixes up, and ignores spaces."""
    s = phonetic_key(text).replace(" ", "")
    for src, dst in (
        ("ck", "k"), ("q", "k"), ("c", "s"), ("z", "s"), ("j", "y"), ("d", "t"), ("b", "p"), ("g", "k"), ("v", "u"),
    ):
        s = s.replace(src, dst)
    return re.sub(r"(.)\1+", r"\1", s)


def skeleton(key: str) -> str:
    return re.sub(r"[aeiouy]", "", key)


def key_similarity(a: str, b: str) -> float:
    """0..100 similarity of two sound keys, counting the consonants twice."""
    if not a or not b:
        return 0.0
    if a == b:
        return 100.0
    sa, sb = skeleton(a), skeleton(b)
    if not sa or not sb:
        return 0.5 * fuzz.ratio(a, b)
    return 0.5 * fuzz.ratio(a, b) + 0.5 * fuzz.ratio(sa, sb)


def sound_similarity(a: str, b: str) -> float:
    return key_similarity(sound_key(a), sound_key(b))
