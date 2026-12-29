"""Telling sung and rapped parts of a song from spoken ones."""
import pytest

import talk


@pytest.mark.parametrize("voices, full, sung", [
    (0.8, 0.9, True),
    (0.8, 0.1, True),  # singing without instruments
    (0.1, 0.9, True),  # rap
    (0.0, 0.5, False),  # a film scene with music behind it
    (0.1, None, False),  # listened to before the full sound was judged too
])
def test_rap_is_sung_and_a_film_scene_is_not(voices, full, sung):
    assert talk.is_sung([voices] * 20, 20.0, 24.0, full and [full] * 20) is sung


def test_only_the_asked_part_counts():
    voices, full = [0.0] * 40, [0.9] * 20 + [0.4] * 20  # rap, and from 50 s on a scene
    assert talk.is_sung(voices, 20.0, 25.0, full) and not talk.is_sung(voices, 70.0, 75.0, full)
    assert not talk.is_sung(voices, 500.0, 505.0, full)


@pytest.mark.parametrize("voices, full, sung", [
    (0.8, 0.1, True),
    (0.12, 0.8, True),  # rap
    (0.0, 0.85, False),  # a film scene with loud music
    (0.29, 0.6, False),  # not musical enough, however the voices sound
])
def test_rap_must_be_clearer_where_only_the_words_heard_speak_for_it(voices, full, sung):
    assert talk.is_sung([voices] * 20, 20.0, 24.0, [full] * 20, own=True) is sung
