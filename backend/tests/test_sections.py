"""Placing LRCLIB's lines in another version of a song, and writing what they leave out. No model is loaded."""
import pytest

import hear
import sections
import talk
import untimed
from test_joint import LINES as SHORT

LINES = [*SHORT, *untimed.split("""Oohala pallaki ekkina chinnadi
Aakasa veedhilo aadina jaabili
Kondala konalu daatina selayeru
Bangaru kalalanu panchina vekuva""")]
EXTRA = ["Enduko emo gunde jhallumannadi", "Inkoka charanam ippude modalu"]
GIVEN = [(4.0 * n, line) for n, line in enumerate(LINES)]


def sung(lines, start, every=4.0):
    """Words as they would be heard, with one letter wrong in each line."""
    out = []
    for n, line in enumerate(lines):
        for i, word in enumerate(line.replace("l", "r", 1).split()):
            out.append((start + n * every + i * 0.7, start + n * every + i * 0.7 + 0.6, word, 0.9))
    return out


def placed(words, length=200.0, voice=None):
    return {n: at for at, n in sections.place(GIVEN, words, length, voice).lines}


def test_lines_after_an_added_part_are_later_and_those_before_it_are_not():
    found = placed(sung(LINES[:6], 3.0) + sung(LINES[6:], 3.0 + 24 + 30))
    assert list(found) == list(range(12))
    assert all(abs(at - (3 + 4 * n + (30 if n > 5 else 0))) < 0.5 for n, at in found.items())


def test_a_part_that_the_song_lacks_is_left_out():
    found = placed(sung(LINES[:4], 3.0) + sung(LINES[8:], 19.0), length=36.0)
    assert list(found) == [0, 1, 2, 3, 8, 9, 10, 11]


def test_lines_that_were_not_heard_keep_the_spacing_of_the_lyrics():
    given = [(at + (3 if n in (4, 5) else 0), line) for n, (at, line) in enumerate(GIVEN)]  # not evenly spaced
    words = [w for w in sung(LINES, 10.0) if not 25 <= w[0] < 34]
    found = {n: at for at, n in sections.place(given, words, 100.0, [(9.0, 60.0)]).lines}
    assert abs(found[4] - 29) < 0.5 and abs(found[5] - 33) < 0.5


def test_a_slightly_faster_version_is_followed():
    found = placed([(a * 0.95, b * 0.95, *rest) for a, b, *rest in sung(LINES, 10.0)])
    assert len(found) == 12 and all(abs(at - (10 + 4 * n) * 0.95) < 0.5 for n, at in found.items())


def test_a_repeated_line_goes_to_its_own_place():
    lines = [LINES[0], LINES[1], LINES[2], LINES[1], LINES[3], LINES[1], LINES[4], LINES[5]]
    words = [w for w in sung(lines, 10.0) if not 21 <= w[0] < 26]  # the second time wasn't heard
    found = sections.place([(4.0 * n, line) for n, line in enumerate(lines)], words, 100.0, [(9.0, 60.0)]).lines
    assert [n for _, n in found] == list(range(8)) and all(abs(at - (10 + 4 * n)) < 0.5 for at, n in found)


def test_nothing_is_placed_by_the_words_of_another_song():
    assert not sections.place(GIVEN, sung(EXTRA, 5.0), 100.0).lines


def write(words, is_sung=lambda a, b, own: True):
    lines = [(10.0, LINES[0]), (14.0, LINES[1]), (50.0, LINES[2])]
    return sections.missing(lines, [13.0, 17.0, 53.0], words, 60.0, lambda w: hear.to_lines(hear.tidy(w)), is_sung)


def test_missing_parts_are_written_in_the_lyrics_words_where_they_have_the_line():
    found = write(sung([LINES[0], EXTRA[0]], 25.0))
    assert [(text, only_heard) for _, text, only_heard in found][0] == (LINES[0], False)
    assert found[1][2] and abs(found[1][0] - 29) < 0.1


