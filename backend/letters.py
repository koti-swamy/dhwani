"""Write Indian-script lyrics in English letters, the way people type them: తిన్నావా -> thinnava.

This is spelling, not translation. sounds.romanize is a different thing: it exists for
matching names by ear, so its output is not meant to be read.
"""
from __future__ import annotations

import re

_BLOCKS = {0x09: "deva", 0x0A: "guru", 0x0B: "tamil", 0x0C: "telugu", 0x0D: "malayalam"}
# All these scripts share one layout: the same offset is the same letter
_CONSONANTS = dict(
    zip(range(0x15, 0x3A), "k kh g gh ng ch chh j jh ny t th d dh n t th d dh n n p ph b bh m y r r l l zh v sh sh s h".split())
)
_CONSONANTS.update(zip(range(0x58, 0x60), "q kh g z d dh f y".split()))
_VOWELS = dict(zip(range(0x05, 0x15), "a A i I u U ru l e e E ai o o O au".split()))
_SIGNS = dict(zip(range(0x3E, 0x4D), "A i I u U ru ru e e E ai o o O au".split()))
_NUKTA = {"k": "q", "g": "g", "j": "z", "ph": "f", "d": "d", "dh": "dh", "s": "sh"}
_LABIAL = ("p", "b", "m", "f")
_WORDS = {  # everyday spellings that no rule gives
    "यह": "yeh", "वह": "woh", "वो": "woh", "में": "mein", "गई": "gayi", "गए": "gaye", "आई": "aayi", "आए": "aaye",
    "नई": "nayi", "नहीं": "nahi", "हूँ": "hoon", "हूं": "hoon", "ਤੂੰ": "tu",
}
_INDIC = r"[\u0900-\u0963\u0966-\u096f\u0970-\u0d7f\u200c\u200d]+"
_CHILLU = {0x7A: "n", 0x7B: "n", 0x7C: "r", 0x7D: "l", 0x7E: "l", 0x7F: "k"}


def _script(code: int) -> str:
    kind = _BLOCKS.get(code >> 8, "")
    upper = bool(code & 0x80)
    return {"deva": "bengali" if upper else "deva", "guru": "gujarati" if upper else "guru",
            "tamil": "tamil" if upper else "odia", "telugu": "kannada" if upper else "telugu"}.get(kind, kind)


def _units(word: str, script: str) -> list[dict]:
    """Syllables: {'c': consonants, 'v': vowel ('' if silent), 'given': vowel was written, 'n': nasal}."""
    units: list[dict] = []
    joined = double = False
    for ch in word:
        code = ord(ch)
        if not 0x0900 <= code < 0x0D80:
            continue
        at = code & 0x7F
        last = units[-1] if units else None
        if script == "malayalam" and at in _CHILLU:
            units.append({"c": [_CHILLU[at]], "at": [0], "v": "", "given": True, "n": False})
            joined = False
        elif at in _CONSONANTS:
            sound = _CONSONANTS[at]
            if joined and last:
                last["c"].append(sound)
                last["at"].append(at)
                last["v"], last["given"] = "a", False
            else:
                units.append({"c": [sound], "at": [at], "v": "a", "given": False, "n": False})
            if double:
                units[-1]["c"].insert(-1, sound)
                units[-1]["at"].insert(-1, at)
            joined = double = False
        elif at in _VOWELS:
            units.append({"c": [], "at": [], "v": _VOWELS[at], "given": True, "n": False})
            joined = False
        elif last is None:
            continue
        elif at in _SIGNS:
            last["v"], last["given"] = _SIGNS[at], True
        elif at == 0x4D:
            last["v"], last["given"] = "", True
            joined = True
        elif at == 0x3C and last["c"]:
            last["c"][-1] = _NUKTA.get(last["c"][-1], last["c"][-1])
        elif script == "guru" and at == 0x71:
            double = True
        elif at in (0x01, 0x02) or (script == "guru" and at == 0x70):
            last["n"] = not (at == 0x01 and script in ("telugu", "kannada"))  # not pronounced in Telugu
        elif 0x66 <= at <= 0x6F and script != "guru":
            units.append({"c": [str(at - 0x66)], "at": [0], "v": "", "given": True, "n": False})
    return units


