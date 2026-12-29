import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import wordtimes

LINES = [(10.0, "Gumma nee padham mopaga"), (14.0, "Yamma naa lokam marele"), (18.0, "")]


def sung(at, *words, each=0.5):
    return [(at + i * each, at + (i + 1) * each, w) for i, w in enumerate(words) if w]


def in_order(times, at, limit):
    flat = [t for pair in times for t in pair]
    return flat == sorted(flat) and flat[0] >= at and flat[-1] <= limit


def test_words_get_the_times_they_were_heard_at():
    heard = sung(10.5, "గుమ్మా", "నీ", "పాదం", "మోపగా") + sung(14.2, "Yamma", "naa", "lokam", "marele")
    first, second, empty = wordtimes.time_words(LINES, heard)
    for (start, end), at in zip(first, (10.5, 11.0, 11.5, 12.0), strict=True):  # not held until the next line
        assert abs(start - at) <= 0.1 and abs(end - at - 0.5) <= 0.1
    assert second[0] == (14.2, 14.7) and len(second) == 4
    assert empty is None


def test_a_missed_word_is_timed_from_its_neighbours():
    first = wordtimes.time_words(LINES, sung(10.5, "Gumma", "nee", "", "mopaga"))[0]
    assert first[2] == (11.5, 12.0) and in_order(first, 10, 14)
    # nothing before or after to go by
    first = wordtimes.time_words(LINES, sung(12.0, "", "nee", "padham", "mopaga"))[0]
    assert 11 < first[0][0] < first[0][1] <= 12.5 and in_order(first, 10, 14)
    last = wordtimes.time_words(LINES, sung(10.5, "Gumma", "nee", "padham", ""))[0]
    assert 12 <= last[3][0] < last[3][1] < 13 and in_order(last, 10, 14)


def test_a_line_that_was_not_heard_gets_no_times():
    assert wordtimes.time_words(LINES, sung(10.5, "tuck", "sit")) == [None] * 3
    assert wordtimes.time_words(LINES, []) == [None] * 3


def test_a_repeated_line_uses_its_own_singing():
    lines = [(10.0, "Banthipoola maale katti"), (13.0, "Banthipoola maale katti")]
    heard = sung(10.2, "Banthipoola", "maale", "katti") + sung(13.2, "Banthipoola", "maale", "katti")
    first, second = wordtimes.time_words(lines, heard)
    assert first[0][0] == 10.2 and second[0][0] == 13.2
    assert in_order(first, 10, 13) and in_order(second, 13, 23)


def test_a_song_with_a_wrong_language_label_is_heard_in_another_one(monkeypatch, tmp_path):
    import align
    import faster_whisper
    import voice

    right = sung(10.5, "Gumma", "nee", "padham", "mopaga") + sung(14.2, "Yamma", "naa", "lokam", "marele")
    monkeypatch.setattr(voice, "get_model", lambda: None)
    monkeypatch.setattr(faster_whisper, "decode_audio", lambda path: [])
    monkeypatch.setattr(align, "likely_languages", lambda audio, model: ["ta", "te"])
    monkeypatch.setattr(align, "listen", lambda audio, code, model: right if code == "te" else [])
    assert all(wordtimes.listen(tmp_path, LINES, "Tamil")[:2])


def test_words_stay_inside_their_line():
    first = wordtimes.time_words(LINES, sung(9.6, "Gumma", "nee", "padham", "mopaga", each=1.3))[0]
    assert in_order(first, 10, 13.85)
