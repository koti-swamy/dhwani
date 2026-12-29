from pathlib import Path
import pytest
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import indic


def said(text, start=0.0, each=0.5):
    return [(round(start + i * each, 2), round(start + (i + 0.9) * each, 2), w, 0.9) for i, w in enumerate(text.split())]


TELUGU = said("నువ్వు నా మాట విని", 0)
ENGLISH = said("ఐ వాంట్ యూ టు స్టే", 3)
AFTER = said("నీ కళ్ళు నా లోకమే", 7)
SONG = TELUGU + ENGLISH + AFTER


def text(words):
    return " ".join(w[2] for w in words)


def test_filler_over_music_is_thrown_out_but_not_short_or_varied_singing():
    assert indic.made_up(["ఓ"] * 500, 28)
    assert indic.made_up(["అయ్యో"], 20)
    assert not indic.made_up(["మోనికా", "మోనికా"], 3)
    assert not indic.made_up("నువ్వు నా మాట విని".split(), 20)


def test_only_the_phrase_sung_in_english_is_marked():
    sure = lambda a, b: 0.99 if 2.9 <= a and b <= 5.6 else 0.01
    assert indic.english_parts(SONG, sure, [(0, 10)]) == [(4, 9)]
    assert indic.english_parts(SONG, lambda a, b: 0.01, [(0, 10)]) == []


def test_a_telugu_phrase_in_an_english_piece_stays_telugu():
    sure = lambda a, b: 0.99 if b - a > 9 or 2.9 <= a and b <= 5.6 else 0.01
    assert indic.english_parts(SONG, sure, [(0, 10)]) == [(4, 9)]


def test_english_replaces_what_sounds_the_same():
    new = said("I want you to stay", 3)
    assert text(indic.replace(SONG, [((4, 9), [new])])) == f"{text(TELUGU)} I want you to stay {text(AFTER)}"


def test_a_word_of_the_songs_own_language_at_the_edge_stays():
    new = said("I want you to stay", 3)
    assert text(indic.replace(SONG, [((3, 9), [new])])) == f"{text(TELUGU)} I want you to stay {text(AFTER)}"


def test_invented_english_is_not_used():
    invented = said("Thanks for watching my brother", 3)
    assert indic.replace(SONG, [((4, 9), [invented, []])]) == SONG


def test_the_second_version_is_used_when_the_first_is_wrong():
    out = indic.replace(SONG, [((4, 9), [said("Thanks for watching"), said("I want you to stay", 3)])])
    assert "I want you to stay" in text(out) and "Thanks" not in text(out)


def test_apostrophes_are_put_back():
    assert text(indic.apostrophes(said("don t go you ll see it s t"))) == "don't go you'll see it's t"


def test_whisper_writes_the_english_parts_at_their_place_in_the_song():
    asked = []

    def transcribe(audio, **options):
        asked.append((len(audio), options["language"]))
        words = [SimpleNamespace(start=0.2 + i / 2, end=0.6 + i / 2, word=f" {w}", probability=0.9) for i, w in enumerate("I want you to stay".split())]
        return [SimpleNamespace(words=words)], None

    found = {"words": [list(w) for w in SONG], "english": [[[4, 9], []]]}
    out = indic.finish([0.0] * 160000, found, SimpleNamespace(transcribe=transcribe))
    assert "I want you to stay" in text(out)
    assert next(w[0] for w in out if w[2] == "I") == 3.0
    assert len(asked) == 1 and asked[0][1] == "en"


def test_whisper_is_not_believed_when_unsure():
    words = [SimpleNamespace(start=i / 2, end=i / 2 + 0.4, word=f" {w}", probability=0.44) for i, w in enumerate("I want you to stay".split())]
    whisper = SimpleNamespace(transcribe=lambda audio, **options: ([SimpleNamespace(words=words)], None))
    assert indic.finish([0.0] * 160000, {"words": SONG, "english": [[[4, 9], []]]}, whisper) == SONG


def test_a_wrong_language_label_is_corrected_only_when_it_is_clear():
    telugu, mixed = {"te": 0.95, "kn": 0.03}, {"te": 0.5, "ta": 0.45}
    assert indic.sung_language("ta", [telugu] * 5) == "te"
    assert indic.sung_language("ta", [mixed] * 5) == "ta"
    assert indic.sung_language("te", [{"en": 0.99}] * 5) == "te"
    assert indic.sung_language("hi", [{"mr": 0.9}] * 5) == "hi"  # Hindi is often taken for Marathi
    assert indic.sung_language("ta", [{"mr": 0.9}] * 6) == "ta"  # a chant
    assert indic.sung_language("ta", [{"gu": 0.9}] * 2) == "ta"  # too short to tell
    assert indic.sung_language(None, [telugu, {"en": 1.0}]) == "te"


def test_a_part_is_written_in_its_own_language_only_when_far_apart():
    assert indic.part_languages("te", {"mr": 0.87, "hi": 0.1}) == ["mr", "hi"]
    assert indic.part_languages("te", {"hi": 0.9}) == ["hi"]
    assert indic.part_languages("te", {"mr": 0.4, "te": 0.5}) == ["te"]
    assert indic.part_languages("te", {"kn": 0.99}) == ["te"]
    assert indic.part_languages("te", {"bn": 0.98}) == ["te"]
    assert indic.part_languages("hi", {"te": 0.95}) == ["te"]
    assert indic.part_languages("hi", {"mr": 0.95}) == ["hi"]
    assert indic.part_languages("sa", {"kn": 1.0}) == ["sa"]


