"""The joint lyrics writer: fitting untimed lyrics, tidy lines, and sharing the graphics card. No model is loaded."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import hear  # noqa: E402
import joint  # noqa: E402
import lyrics  # noqa: E402
import untimed  # noqa: E402
import voice  # noqa: E402

TEXT = """[Chorus]
Nallani mabbulu kammina velalo
Challani gaalulu veechina reyilo
Tellani puvvulu poochina totalo
Mellaga nadichina yavvana kaanthivo

Guvvala jantaga egirina manasulo
Muvvala savvadi palikina paatalo
Nuvvula navvulu virisina kannulu
Divvela velugulu nimpina vennelo"""
LINES = untimed.split(TEXT)
OTHER = "\n".join(["Ekkada unnavo cheppave priyathama", "Dooram perigina bandham idi kadha", "Kshanamoka yugamai gadichina kaalam",
                   "Oopiri aagina prema katha idi", "Gunde lothullo daachina rahasyam", "Baadhani marichina thiyyani jnapakam"])


def sung(lines, start=10.0, every=5.0):
    """Words as they would be heard, with one letter wrong in each line."""
    out = []
    for n, line in enumerate(lines):
        words = line.replace("l", "r", 1).split()
        out += [(start + n * every + i, start + n * every + i + 0.9, w, 0.9) for i, w in enumerate(words)]
    return out


def fit(text, words):
    return untimed.fit([{"id": 1, "plainLyrics": OTHER}, {"id": 7, "plainLyrics": text}], words, hear.to_lines(words))


def test_untimed_lyrics_get_the_times_of_the_singing():
    record, lines = fit(TEXT, sung(LINES))
    assert record["id"] == 7 and [text for _, text in lines] == LINES
    assert all(abs(at - (10 + 5 * n)) < 0.5 for n, (at, _) in enumerate(lines))


def test_lyrics_of_another_song_are_refused():
    assert fit(OTHER, sung(LINES)) is None
    assert fit(TEXT, []) is None


def test_a_line_that_was_not_heard_goes_between_its_neighbours_only_if_there_is_time():
    missing = sung(LINES[:3] + ["mm"] + LINES[4:])
    assert [text for _, text in fit(TEXT, missing)[1]] == LINES
    skipped = [w for w in sung(LINES) if not 25 <= w[0] < 30]
    skipped = [(a - 5, b - 5, *rest) if a >= 30 else (a, b, *rest) for a, b, *rest in skipped]
    placed = fit(TEXT, skipped)[1]
    assert [at for at, _ in placed] == sorted(at for at, _ in placed)


def test_a_chorus_written_once_is_shown_each_time_it_is_sung():
    lines = fit(TEXT, sung(LINES + LINES[:4]))[1]
    assert [text for _, text in lines] == LINES + LINES[:4]


def test_a_stuck_word_is_shortened_but_chants_stay():
    word = lambda n, text: (n * 0.5, n * 0.5 + 0.4, text, 0.9)
    assert [w[2] for w in hear.tidy([word(n, "slo") for n in range(6)])] == ["slo", "slo"]
    chant = [word(n, w) for n, w in enumerate("jay dev jay dev jay dev hare hare rama rama".split())]
    assert hear.tidy(chant) == chant


def test_a_word_alone_joins_the_line_beside_it():
    words = [(1.0, 1.5, "nannu", 0.9), (1.6, 2.4, "premisthava", 0.9), (3.4, 3.9, "neeku", 0.9), (30.0, 30.5, "hey", 0.9)]
    assert hear.to_lines(words) == [(1.0, "Nannu premisthava neeku"), (30.0, "Hey")]


def test_a_long_line_ends_where_a_sentence_does():
    text = "The blue kettle sat beside my window, please Don't move it from there now".split()
    words = [(n * 0.3, n * 0.3 + 0.3, w, 0.9) for n, w in enumerate(text)]
    assert [t for _, t in hear.to_lines(words)][1].startswith(("Please", "Don't"))


@pytest.fixture()
def quiet(monkeypatch):
    monkeypatch.setattr(voice, "_spoke", 0.0)
    monkeypatch.setattr(joint, "QUIET_SECONDS", 0)


def program(monkeypatch, tmp_path, code):
    script = tmp_path / "writer.py"
    script.write_text(code, encoding="utf-8")
    monkeypatch.setattr(joint, "python", lambda: Path(sys.executable))
    monkeypatch.setattr(joint.indic, "__file__", str(script))


def test_a_command_without_memory_stops_the_writer_which_then_starts_again(quiet, monkeypatch, tmp_path):
    ran = tmp_path / "ran"
    program(monkeypatch, tmp_path, f"""
