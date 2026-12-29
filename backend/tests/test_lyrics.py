"""Lyrics search, singing check and cutting. Uses made-up songs and a fake LRCLIB; never the real library."""
import subprocess
import sys
from pathlib import Path

import httpx
import numpy as np
import pytest
from mutagen.mp3 import MP3

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import align  # noqa: E402
import lyrics  # noqa: E402
import trim  # noqa: E402

SYLLABLES = "ka mi tu re so pa ni lu ve go sha ti mu ra ke lo pi nu".split()


def made_up(count, seed=1, start=20.0, gap=5.0):
    rng = np.random.default_rng(seed)
    return [(start + i * gap, " ".join("".join(rng.choice(SYLLABLES, 3)) for _ in range(4))) for i in range(count)]


def sing(lines, shift=lambda t: 0.0):
    """Words as Whisper would hear them; shift returns None for a line that isn't sung."""
    words = []
    for at, text in lines:
        by = shift(at)
        if by is not None:
            words += [(at + by + i * 0.8, at + by + i * 0.8 + 0.7, w) for i, w in enumerate(text.split())]
    return sorted(words)


LINES = made_up(30)  # 20 s to 165 s
LENGTH = 180.0


def check(shift, length=LENGTH, lines=LINES):
    return align.match(lines, sing(lines, shift), length, LENGTH)


def test_a_song_that_fits():
    found = check(lambda t: 0.4)
    assert found.right_lyrics and found.agree == 30 and not found.extra and not found.missing


def test_extra_part_at_the_start_and_end():
    assert check(lambda t: 11, LENGTH + 11).extra == [(0.0, 11, "start")]
    assert check(lambda t: 0, LENGTH + 15).extra == [(LENGTH, LENGTH + 15, "end")]


def test_late_start_with_the_ending_missing():
    found = check(lambda t: 11 if t < 140 else None, 150)
    assert found.extra == [(0.0, 11, "start")] and found.missing == [("end", 41)]


def test_the_version_that_explains_the_length_is_picked():
    words = sing(LINES, lambda t: 11)
    match = lambda length: align.match(LINES, words, LENGTH + 11, length)  # noqa: E731
    found = [("longer", match(LENGTH + 11)), ("exact", match(LENGTH)), ("typed", match(LENGTH))]
    assert align.pick(found)[0] == "exact"
    assert align.pick(found, lambda r: r == "typed")[0] == "typed"
    assert align.pick([("wrong", align.match(made_up(30, seed=2), words, LENGTH, LENGTH))]) is None


def test_early_start_is_never_a_cut():
    found = check(lambda t: -18, LENGTH - 18)
    assert found.missing == [("start", 18)] and not found.extra


def test_extra_part_in_the_middle():
    found = check(lambda t: 0 if t < 90 else 12, LENGTH + 12)
    [(start, end, where)] = found.extra
    assert where == "middle" and end - start == pytest.approx(12, abs=0.1) and 85 <= start <= 91


def test_talking_in_the_middle_is_told_apart_from_a_half_heard_line():
    # Lines sung at 90 and 95 s are not recognised after 12 s of talking that starts at 90 s
    words = sing(LINES, lambda t: 0 if t < 90 else 12)
    words = [w for w in words if not 101 < w[0] < 110]
    words += [(90.2 + i, 90.9 + i, w) for i, w in enumerate("hello what are you doing over there my friend".split())]
    words += [(102.0, 102.7, LINES[14][1].split()[0]), (107.0, 107.7, LINES[15][1].split()[0])]
    found = align.match(LINES, sorted(words), LENGTH + 12, LENGTH)
    [(start, end, _)] = found.extra
    assert start == pytest.approx(90, abs=0.3) and end == pytest.approx(102, abs=0.3)
    assert (102, LINES[14][1]) in align.place(LINES, found, LENGTH + 12)


def test_a_wrong_length_on_the_record_never_causes_a_cut():
    found = align.match(LINES, sing(LINES, lambda t: 0 if t < 130 else None), 150, 120)
    assert found.right_lyrics and not found.extra