@pytest.mark.parametrize("words", [
    [],  # music only
    sung(["la la la la"], 25.0),
    [(a, b, w, 0.4) for a, b, w, _ in sung(EXTRA, 25.0)],  # too unclear
    sung([LINES[2]], 48.6),  # the next line itself, heard early
])
def test_nothing_is_written_where_no_clear_words_are_missing(words):
    assert write(words) == []


def test_singing_right_beside_the_lyrics_lines_is_written():
    lines = [(10.0, LINES[0]), (14.0, LINES[1]), (30.0, LINES[2])]
    words = sung([EXTRA[0], EXTRA[1]], 16.9)  # begins before the line in front of it seems to end
    found = sections.missing(lines, [13.0, 17.0, 33.0], words, 60.0, lambda w: hear.to_lines(hear.tidy(w)))
    assert found and abs(found[0][0] - 16.9) < 0.1 and all(only_heard for *_, only_heard in found)


def test_a_word_that_belongs_to_the_line_before_is_not_written_again():
    lines = [(10.0, LINES[0]), (14.0, LINES[1]), (30.0, LINES[2])]
    assert sections.missing(lines, [13.0, 17.0, 33.0], sung([LINES[1]], 14.0), 60.0, lambda w: hear.to_lines(hear.tidy(w))) == []


def test_a_repeat_that_is_misheard_like_the_first_time_is_shown_in_the_lyrics_words():
    line = "Redi ma lela ma ti ge ma lela"
    first = [(10.0 + 0.4 * i, 10.3 + 0.4 * i, w, 0.7) for i, w in enumerate("red bal lelo ma sigaret bal lelo".split())]
    again = [(at, at + 0.3, w, 0.4) for at, w in zip([25 + 0.4 * i for i in range(14)], "dekh bal lelo ma digaret bal lelo".split() * 2)]
    found = sections.missing([(10.0, line), (50.0, LINES[2])], [13.0, 53.0], first + again, 60.0, lambda w: hear.to_lines(hear.tidy(w)))
    assert [(text, only_heard) for _, text, only_heard in found] == [(line, False)] * 2
    assert abs(found[0][0] - 25) < 0.1 and abs(found[1][0] - 27.8) < 0.1
    spoken = sections.missing([(10.0, line), (50.0, LINES[2])], [13.0, 53.0], first + again, 60.0, lambda w: [], lambda a, b, own: False)
    assert spoken == []


def test_other_words_are_not_shown_as_a_line_that_was_misheard_as_them():
    line, other = "Kumbhasthala vichalan natarajan", "Thakka thakka thinu thakka thakka thinu"
    words = sung([other], 10.0) + sung([other], 25.0)
    found = sections.missing([(10.0, line), (50.0, LINES[2])], [13.0, 53.0], words, 60.0, lambda w: hear.to_lines(hear.tidy(w)))
    assert line not in [text for _, text, _ in found]


def test_lines_that_the_lyrics_have_need_less_to_count_as_sung():
    found = write(sung([LINES[0], EXTRA[0], EXTRA[1]], 25.0), lambda a, b, own: not own)
    assert [text for _, text, _ in found] == [LINES[0]]


def test_film_dialogue_is_not_written():
    scores = [0.8] * 8 + [0.01] * 8 + [0.8] * 10  # spoken from about 20 to 40 s
    assert write(sung(EXTRA, 25.0), lambda a, b, own: talk.is_sung(scores, a, b)) == []
    assert talk.is_sung(scores, 5.0, 12.0) and not talk.is_sung([], 5.0, 12.0)


def test_humming_beside_dialogue_is_not_written():
    words = [(20.0 + i, 20.8 + i, "aha", 0.5) for i in range(5)] + sung(EXTRA, 26.0)
    assert write(words, lambda a, b, own: a < 25) == []