def test_parts_hold_only_singing_and_are_short():
    np = __import__("numpy")
    voices = np.zeros(16000 * 70, "float32")
    voices[16000 * 10 : 16000 * 18] = 0.1
    voices[16000 * 30 : 16000 * 60] = 0.1
    voices[16000 * 43 : int(16000 * 43.2)] = 0.01  # a breath
    parts = indic.sung_parts(voices)
    assert [round(a) for a, _ in parts][:3] == [10, 30, 43]
    assert all(b - a <= 15.5 for a, b in parts) and round(parts[-1][1]) == 60
    assert indic.sung_parts(np.zeros(16000 * 5, "float32")) == []


def test_long_words_count_more_for_certainty():
    assert round(indic.certainty([(0, 1, "aaaa", 1.0), (1, 2, "bb", 0.4)]), 3) == 0.8
    assert indic.certainty([]) == 0.0


def test_a_chant_of_two_words_is_kept_where_somebody_sings():
    chant = "हरे कृष्ण हरे कृष्ण कृष्ण कृष्ण हरे हरे".split()
    assert indic.made_up(chant, 15) and not indic.made_up(chant, 15, voices=True)
    assert indic.made_up(["ఓకే"], 0.7, voices=True)
    assert indic.made_up(["ఓ"] * 40, 15, voices=True)


def test_fewer_parts_are_written_at_once_when_the_graphics_card_is_nearly_full(monkeypatch):
    import sys
    import types

    limits, tried = [], []

    class Full(Exception):
        pass

    cuda = types.SimpleNamespace(
        OutOfMemoryError=Full, mem_get_info=lambda: (1.0, 4.0), memory_reserved=lambda: 2.0, empty_cache=lambda: None,
        set_per_process_memory_fraction=limits.append,
    )
    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace(cuda=cuda))

    def together(aligner, jobs):
        tried.append(len(jobs))
        if len(jobs) > 2:
            raise Full
        return [code * 10 for _, code in jobs]

    monkeypatch.setattr(indic, "together", together)
    monkeypatch.setattr(indic, "_too_much", float("inf"))
    jobs = [([[0.0] * 10], n) for n in (1, 2, 3, 4, 5)]
    assert indic._together(None, jobs) == [10, 20, 30, 40, 50]
    assert tried == [5, 2, 3, 1, 2]
    tried.clear()
    assert indic._together(None, jobs) == [10, 20, 30, 40, 50]
    assert tried == [2, 1, 2]  # what didn't fit isn't tried again
    assert abs(limits[0] - (0.75 - indic.SPARE)) < 1e-9 and limits[-1] == 1.0  # nothing else is limited


def test_several_songs_are_separated_first_and_one_bad_song_does_not_stop_the_others(monkeypatch, tmp_path, capsys):
    import json
    import sys
    import types

    def module(name, **values):
        made = types.ModuleType(name)
        made.__dict__.update(values)
        monkeypatch.setitem(sys.modules, name, made)
        return made

    done = []
    cuda = types.SimpleNamespace(is_available=lambda: True, mem_get_info=lambda: (4e9, 4e9), empty_cache=lambda: None)
    module("torch", cuda=cuda)
    module("transformers"), module("transformers.generation")
    sys.modules["transformers"].generation = sys.modules["transformers.generation"]
    sys.modules["transformers.generation"].utils = module("transformers.generation.utils")
    module("voice", _patch_pyav_19=lambda: None)
    module("faster_whisper", decode_audio=lambda source: source)
    module("talk", folder=lambda: True, Talk=lambda: types.SimpleNamespace(listen=lambda voices, full: ([0.9], [0.8])))
    module("attention_timestamps", AttentionAligner=types.SimpleNamespace(from_pretrained=lambda path: done.append("model") or "model"))
    monkeypatch.setattr(indic, "folder", lambda: tmp_path)
    monkeypatch.setattr(indic, "kept", lambda source: tmp_path / source)
    monkeypatch.setattr(indic, "_keep", lambda source, voices: None)
    monkeypatch.setattr(indic, "sung_parts", lambda voices, most=0: [(1.0, 2.0)])
    monkeypatch.setattr(indic, "hear", lambda aligner, audio, language, voices: done.append("hear " + voices) or {"words": [voices]})

    def separate(source):
        if source == "bad":
            raise ValueError("no sound")
        done.append(source)
        return source

    monkeypatch.setattr(indic, "separate", separate)
    monkeypatch.setattr(sys, "path", list(sys.path))
    (tmp_path / "old.heard").write_text("{}")
    indic.main([("a", "te"), ("bad", None), ("old", "te"), ("b", None)], ahead=True)
    assert done == ["a", "b", "model", "hear a", "hear b"]
    assert json.loads((tmp_path / "b.heard").read_text("utf-8")) == {"words": ["b"], "sung": [[1.0, 2.0]], "talk": [0.9], "music": [0.8], "label": None, "version": indic.VERSION}
    out = capsys.readouterr()
    assert out.out.strip() == "null" and "bad: ValueError: no sound" in out.err and not (tmp_path / "bad.heard").exists()
    indic.main([("a", "te")])
    assert json.loads(capsys.readouterr().out)["words"] == ["a"]
    with pytest.raises(ValueError):
        indic.main([("bad", None)])