def test_lines_that_nobody_sings_at_the_end_are_hidden():
    words = sing(LINES, lambda t: 0 if t < 130 else None)
    shown = align.place(LINES, align.match(LINES, words, 175, LENGTH), 175, words)
    assert [t for t, _ in shown] == [t for t, _ in LINES if t < 130]


def test_a_short_last_chorus_after_a_missing_part_is_shown():
    words = sing(LINES, lambda t: 0 if t < 70 else -60 if t in (140, 145) else None)
    found = align.match(LINES, words, 100, LENGTH)
    shown = align.place(LINES, found, 100, words)
    assert [t for t, _ in shown] == [*(t for t, _ in LINES if t < 70), 80, 85]


def test_missing_part_in_the_middle_hides_its_lines():
    found = check(lambda t: 0 if t < 70 else None if t < 100 else -30, LENGTH - 30)
    assert found.missing == [("middle", 30)] and not found.extra
    shown = align.place(LINES, found, LENGTH - 30)
    assert len(shown) == 24 and [t for t, _ in shown] == sorted(t for t, _ in shown)


def test_a_wrong_language_label_is_found_out(monkeypatch):
    clear, garbled = sing(LINES), sing(LINES[:9]) + sing([(t, "zz") for t, _ in LINES[9:]])
    asked = []

    def listen(audio, language, model):
        asked.append(language)
        return clear if language == "ta" else garbled

    monkeypatch.setattr(align, "listen", listen)
    monkeypatch.setattr(align, "likely_languages", lambda audio, model: ["ta", "te"])
    monkeypatch.setattr(align, "find_talk", lambda audio, language, model, lines, found, words, length: words)
    records = [("record", LINES, LENGTH)]
    assert align.check_song(None, "Telugu", LENGTH, records, None)[1].agree == 30 and asked == ["te", "ta"]
    asked.clear()
    assert align.check_song(None, "Tamil", LENGTH, records, None)[1].agree == 30 and asked == ["ta"]
    assert align.check_song(None, "Tamil", LENGTH, [("wrong", made_up(30, seed=2), LENGTH)], None)[:2] == (None, None)


def test_repeated_chorus_does_not_invent_a_shift():
    chorus = [text for _, text in made_up(4, seed=9)]
    lines = [(t, chorus[i % 10] if i % 10 < 4 else text) for i, (t, text) in enumerate(LINES)]
    found = check(lambda t: 0, lines=lines)
    assert len(found.runs) == 1 and found.runs[0].shift == 0


def test_another_songs_lyrics_are_refused():
    found = align.match(made_up(30, seed=2), sing(LINES), LENGTH, LENGTH)
    assert not found.right_lyrics and not found.extra
    assert not align.match(LINES, [], LENGTH, LENGTH).right_lyrics


def records(*rows):
    return [{"id": i, "trackName": t, "artistName": a, "albumName": m, "duration": d, "syncedLyrics": f"[00:01.00] {i}"}
            for i, (t, a, m, d) in enumerate(rows, 1)]


@pytest.fixture()
def no_pause(monkeypatch):
    monkeypatch.setattr(lyrics, "PAUSE", 0)
    monkeypatch.setattr(lyrics, "_next_request", 0.0)


def test_only_title_artist_and_film_are_sent(no_pause):
    sent = []

    def answer(request):
        sent.append(request)
        return httpx.Response(200, json=records(("Gumma", "A", "B", 200)))

    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        found = lyrics.search('Gumma (From "Film") | Full Video', "Singer", "Film", client)
        lyrics.search("Gumma", "Various Artists", "", client)
    assert len(found) == 1
    assert [dict(r.url.params) for r in sent] == [
        {"track_name": "Gumma"}, {"track_name": "Gumma", "album_name": "Film"}, {"track_name": "Gumma", "artist_name": "Singer"},
        {"track_name": "Gumma"},
    ]
    assert {r.headers["user-agent"] for r in sent} == {"LocalMusicPlayer/1.0"}