import json, pathlib, time
ran = pathlib.Path({str(ran)!r})
first = not ran.exists()
ran.write_text("x")
if first: time.sleep(60)
print(json.dumps({{"language": "te", "words": [], "english": [], "sure": 0}}))
""")
    stopped = []
    monkeypatch.setattr(voice, "transcribe", lambda audio, **options: stopped.append(voice._stop_guest()) or "heard")

    def speak():
        while not ran.exists():
            voice.time.sleep(0.02)
        assert voice.transcribe_first(b"x") == "heard"

    speaker = voice.threading.Thread(target=speak)
    speaker.start()
    assert joint.listen(Path("x.mp3"), "Telugu")["words"] == []
    speaker.join()
    assert stopped == [True]
    assert voice._guest is None


def test_stop_ends_the_writer_for_good(quiet, monkeypatch, tmp_path):
    ran = tmp_path / "ran"
    program(monkeypatch, tmp_path, f"""
import pathlib, time
with pathlib.Path({str(ran)!r}).open("a") as f: f.write("x")
time.sleep(60)
""")
    monkeypatch.setattr(joint, "halted", voice.threading.Event())

    def press():
        while not ran.exists():
            voice.time.sleep(0.02)
        joint.stop()

    button = voice.threading.Thread(target=press)
    button.start()
    began = voice.time.monotonic()
    with pytest.raises(joint.Stopped):
        joint.listen(Path("x.mp3"), "Telugu")
    button.join()
    assert voice.time.monotonic() - began < 20 and ran.read_text() == "x" and voice._guest is None


def test_a_command_that_finds_no_memory_stops_the_writer_and_keeps_the_graphics_card(monkeypatch):
    class Info:
        language, duration = "en", 1.0

    class Writer:
        ended = False
        poll = lambda self: 1 if self.ended else None
        wait = lambda self: 1

        def kill(self):
            self.ended = True

    class Model:
        def transcribe(self, path, **options):
            if not writer.ended:
                raise RuntimeError("CUDA failed with error out of memory")
            return iter(()), Info()

    writer = Writer()
    monkeypatch.setattr(voice, "_guest", writer)
    monkeypatch.setattr(voice, "_guest_stopped", False)
    monkeypatch.setattr(voice, "_CUDA_BROKEN", False)
    monkeypatch.setattr(voice, "get_model", lambda name="", force_cpu=False: Model())
    monkeypatch.setattr(voice.voice_resolver.Library, "load", classmethod(lambda cls, scope="all": None))
    monkeypatch.setattr(voice.voice_resolver, "interpret", lambda text, library: {
        "confidence": 0, "suggestions": [], "wake_detected": False, "raw": text, "corrected": "", "heard": "", "extras": [], "missing": ""})
    assert voice.transcribe(b"x", wake_only=True)["text"] == ""
    assert writer.ended and voice.take_back_graphics_card(writer) and not voice._CUDA_BROKEN


def test_too_little_memory_is_told_apart_from_a_failure(quiet, monkeypatch, tmp_path):
    program(monkeypatch, tmp_path, f"import sys; print('1.0 GB is free', file=sys.stderr); sys.exit({joint.indic.NO_ROOM})")
    with pytest.raises(joint.Busy, match="1.0 GB"):
        joint.listen(Path("x.mp3"))
    program(monkeypatch, tmp_path, "raise ValueError('bad file')")
    with pytest.raises(RuntimeError, match="bad file"):
        joint.listen(Path("x.mp3"))


def test_several_songs_are_listened_to_at_once_and_each_is_used_once(quiet, monkeypatch, tmp_path):
    monkeypatch.setattr(joint.indic, "HOME", tmp_path)
    monkeypatch.setattr(joint, "_sounds", lambda *a, **k: None)
    (tmp_path / "cache").mkdir()
    songs = [tmp_path / f"{n}.mp3" for n in range(3)]
    for song in songs:
        song.write_text(song.name)
    calls = tmp_path / "calls"
    program(monkeypatch, tmp_path, f"""
import hashlib, json, pathlib, sys
calls = pathlib.Path({str(calls)!r})
calls.write_text((calls.read_text() if calls.exists() else "") + " ".join(pathlib.Path(a).name for a in sys.argv[1:]) + ";")
if sys.argv[1] != "--ahead":
    print(json.dumps({{"language": "te", "words": [], "english": [], "sure": 0}}))
    sys.exit()