def _drop_silent_a(units: list[dict]) -> None:
    """Hindi, Marathi and Punjabi write an "a" that nobody says: dharakan -> dhadkan."""
    if len(units) < 2:
        return
    end = units[-1]
    if not end["given"] and not end["n"] and not (len(end["c"]) > 1 and end["c"][-1] in ("y", "r", "v")):
        end["v"] = ""
    for i in range(len(units) - 2, 0, -1):
        u, before, after = units[i], units[i - 1], units[i + 1]
        if not u["given"] and not u["n"] and not before["n"] and len(u["c"]) == 1 and before["v"] and after["v"] and len(after["c"]) == 1:
            u["v"] = ""


def _tamil(units: list[dict]) -> None:
    """Tamil writes k/g, s/ch, t/d, th/dh and p/b with one letter each; its place in the word decides."""
    soft = {"k": "g", "ch": "s", "t": "d", "T": "dh", "p": "b"}
    for n, u in enumerate(units):
        c = ["T" if at == 0x24 else x for x, at in zip(u["c"], u["at"])]
        out: list[str] = []
        for i, x in enumerate(c):
            before = c[i - 1] if i else ""
            if u["at"][i] == 0x31:  # rra
                if before and u["at"][i - 1] == 0x31:
                    out[-1:] = ["t", "r"]
                    continue
                x = "dr" if before == "n" else "r"
            elif x in soft:
                twin = x == before or (i + 1 < len(c) and c[i + 1] == x)
                if before in ("ng", "ny", "n", "m"):
                    x = "j" if x == "ch" else soft[x]
                elif not twin and (x == "ch" or n or i):
                    x = soft[x] if not (i and before not in ("y", "r", "l", "zh")) else x
            out.append("th" if x == "T" else x)
        u["c"] = out


def _join(consonants: list[str]) -> str:
    text = ""
    for i, c in enumerate(consonants):
        following = consonants[i + 1] if i + 1 < len(consonants) else ""
        if c == following and len(c) > 1 and c != "ng":
            text += c[0]  # tth, cch, not thth, chch
        elif c == "ny":
            text += "n" if following else "ny"
        elif c == "ng" and following[:1] in ("g", "k"):
            text += "n"
        else:
            text += c
    return re.sub(r"tth(?=th)", "t", text).replace("jny", "gn")


def _word(word: str, language: str) -> str:
    word = word.replace("\u200c", "").replace("\u200d", "")
    if word in _WORDS:
        return _WORDS[word]
    script = next((_script(ord(ch)) for ch in word if 0x0900 <= ord(ch) < 0x0D80), "")
    north = script in ("deva", "guru", "gujarati", "bengali")
    sanskrit = language.lower() == "sanskrit"
    units = _units(word, script)
    if script == "tamil":
        _tamil(units)
    elif not north:
        for u in units:  # Telugu, Kannada, Malayalam: th for the soft t
            u["c"] = ["th" if at == 0x24 else c for c, at in zip(u["c"], u["at"])]
            u["c"] = ["ch" if c == "chh" else c for c in u["c"]]
    elif not sanskrit:
        _drop_silent_a(units)
    text = ""
    for i, u in enumerate(units):
        final, only = i == len(units) - 1, len(units) == 1
        v = u["v"]
        if v == "A":
            long = (north and not sanskrit) or script == "tamil"
            glide = not final and units[i + 1]["c"] == ["y"] and not units[i + 1]["v"]  # haay
            v = "aa" if glide or long and (not final or u["n"]) else "a"
        elif v in "IU" and v:
            short = final and not u["n"] and (north or not only)
            v = {"I": "i", "U": "u"}[v] if short else {"I": "ee", "U": "oo"}[v]
        v = {"E": "e", "O": "o"}.get(v, v)
        if not u["c"] and v[:1] in ("a", "e") and text[-1:] in ("i", "e") and (north or v[0] == "e"):  # liye, not lie
            text = re.sub(r"ee$", "i", text)
            v = "y" + v
        text += _join(u["c"]) + v
        if u["n"]:
            following = _join(units[i + 1]["c"]) if not final else ""
            m = following.startswith(_LABIAL) or not north and (final or following.startswith(("s", "h", "v", "y", "r", "l")))
            text += "m" if m else "n"
    return text


def has_indic(text: str) -> bool:
    return bool(re.search(r"[\u0900-\u0d7f]", text or ""))


def english_letters(text: str, language: str = "") -> str:
    """`text` with every Indian-script word spelled in English letters; the rest is unchanged."""
    if not has_indic(text):
        return text or ""
    text = re.sub(r"[।॥]", "", text)
    text = re.sub(_INDIC, lambda m: _word(m[0], language), text)
    return re.sub(r"(^|\n)(\W*)([a-z])", lambda m: m[1] + m[2] + m[3].upper(), text).strip()