@pytest.mark.parametrize("title,names", [
    ("Awaara - Chiru Chiru Video", ["Awaara - Chiru Chiru", "Awaara", "Chiru Chiru"]),
    ("Golden Sparrow - Video Song", ["Golden Sparrow"]),
    ("3 (Telugu) - Kannuladha Video", ["3 - Kannuladha", "Kannuladha"]),
    ("Abrar’s Entry | Jamal Kudu", ["Abrar’s Entry", "Jamal Kudu"]),
    ("Raataan Lambiyan (From \"Shershaah\")", ["Raataan Lambiyan"]),
    ("Bommani Geesthey Video Song 4K", ["Bommani Geesthey"]),
    ("Boom Boom - From \"Dude (Telugu)\"", ["Boom Boom"]), ("", [])])
def test_song_names_in_video_titles(title, names):
    assert lyrics.song_names(title) == names


def test_a_shorter_title_is_accepted_but_comes_after_an_exact_one():
    rows = [{"id": i, "trackName": t, "syncedLyrics": f"[00:01.00]{i}", "duration": 200}
            for i, t in enumerate(["Aww Tuzo Mogh Kortha", "Aww Tuzo", "Gumma"])]
    assert [r["id"] for r in lyrics.shortlist(rows, "Aww Tuzo", "", "", 200)] == [1, 0]


def test_the_film_in_a_video_title_picks_the_right_song():
    text = "[00:01.00]a"
    rows = [{"id": i, "trackName": t, "albumName": f, "artistName": "", "syncedLyrics": f"{text}{i}", "duration": 200}
            for i, (t, f) in enumerate([("Awaara", "Old"), ("Chiru Chiru", "Other"), ("Chiru Chiru", "Awaara")])]
    assert lyrics.shortlist(rows, "Awaara - Chiru Chiru Video", "", "", 200)[0]["id"] == 2


def test_waits_as_long_as_lrclib_asks(no_pause):
    busy = httpx.MockTransport(lambda r: httpx.Response(429, headers={"Retry-After": "40"}, json={}))
    with httpx.Client(transport=busy) as client, pytest.raises(lyrics.LyricsUnavailable) as problem:
        lyrics.search("Gumma", client=client)
    assert problem.value.retry_after >= 40 and lyrics._next_request - lyrics.time.monotonic() > 39


def test_shortlist_tolerates_a_wrong_artist_and_length():
    found = records(("Other Song", "X", "Film", 200), ("Gumaa", "Someone Else", "", 260), ("Gumma", "Someone Else", "Film", 230))
    assert [r["id"] for r in lyrics.shortlist(found, "Gumma", "Composer", "Film", 200)] == [3, 2]


def test_reading_timed_lyrics():
    text = "[ar:X]\n[offset:+500]\n[00:10.50][01:00.5] Again\n[00:05]First <00:06.00>word\nno time\n[00:20.00]"
    assert lyrics.parse_lrc(text) == [(4.5, "First word"), (10.0, "Again"), (19.5, ""), (60.0, "Again")]


class Whisper:
    """Hears `spoken` = [(start, word, probability)] in whichever part it is given. Audio is its own clock."""

    def __init__(self, spoken):
        self.spoken = spoken

    def transcribe(self, part, **options):
        from types import SimpleNamespace as NS

        start, end = part[0] / 16000, part[-1] / 16000
        words = [NS(start=t - start, end=t - start + 0.4, word=w, probability=p) for t, w, p in self.spoken if start <= t < end]
        return [NS(words=words)], None


def talk(spoken, shift=lambda t: 0.0):
    found = align.match(LINES, sing(LINES, shift), LENGTH, LENGTH)
    align.find_talk(np.arange(int(LENGTH * 16000)), "te", Whisper(spoken), LINES, found, sing(LINES, shift), LENGTH)
    return found.extra


SPEECH = "hello where are you going today my old friend".split()


def test_talking_before_the_song_is_an_extra_part():
    [(start, end, where)] = talk([(4 + i * 0.5, w, 0.95) for i, w in enumerate(SPEECH)])
    assert (start, where) == (0, "start") and end == pytest.approx(8.7, abs=0.1)


