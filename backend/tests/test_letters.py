"""Lyrics are spelled in English letters, never translated."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from letters import english_letters, has_indic  # noqa: E402


@pytest.mark.parametrize(
    "written, spelled",
    [
        ("తిన్నావా", "Thinnava"),
        ("నువ్వు నేను", "Nuvvu nenu"),
        ("చిన్న మాట", "Chinna mata"),
        ("కొత్త పాట", "Kottha pata"),
        ("వచ్చింది", "Vacchindi"),
        ("ప్రేమకోణం", "Premakonam"),
        ("సంబరం", "Sambaram"),
        ("నీ", "Nee"),
        ("तुम मेरे", "Tum mere"),
        ("धड़कन जानता", "Dhadkan jaanta"),
        ("मोहब्बत के लिए", "Mohabbat ke liye"),
        ("मैं दूर", "Main door"),
        ("ज़िंदगी", "Zindagi"),
        ("காதல்", "Kaadhal"),
        ("என்றும்", "Endrum"),
        ("காற்று", "Kaatru"),
        ("பாட்டு", "Paattu"),
        ("நெஞ்சம்", "Nenjam"),
        ("தங்கம்", "Thangam"),
        ("ਕਿੱਥੇ", "Kitthe"),
        ("ਰਾਤਾਂ ਲੰਬੀਆਂ", "Raataan lambiyaan"),
        ("హాయ్", "Haay"),
        ("Hey నాలా (oh yeah)", "Hey nala (oh yeah)"),
        ("Only English", "Only English"),
        ("", ""),
    ],
)
def test_words_are_spelled_as_they_sound(written, spelled):
    assert english_letters(written) == spelled


def test_sanskrit_keeps_its_final_a():
    assert english_letters("शिव", "Sanskrit") == "Shiva"


def test_nothing_is_left_in_an_indian_script():
    every = " ".join(chr(c) for c in range(0x0900, 0x0D80))
    assert not has_indic(english_letters(every))
