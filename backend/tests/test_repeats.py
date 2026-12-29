"""Finding where a line is sung again by its sound. No model is loaded: the sounds are made up."""
import numpy as np
import pytest

import joint
import repeats
import sections
from test_joint import LINES

FPS = repeats.FPS
SOUNDS = np.random.default_rng(1)


def smooth(seconds, way=SOUNDS):
    """Sounds that change from one moment to the next, like singing."""
    steps = way.normal(size=(int(seconds * FPS) // 5 + 2, repeats.SIZE))
    return np.repeat(steps, 5, axis=0)[: int(seconds * FPS)]


def song(length, sung):
    """Sounds of a song with the given (time, sounds)."""
    rows = smooth(length)
    for at, line in sung:
        rows[int(at * FPS) : int(at * FPS) + len(line)] = line
    rows = rows + 0.3 * SOUNDS.normal(size=rows.shape)
    return (rows / np.linalg.norm(rows, axis=1, keepdims=True)).astype(np.float16)


CHORUS, VERSE = smooth(3), smooth(3)
SHOWN, ENDS = [(10.0, LINES[0]), (14.0, LINES[1])], [13.0, 17.0]


def test_a_line_that_is_sung_again_is_found_without_words():
    rows = song(60, [(10, CHORUS), (14, VERSE), (30, CHORUS), (33.2, CHORUS)])
    found = repeats.find(SHOWN, ENDS, [0, 1], rows)
    assert [text for _, text in found] == [LINES[0]] * 2
    assert abs(found[0][0] - 30) < 0.2 and abs(found[1][0] - 33.2) < 0.2


def test_a_slower_repeat_is_found():
    rows = song(60, [(10, CHORUS), (30, np.repeat(CHORUS, [1, 1, 1, 2] * 18 + [1] * 3, axis=0))])
    found = repeats.find(SHOWN, ENDS, [0], rows)
    assert [text for _, text in found] == [LINES[0]] and abs(found[0][0] - 30) < 0.2


def test_nothing_is_found_where_nothing_repeats_or_a_line_is_shown_already():
    assert repeats.find(SHOWN, ENDS, [0, 1], song(60, [(10, CHORUS), (14, VERSE)])) == []
    twice = [(10.0, LINES[0]), (14.0, LINES[0])]
    assert repeats.find(twice, ENDS, [0, 1], song(60, [(10, CHORUS), (14, CHORUS)])) == []


def test_a_line_that_nobody_heard_is_not_searched_for_unless_it_sounds_like_a_known_one():
    rows = song(60, [(10, CHORUS), (14, VERSE), (30, CHORUS)])
    assert repeats.find(SHOWN, ENDS, [1], rows) == []


@pytest.mark.parametrize("talk, shown", [([0.8] * 40, 3), ([0.0] * 40, 2), (None, 2)])
def test_repeats_are_shown_only_where_somebody_sings(talk, shown):
    rows = song(60, [(10, CHORUS), (14, VERSE), (30, CHORUS)])
    words = [(at + 0.7 * i, at + 0.7 * i + 0.6, w, 0.9) for at, text in SHOWN for i, w in enumerate(text.split())]
    found = {"words": words, "sung": None, "talk": talk, "sounds": rows}
    done = sections.compare([], SHOWN, {text for _, text in SHOWN}, found, 60.0, "")
    assert len(done.lines) == shown and done.written == []


def test_the_sounds_of_a_song_are_made_once(monkeypatch, tmp_path):
    import faster_whisper

    made, freed = [], []
    monkeypatch.setattr(faster_whisper, "decode_audio", lambda path: np.zeros(10))
    monkeypatch.setattr(joint.voice, "lyrics_model", lambda name: "model")
    monkeypatch.setattr(joint.voice, "forget_model", freed.append)
    monkeypatch.setattr(repeats, "listen", lambda voices, model: made.append(model) or np.ones((5, 3), np.float16))
    kept = tmp_path / "song.json"
    assert joint._sounds(kept) is None and not made  # no voices
    kept.with_suffix(".flac").write_bytes(b"x")
    assert joint._sounds(kept).shape == joint._sounds(kept).shape == (5, 3)
    assert made == ["model"] and len(freed) == 1
    kept.with_suffix(".npy").unlink()
    monkeypatch.setattr(repeats, "listen", lambda *a: 1 / 0)
    assert joint._sounds(kept) is None  # the lyrics are still made


def test_a_line_after_the_end_of_the_sound_is_passed_over():
    rows = song(40, [(10, CHORUS), (14, VERSE), (25, CHORUS)])
    lines, ends = [*SHOWN, (45.0, LINES[2])], [*ENDS, 48.0]
    assert repeats.find(lines, ends, [0, 1], rows) == repeats.find(SHOWN, ENDS, [0, 1], rows)