def test_words_the_lyrics_leave_out_are_never_cut_from_the_middle_or_end():
    gap = lambda t: None if 80 <= t < 110 else 0  # noqa: E731
    assert talk([(90 + i * 0.5, w, 0.95) for i, w in enumerate(SPEECH)], gap) == []  # may be a verse
    assert talk([(LENGTH - 6 + i * 0.5, w, 0.95) for i, w in enumerate(SPEECH)]) == []


@pytest.mark.parametrize("where,heard,sure,cut", [
    ("middle", SPEECH, 0.95, True),  # the lyrics jump here, so it is extra
    ("middle", LINES[3][1].split(), 0.95, False),  # a repeated line
    ("start", LINES[3][1].split(), 0.95, False),
    ("middle", LINES[3][1].split(), 0.3, False),  # a repeated line that is hard to hear
    ("start", SPEECH, 0.95, True),
    ("end", SPEECH, 0.95, False),  # singing that the lyrics leave out
    ("end", SPEECH, 0.3, True),  # music, words only guessed
    ("end", ["la"] * 9, 0.95, True),
    ("end", [], 0.95, True)])
def test_sung_parts_are_not_cut(where, heard, sure, cut):
    found = align.match(LINES, sing(LINES), LENGTH, LENGTH)
    found.extra = [(40.0, 52.0, where)]
    align.keep_singing(np.arange(int(LENGTH * 16000)), "te", Whisper([(41 + i * 0.5, w, sure) for i, w in enumerate(heard)]), LINES, found)
    assert bool(found.extra) == cut


def test_a_sung_line_is_found_even_if_whisper_gets_stuck():
    """It may repeat one sound from one moment on, and hear the line when it starts 0.2 s later."""
    line = [(41 + i * 0.5, w, 0.95) for i, w in enumerate(LINES[3][1].split())]

    class Stuck:
        def __init__(self, good_start):
            self.good_start = good_start

        def transcribe(self, audio, **options):
            stuck = [(41 + i * 0.5, "ka", 0.95) for i in range(12)]
            return Whisper(line if abs(audio[0] / 16000 - self.good_start) < 0.01 else stuck).transcribe(audio, **options)

    def cut(good_start, words=(), where="middle", heard=LINES[3][1].split()):
        line[:] = [(41 + i * 0.5, w, 0.95) for i, w in enumerate(heard)]
        found = align.match(LINES, sing(LINES), LENGTH, LENGTH)
        found.extra = [(40.0, 52.0, where)]
        align.keep_singing(np.arange(int(LENGTH * 16000)), "te", Stuck(good_start), LINES, found, words)
        return bool(found.extra)

    assert not cut(40.2)
    assert not cut(40.2, where="end", heard=SPEECH)  # an ending the lyrics leave out
    assert cut(99)  # never heard
    assert not cut(99, [(41 + i * 0.5, 41.4 + i * 0.5, w) for i, w in enumerate(LINES[3][1].split())])  # heard before


def test_music_is_not_mistaken_for_talking():
    assert talk([]) == []
    assert talk([(4 + i, "naan", 0.95) for i in range(9)]) == []  # one word over and over
    assert talk([(4 + i * 0.5, w, 0.4) for i, w in enumerate(SPEECH)]) == []  # only a guess
    assert talk([(4 + i * 0.5, w, 0.95) for i, w in enumerate((LINES[3][1] + " " + LINES[4][1]).split())]) == []  # sung early


@pytest.fixture(scope="module")
def tone(tmp_path_factory):
    """A 40 s MP3 whose pitch says where in the song you are: 200 Hz + 20 Hz for each second."""
    path = tmp_path_factory.mktemp("trim") / "it's a tone.mp3"
    exe = Path(trim.ffmpeg_dir()) / "ffmpeg"
    subprocess.run([str(exe), "-v", "error", "-f", "lavfi", "-i", "aevalsrc='0.4*sin(2*PI*(200*t+10*t*t))':d=40:s=44100",
                    "-b:a", "192k", str(path)], check=True)
    return path