for song, code in list(zip(sys.argv[2::2], sys.argv[3::2]))[:2]:  # the third song fails
    place = pathlib.Path({str(tmp_path)!r}) / "cache" / hashlib.sha1(pathlib.Path(song).read_bytes()).hexdigest()
    place.with_suffix(".flac").write_text("x")
    heard = {{"language": "te", "words": [[0, 1, song[-5], 0.9]], "english": [], "sure": 0, "label": code, "version": {joint.VERSION}}}
    place.with_suffix(".heard").write_text(json.dumps(heard))
print("null")
""")
    joint.listen_ahead([(song, "Telugu") for song in songs])
    assert [joint.heard_ahead(song, "Telugu") for song in songs] == [True, True, False]
    assert not joint.heard_ahead(songs[0], "Tamil")  # its language was corrected meanwhile
    assert joint.listen(songs[0], "Telugu", more=True)["words"] == [(0, 1, "0", 0.9)]
    assert not joint.heard_ahead(songs[0], "Telugu")
    joint.listen_ahead([(song, "Telugu") for song in songs[:2]])  # nothing left to do
    assert joint.listen(songs[2], "Telugu")["words"] == []
    assert joint.listen(songs[0], "Telugu")["words"] == [(0, 1, "0", 0.9)]  # kept
    assert calls.read_text() == "--ahead 0.mp3 te 1.mp3 te 2.mp3 te;2.mp3 te;"


@pytest.mark.parametrize("sure, records, expected", [
    (-0.2, [], "heard"), (-0.9, [], "doubtful"), (-0.9, [{"id": 7, "trackName": "Vennelo", "plainLyrics": TEXT}], "known"),
])
def test_people_s_words_come_first_and_doubtful_ones_are_not_shown(monkeypatch, sure, records, expected):
    monkeypatch.setattr(lyrics, "search", lambda *a: records)
    monkeypatch.setattr(joint, "listen", lambda *a: {"language": "te", "words": sung(LINES), "sure": sure})
    found = joint.write(Path("x.mp3"), "Vennelo", language="Telugu", length=60)
    if expected == "doubtful":
        assert (found.lines, found.why) == ([], "too unclear")
        return
    assert (found.record is not None) == (expected == "known") and len(found.words) == len(found.lines)
    assert all(len(times) == len(text.split()) for times, (_, text) in zip(found.words, found.lines) if times)
    assert ([t for _, t in found.lines] == LINES) == (expected == "known")


@pytest.mark.skipif(sys.platform != "win32", reason="uses Windows processes")
def test_the_writer_ends_with_the_app_that_started_it(tmp_path):
    import subprocess
    import time

    started = tmp_path / "started"
    writer = f"import sys, pathlib, time; sys.path.insert(0, {str(Path(joint.indic.__file__).parent)!r}); import indic, os; " \
             f"indic.end_with(int(sys.argv[1])); pathlib.Path({str(started)!r}).write_text('x'); time.sleep(60)"
    app = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    child = subprocess.Popen([sys.executable, "-c", writer, str(app.pid)])
    try:
        for _ in range(100):
            if started.exists():
                break
            time.sleep(0.1)
        assert child.poll() is None
        app.kill()
        assert child.wait(10) == 1
    finally:
        app.kill()
        child.kill()


def test_a_first_line_sung_only_once_is_kept_and_a_line_that_is_not_sung_is_left_out():
    words = sung([LINES[1], LINES[2], LINES[3], LINES[4], LINES[6], LINES[7]], start=3.0)
    lines = [f"{LINES[1]} {LINES[0]} {LINES[7]}", *LINES[1:]]
    long = [(a, b if (a - 3) % 5 < 2 else a + 2.9, *rest) for a, b, *rest in words]  # each line lasts until the next one
    placed = untimed.fit([{"id": 7, "plainLyrics": "\n".join(lines)}], long, hear.to_lines(words))[1]
    assert (placed[0][1], LINES[5] in [text for _, text in placed]) == (LINES[1], False)


def test_a_line_whose_start_was_heard_earlier_is_not_shown_twice():
    placed = [(1.0, LINES[0]), (30.0, LINES[1])]
    assert untimed._sung_again(LINES[:2], placed, [(28.6, LINES[1])]) == placed
    assert len(untimed._sung_again(LINES[:2], placed, [(20.0, LINES[1])])) == 3