def test_old_lines_stay_if_they_fit_the_singing_better():
    words = sung(LINES, 10.0)
    old = [(10 + 4 * n, line) for n, line in enumerate(LINES)]
    found = {"words": words, "sung": None, "talk": None}
    assert not sections.compare(GIVEN, old, None, found, 100.0, "").moved
    done = sections.compare(GIVEN, [(at + 9, line) for at, line in old], None, found, 100.0, "")
    assert done.moved and all(abs(a[0] - b[0]) < 0.5 for a, b in zip(done.lines, old)) and all(done.words)


def test_lines_that_were_only_heard_before_are_marked_or_left_out():
    words = sung([*LINES, *EXTRA], 10.0)
    old = [(10.0 + 4 * n, line) for n, line in enumerate([*LINES, *EXTRA])]
    found = {"words": words, "sung": None, "talk": [0.8] * 40}
    assert sections.compare([], old, set(LINES), found, 80.0, "").written == [12, 13]
    assert sections.compare([], old, set(LINES), {**found, "talk": [0.0] * 40}, 80.0, "").written == []


def test_a_line_does_not_claim_the_words_of_a_missing_line_after_it(monkeypatch):
    import wordtimes

    lines = [(10.0 + 4 * n, line) for n, line in enumerate(LINES)]
    words = sung(LINES, 10.0) + sung(LINES[:2], 62.0)  # the first two lines are sung again at the end
    real = wordtimes.time_words
    late = lambda shown, heard: [*real(shown, heard)[:-1], [(54.0, 70.0)]] if len(shown) == len(LINES) else real(shown, heard)  # noqa: E731
    monkeypatch.setattr(wordtimes, "time_words", late)
    done = sections.compare(lines, lines, None, {"words": words, "sung": None, "talk": [0.8] * 40}, 80.0, "")
    assert [text for _, text in done.lines[len(LINES):]] == LINES[:2] and done.written == []


def test_a_missing_line_may_be_the_same_as_the_line_after_it():
    lines = [(10.0, LINES[0]), (30.0, LINES[1])]
    words = sung([LINES[0]], 10.0) + sung([LINES[1]], 20.0) + sung([LINES[1]], 30.0)
    found = sections.missing(lines, [14.0, 33.0], words, 40.0, lambda w: hear.to_lines(hear.tidy(w)))
    assert found == [(20.0, LINES[1], False)]


def test_empty_lines_that_clear_the_screen_stay_where_nobody_sings():
    words = sung(LINES[:6], 10.0) + sung(LINES[6:], 60.0)
    given = sorted([(4.0 * n + (20 if n > 5 else 0), line) for n, line in enumerate(LINES)] + [(23.9, ""), (68.0, "")])
    done = sections.compare(given, [(1.0, LINES[0])], None, {"words": words, "sung": None, "talk": None}, 100.0, "")
    empty = [at for at, text in done.lines if not text]
    assert len(done.lines) == len(done.words) == 14 and 32.5 < empty[0] < 36 and empty[1] > 83
    assert sections._breaks([5.0, 9.5, 20.0], [(1.0, "a"), (10.0, "b")], [6.0, 13.0], 20.5) == [6.0]


def test_the_end_of_a_slowly_sung_line_is_not_taken_for_a_repeat():
    import repeats
    import test_repeats

    tail, start = test_repeats.smooth(2), test_repeats.smooth(3)
    rows = test_repeats.song(60, [(10, tail), (20, start), (23, tail)])
    lines = [(10.0, "Kyun ki tum hi ho"), (20.0, "Zindagi ab tum hi ho")]
    assert repeats.find(lines, [12.0, 25.0], [0, 1], rows) == []
    (at, text), = repeats.find(lines, [12.0, 22.0], [0, 1], rows)  # a repeat after a short line
    assert abs(at - 23) < 0.2 and text == "Kyun ki tum hi ho"