def heard_at(path, at):
    """Which second of the original is playing at `at`."""
    done = trim._run("ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "8000", "-f", "f32le", "-")
    sound = np.frombuffer(done.stdout, dtype=np.float32)[int((at - 0.1) * 8000) : int((at + 0.1) * 8000)]
    power = np.abs(np.fft.rfft(sound * np.hanning(len(sound)), 32768))
    return (power.argmax() * 8000 / 32768 - 200) / 20


@pytest.mark.parametrize("cuts", [[(0, 5)], [(33, 40)], [(12, 18)], [(0, 3), (10, 14), (36, 40)]])
def test_cuts_land_where_asked_and_leave_the_original_alone(tone, tmp_path, cuts):
    before = tone.read_bytes()
    made = tmp_path / "edited.mp3"
    exact = trim.make_copy(tone, made, cuts)
    assert MP3(str(made)).info.length == pytest.approx(40 - sum(b - a for a, b in cuts), abs=0.15)
    for at in (1, 4, 7, 11, 15, 20, 25, 30, 35, 39):
        now = trim.after_cuts(at, exact)
        assert (now is None) == any(a <= at < b for a, b in cuts)
        if now is not None and all(abs(at - edge) > 0.3 for cut in cuts for edge in cut):
            assert heard_at(made, now) == pytest.approx(at, abs=0.1)
    assert tone.read_bytes() == before


def test_a_copy_never_replaces_its_source(tone):
    with pytest.raises(trim.TrimProblem):
        trim.make_copy(tone, tone, [(0, 5)])
    with pytest.raises(trim.TrimProblem):
        trim.make_copy(tone, tone.with_name("x.mp3"), [(0, 40)])


def planned(monkeypatch, found, length):
    monkeypatch.setattr(trim, "_quietest", lambda path, at, low, high: at)
    monkeypatch.setattr(trim, "_loudness", lambda path, a, b: (a, np.ones(int((b - a) * 100))))
    return trim.plan(Path("x"), found, LINES, length)


def test_only_safe_cuts_are_automatic(monkeypatch):
    [cut] = planned(monkeypatch, check(lambda t: 11, LENGTH + 11), LENGTH + 11)
    assert cut.automatic and (cut.start, cut.end) == (0, 11)
    [cut] = planned(monkeypatch, check(lambda t: 0 if t < 90 else 12, LENGTH + 12), LENGTH + 12)
    assert cut.automatic
    assert not any(cut.start - 0.2 < t < cut.end - 0.2 for t in [t + (12 if t >= 90 else 0) for t, _ in LINES])
    [cut] = planned(monkeypatch, check(lambda t: 70, LENGTH + 70), LENGTH + 70)
    assert not cut.automatic  # more than a quarter of the song


def test_a_new_song_is_prepared_without_help(monkeypatch, tone, tmp_path):
    import faster_whisper
    import prepare

    lines = [(t / 5, text) for t, text in made_up(30, start=5.0)]  # 1 s to 30 s
    words = [(t + 6, t + 6.5, text.replace(" ", "")) for t, text in lines]
    record = {"id": 7, "syncedLyrics": "\n".join(f"[00:{t:05.2f}]{x}" for t, x in lines), "duration": 34}
    monkeypatch.setattr(prepare.lyrics, "search", lambda *a: [record])
    monkeypatch.setattr(prepare.lyrics, "shortlist", lambda records, *a: records)
    monkeypatch.setattr(faster_whisper, "decode_audio", lambda path: np.arange(40 * 16000))
    monkeypatch.setattr(prepare.align, "listen", lambda *a: words)
    before = tone.read_bytes()
    done = prepare.prepare(tone, tmp_path / "new.mp3", "Song", language="Telugu", model=Whisper([]))
    assert done.state == "trimmed" and done.song == tmp_path / "new.mp3" and tone.read_bytes() == before
    assert MP3(str(done.song)).info.length == pytest.approx(34, abs=0.5)
    assert done.lines[0][0] == pytest.approx(1, abs=0.5)

    seen = []  # singing found only when listening to the final cut: the song stays whole
    monkeypatch.setattr(prepare.align, "keep_singing", lambda audio, lang, model, lines, found, *a:
                        seen.append(found.extra) or (setattr(found, "extra", []) if len(seen) == 2 else None))
    whole = prepare.prepare(tone, tmp_path / "whole.mp3", "Song", language="Telugu", model=Whisper([]))
    assert (whole.state, whole.song, whole.cuts, len(seen)) == ("fits", None, [], 2)
    assert whole.lines[0][0] == pytest.approx(7, abs=0.5)

    monkeypatch.setattr(prepare.lyrics, "search", lambda *a: [])
    monkeypatch.setattr(prepare.lyrics, "shortlist", lambda records, *a: records)
    none = prepare.prepare(tone, tmp_path / "none.mp3", "Song", model=Whisper([]))
    assert none.state == "none" and not (tmp_path / "none.mp3").exists()


def heard_words(lines, sure=0.9):
    return [(a, b, w, sure) for a, b, w in sing(lines)]


def test_heard_words_become_lines_in_english_letters():
    import hear

    words = [(1.0, 1.4, "తిన్నావా", 0.9), (1.5, 1.9, "నువ్వు", 0.9), (4.0, 4.5, "రా", 0.9)]
    assert hear.to_lines(words, "Telugu") == [(1.0, "Thinnava nuvvu"), (4.0, "Ra")]
    assert hear.to_lines([(1.0, 1.4, "riyala\ufffd", 0.9)]) == [(1.0, "Riyala")]
    assert [at for at, _ in hear.to_lines(heard_words(LINES))] == [at for at, _ in LINES]
    stuck = [(float(i * 2), i * 2 + 0.5, "mitukare", 0.9) for i in range(20)]
    assert len(hear.to_lines(stuck)) == hear.STUCK  # Whisper repeating itself
    long = [(i * 0.5, i * 0.5 + 0.5, "sharevelo", 0.9) for i in range(40)]
    assert max(len(text) for _, text in hear.to_lines(long)) <= hear.LINE_LETTERS


def test_lyrics_whisper_is_unsure_of_are_not_shown(monkeypatch):
    import faster_whisper
    import hear

    monkeypatch.setattr(faster_whisper, "decode_audio", lambda path: np.zeros(16000))
    monkeypatch.setattr(align, "likely_languages", lambda audio, model: ["ta", "te"])
    monkeypatch.setattr(hear, "fill_gaps", lambda audio, language, model, words: words)
    hearings = {"te": heard_words(LINES, 0.3), "ta": heard_words(LINES, 0.35)}
    monkeypatch.setattr(hear, "listen", lambda audio, language, model: hearings[language])
    assert hear.write(Path("x.mp3"), "Telugu", model=object()) == []
    hearings["ta"] = heard_words(LINES)  # the label was wrong
    assert len(hear.write(Path("x.mp3"), "Telugu", model=object())) == len(LINES)
    hearings["ta"] = heard_words(LINES[:3])  # hardly any singing
    assert hear.write(Path("x.mp3"), "Telugu", model=object()) == []


def test_words_made_up_over_music_are_thrown_out_and_gaps_heard_again():
    from types import SimpleNamespace as NS
    import hear

    def segment(at, words, ratio):
        return NS(compression_ratio=ratio, words=[NS(start=at + i, end=at + i + 0.5, word=w, probability=0.9) for i, w in enumerate(words)])

    class Model:
        calls = []

        def transcribe(self, audio, **options):
            self.calls.append(len(audio) / 16000)
            first = [segment(1, ["mitu", "kare"], 2.0), segment(3, ["na"] * 9, 9.7)]
            return iter(first if len(self.calls) == 1 else [segment(2, ["sopani"], 1.0)]), None

    audio, model = np.zeros(16000 * 20), Model()
    words = hear.listen(audio, "te", model)
    assert [w[2] for w in words] == ["mitu", "kare"]
    words = hear.fill_gaps(audio, "te", model, words)
    assert [(w[0], w[2]) for w in words] == [(1, "mitu"), (2, "kare"), (4.5, "sopani")] and model.calls == [20, 17.5]
