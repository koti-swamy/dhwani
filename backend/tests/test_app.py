"""Runs against a temporary database and song folder; never touches the real library."""
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

import pytest

from conftest import TMP  # sets up the temporary library

import importer  # noqa: E402
import indexer  # noqa: E402
import loudness  # noqa: E402
import main  # noqa: E402
import songlyrics  # noqa: E402
import voice_resolver  # noqa: E402
from prepare import Prepared  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

loudness.start = lambda: None  # no background work while testing
importer.start_worker = lambda: None

SONGS = [
    # title, artist, cast, movie, language, category, mood, release_date
    ("Keka", "Mani Sharma", "Prabhas", "Raghavendra", "Telugu", "Mass", "Gym", "2015-01-01"),
    ("Love Me Again", "Mani Sharma", "Prabhas", "Billa", "Telugu", "Melody", "Drive", "2014-01-01"),
    ("Chuttamalle", "Anirudh Ravichander", "Jr NTR", "Devara", "Telugu", "Melody", "Journey", "2024-01-01"),
    ("Hunter", "Anirudh Ravichander", "Rajinikanth", "Vettaiyan", "Tamil", "Mass", "Gym", "2024-01-01"),
    ("Tum Hi Ho", "Arijit Singh", "", "Aashiqui 2", "Hindi", "Melody", "Drive", "2013-01-01"),
    ("Nagumomu", "Justin Prabhakaran", "", "Radhe Shyam", "Telugu", "Melody", "Drive", "2022-01-01"),
]


@pytest.fixture()
def client():
    with TestClient(main.app) as c:
        with main.get_conn() as conn:
            for table in ("play_history", "playlists", "voice_learned", "imports", "sync_events", "tracks"):
                conn.execute(f"DELETE FROM {table}")
            for i, s in enumerate(SONGS, 1):
                conn.execute(
                    'INSERT INTO tracks(id, yt_id, filename, title, artist, "cast", movie, language, category, mood,'
                    " release_date) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (i, f"y{i}", f"{i}.mp3", *s),
                )
        yield c


def ask(client, query):
    res = client.post("/api/rag/query", json={"query": query})
    assert res.status_code == 200
    return res.json()


def titles(client, query):
    return [t["title"] for t in ask(client, query)["tracks"]]


def test_named_artist_and_vibe_comes_first_and_excludes_others(client):
    assert titles(client, "Prabhas mass songs") == ["Keka", "Love Me Again"]
    assert titles(client, "telugu prabhas mass songs")[0] == "Keka"


def test_all_constraints_apply(client):
    assert titles(client, "tamil mass songs") == ["Hunter"]
    assert titles(client, "2024 telugu songs") == ["Chuttamalle"]
    assert titles(client, "hindi songs") == ["Tum Hi Ho"]
    assert titles(client, "prabhas hindi songs") and set(titles(client, "prabhas hindi songs")) == {"Keka", "Love Me Again"}


def test_misspelled_and_joined_names(client):
    assert set(titles(client, "prabhos")) == {"Keka", "Love Me Again"}
    assert titles(client, "play radheshyam songs") == ["Nagumomu"]


def test_title_containing_a_mood_word(client):
    assert titles(client, "play love me again") == ["Love Me Again"]


def test_unknown_request_is_not_answered_with_random_songs(client):
    res = ask(client, "taylor swift songs")
    assert res["count"] == 0 and "Nothing in your library" in res["note"]


def test_open_request_plays_something(client):
    assert len(titles(client, "play something")) == len(SONGS)


def test_voice_keeps_the_rest_of_the_request(client):
    out = voice_resolver.resolve_transcript("hey dhwani play prabhas mass songs")
    assert (out["wake_detected"], out["corrected"].lower()) == (True, "play prabhas mass songs")


@pytest.mark.parametrize("heard,meant", [("Play Chutta malle", "play Chuttamalle"), ("Na gmou m'u", "play Nagumomu"),
                                         ("नगुमोमु", "play Nagumomu"), ("నగుమోము", "play Nagumomu")])
def test_names_are_matched_by_sound_in_any_script(client, heard, meant):
    assert voice_resolver.resolve_transcript(heard)["corrected"] == meant


@pytest.mark.parametrize("said", ["old songs", "travel songs", "breakup songs", "gym songs", "2024 songs", "pause", "yes",
                                  "stop in 30 minutes", "sleep timer 15 minutes", "stop after this song",
                                  "cancel sleep timer", "repeat this song", "repeat off"])
def test_moods_and_commands_are_never_turned_into_names(client, said):
    out = voice_resolver.resolve_transcript(said)
    assert out["corrected"].lower() == said and not out["suggestions"]


@pytest.mark.parametrize("said,meant", [
    ("Pass.", "pause"), ("Bye.", "pause"), ("L\u00e9nes song", "next song"), ("L\u00e9ne is song.", "next song"),
    ("L\u00e9nex song.", "next song"), ("Next song", "Next song")])
def test_misheard_playback_commands(client, said, meant):
    out = voice_resolver.resolve_transcript(f"Hey Dhwani. {said}")
    assert out["corrected"] == meant and not out["suggestions"]


@pytest.mark.parametrize("said", ["Play pass.", "play paws", "play pose", "Play bye."])
def test_play_before_a_misheard_pause(client, said):
    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET artist = 'Pavish' WHERE id = 1")
    assert voice_resolver.resolve_transcript(said)["corrected"] == "pause"
    assert voice_resolver.resolve_transcript("play Pavish songs")["corrected"] == "play Pavish songs"
    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET title = ? WHERE id = 2", (said.strip(".")[5:].title(),))
    assert voice_resolver.resolve_transcript(said)["corrected"] != "pause"


def test_a_missing_film_is_never_replaced_by_another(client):
    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET title = 'Rudhira Magadha', movie = 'Mirai' WHERE id = 1")
        conn.execute("UPDATE tracks SET movie = 'Devara Part 1' WHERE id = 3")
    out = voice_resolver.resolve_transcript("Hey Dhwani, play Mirchi movie songs")
    assert (out["missing"], out["suggestions"]) == ("Mirchi", ["Mirai"]) and out["confidence"] < voice_resolver.STRONG
    assert "Mirai" not in out["corrected"]
    for film in ("Mirchi", "Magadheera", "Zzyzx"):
        res = ask(client, f"play {film} movie songs")
        assert (res["count"], res["missing"], res["note"]) == (0, film, f"{film} isn't in your library.")
    assert voice_resolver.resolve_transcript("play mirchi songs")["suggestions"][0] == "Mirai"
    typed = ask(client, "mirchi songs")
    assert (typed["count"], typed["suggestions"][0]) == (0, "Mirai")
    for said in ("play Mirai movie songs", "Devara movie songs", "songs from the movie Radhe Shyam", "Prabhas movie songs"):
        assert not voice_resolver.resolve_transcript(said)["missing"]
        assert ask(client, said)["count"] >= 1
    assert ask(client, "telugu movie songs")["count"] >= 1


@pytest.fixture()
def films(client):
    """Awkward film names next to songs that could be confused with them."""
    rows = [("Raamam Raaghavam", "Rrr"), ("Thanu", "Hit - 3"), ("3 (Telugu) - Kannuladha", ""), ("Bigil Bigil Bigiluma", "Bigil"),
            ("Stree Song", "Stree 2"), ("Kaavaalaa", "Jailer"), ("Jailer Two Song", "Jailer 2"), ("Ka Song", "Ka"),
            ("DC Song", "DC"), ("Pushpa Song", "Pushpa 2 The Rule"), ("Goat Song", "G.O.A.T"), ("Fear Song", "Devara Part 1")]
    with main.get_conn() as conn:
        for i, (title, movie) in enumerate(rows, 20):
            conn.execute("INSERT INTO tracks(id, yt_id, filename, title, artist, movie, language, category, mood)"
                         " VALUES (?, ?, ?, ?, 'Various Artists', ?, 'Telugu', 'Melody', 'Drive')", (i, f"y{i}", f"{i}.mp3", title, movie))
    return client


@pytest.mark.parametrize("said,song", [
    *[(f"play {x}", "Raamam Raaghavam") for x in ("RRR", "RRR songs", "RRR movie songs", "songs from RRR", "R R R songs",
                                                  "R.R.R. songs", "triple R songs", "Triple are movie songs", "RRR telugu songs")],
    *[(f"play {x}", "Thanu") for x in ("Hit 3", "Hit 3 songs", "Hit 3 movie songs", "songs from Hit 3", "hit three songs",
                                      "songs from the movie hit three", "HIT-3 melody songs")]])
def test_film_names_made_of_letters_or_numbers(films, said, song):
    assert titles(films, said) == [song]
    out = voice_resolver.resolve_transcript(f"Hey Dhwani, {said}")
    assert not out["suggestions"] and not out["missing"] and out["confidence"] >= voice_resolver.CERTAIN
    assert titles(films, out["corrected"]) == [song]


def test_every_film_is_found_by_its_own_name(films):
    with main.get_conn() as conn:
        names = [r[0] for r in conn.execute("SELECT DISTINCT movie FROM tracks WHERE movie != ''")]
    assert len(names) > 12
    for name in names:
        for said in (f"play {name} movie songs", f"play songs from {name}", f"play {name} songs"):
            for request in (said, voice_resolver.resolve_transcript(said)["corrected"]):
                hits = ask(films, request)["tracks"]
                assert hits and hits[0]["movie"] == name, (request, [t["movie"] for t in hits])


def test_number_in_a_name_does_not_take_over_other_requests(films):
    for _ in range(8):  # equal matches are shuffled
        assert titles(films, "play 3")[0].startswith("3 (Telugu)")
        assert titles(films, "play Jailer songs")[0] == "Kaavaalaa"
    assert ask(films, "play hit songs")["count"] > 1
    assert "Raamam Raaghavam" not in titles(films, "play Prabhas songs")
    assert ask(films, "play Mirchi movie songs")["missing"] == "Mirchi"


def test_a_second_listen_never_plays_a_missing_film(client, monkeypatch):
    import voice
    from types import SimpleNamespace as NS

    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET movie = 'Mirai' WHERE id = 1")
    heard = []

    class Model:
        def transcribe(self, path, language=None, **kw):
            heard.append(language)
            text = "Hey Dhwani, play Mirchi movie songs" if len(heard) == 1 else "play Mirai movie songs"
            return [NS(text=text)], NS(language="en", duration=1)

    monkeypatch.setattr(voice, "get_model", lambda *a, **k: Model())
    out = voice.transcribe(b"x", suffix=".wav")
    assert out["missing"] == "Mirchi" and out["suggestions"] == ["Mirai"] and "Mirai" not in out["corrected"]


def test_lyrics_without_the_wake_word_get_one_listen(client, monkeypatch):
    import voice
    from types import SimpleNamespace as NS

    count = []

    class Model:
        def transcribe(self, path, **kw):
            count.append(1)
            return [NS(text="some unclear lyrics here")], NS(language="en", duration=1)

    monkeypatch.setattr(voice, "get_model", lambda *a, **k: Model())
    res = client.post("/api/voice/transcribe", files={"audio": ("a.wav", b"x")}, data={"wake_only": "true"}).json()
    assert len(count) == 1 and not res["wake_detected"]


def test_a_single_digit_title_is_left_to_the_search(client):
    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET title = '3 (Telugu) - Kannuladha' WHERE id = 1")
        conn.execute("UPDATE tracks SET title = 'Mere Dholna 3.0' WHERE id = 2")
    assert voice_resolver.resolve_transcript("play 3")["corrected"] == "play 3"


def test_one_repeated_word_does_not_pick_a_longer_title(client):
    with main.get_conn() as conn:
        for i, title in enumerate(["Aane Wala Star", "Ola Olaala Ala", "Sahana Sahana", "Pushpa Pushpa"], 1):
            conn.execute("UPDATE tracks SET title = ? WHERE id = ?", (title, i))
    out = voice_resolver.resolve_transcript("Play. Walla Walla Walla Walla Walla")
    assert "Aane Wala Star" not in out["corrected"] and out["suggestions"][0] == "Ola Olaala Ala"
    for title in ("Sahana Sahana", "Pushpa Pushpa", "Aane Wala Star"):
        assert voice_resolver.resolve_transcript(f"play {title}")["corrected"] == f"play {title}"
    assert voice_resolver.resolve_transcript("play Anirudh Anirudh songs")["corrected"].startswith("play Anirudh")


def test_a_real_name_beats_a_misheard_command(client):
    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET title = 'Bye' WHERE id = 1")
        conn.execute("UPDATE tracks SET title = 'Bye Bye Pilla' WHERE id = 2")
    assert voice_resolver.resolve_transcript("bye")["corrected"].lower() in ("bye", "play bye")
    assert voice_resolver.resolve_transcript("play bye bye pilla")["corrected"] == "play Bye Bye Pilla"


def test_the_name_that_matched_is_kept(client):
    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET movie = 'Devara Part 1' WHERE id = 3")
        conn.execute("UPDATE tracks SET \"cast\" = 'Atharvaa, PSPK' WHERE id = 4")
        conn.execute("UPDATE tracks SET title = 'Pushpa Pushpa' WHERE id = 5")
    for said in ("songs from Devara", "Devara songs"):
        assert voice_resolver.resolve_transcript(said)["corrected"] == "play Devara Part 1 songs"
    assert titles(client, "play Devara Part 1 songs") == ["Chuttamalle"]
    assert voice_resolver.resolve_transcript("pushpaw songs")["corrected"] == "pushpaw songs"
    assert titles(client, "pushpaw songs") == ["Pushpa Pushpa"]
    assert voice_resolver.resolve_transcript("play pushpaw pushpa")["corrected"] == "play Pushpa Pushpa"


@pytest.mark.parametrize("said,wakes", [
    ("Hey Dhwani, play Keka", True), ("Hey, Dhwani play Keka", True), ("A Dvani play Keka", True),
    ("Hidwani play Keka", True), ("Hey Dhoni play Keka", True), ("\u0c39\u0c47 \u0c27\u0c4d\u0c35\u0c28\u0c3f play Keka", True),
    ("Dhwani is still my favourite player", False), ("Okay buddy, it is getting late now", False),
    ("Dhoni played well", False), ("Good money there", False), ("Done with work", False), ("Do any of you know", False)])
def test_only_hey_dhwani_wakes(client, said, wakes):
    woke, command = voice_resolver.strip_wake(said)
    assert woke is wakes and (not wakes or command == "play Keka")


def test_bare_digits_are_never_matched_to_a_name(client):
    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET title = 'Mere Dholna 3.0' WHERE id = 1")
    out = voice_resolver.resolve_transcript("17.30.")
    assert out["confidence"] == 0 and out["corrected"] == "17.30"


def test_last_of_two_requests_in_one_breath_counts(client):
    assert voice_resolver.strip_wake("Hey Dhwani, play x songs. Hey Dhwani, play Keka songs.") == (True, "play Keka songs")
    assert voice_resolver.strip_wake("Play breakup songs, hey Dhwani.") == (True, "Play breakup songs")


def test_unknown_name_is_not_guessed(client):
    out = voice_resolver.resolve_transcript("play taylor swift songs")
    assert "taylor swift" in out["corrected"].lower() and out["confidence"] < voice_resolver.STRONG


def test_confirmed_answers_are_remembered_and_can_be_forgotten(client):
    heard = "zebra window"
    assert voice_resolver.resolve_transcript(heard)["corrected"] == heard
    assert client.post("/api/voice/learn", json={"heard": heard, "meant": "keka"}).json()["meant"] == "Keka"
    assert voice_resolver.resolve_transcript(heard)["corrected"] == "play Keka"
    assert client.get("/api/voice/learned").json()["learned"] == [{"heard": heard, "meant": "Keka"}]
    assert client.delete("/api/voice/learned", params={"heard": heard}).json() == {"forgotten": 1}
    assert client.post("/api/voice/learn", json={"heard": heard, "meant": "Not Mine"}).status_code == 400
    assert client.post("/api/voice/learn", json={"heard": "next song", "meant": "Keka"}).status_code == 400


def test_short_years_and_decades(client):
    import search

    years = {q: search.parse_query(q)["year"] for q in ("24 songs", "90s songs", "1990s songs", "90's songs", "2024 songs")}
    assert years == {"24 songs": "2024", "90s songs": "199", "1990s songs": "199", "90's songs": "199", "2024 songs": "2024"}
    assert set(titles(client, "24 songs")) == {"Chuttamalle", "Hunter"}


def test_cut_off_film_names_are_repaired():
    assert indexer.clean_movie('Boom - From "Dude (Telugu)"', "Dude (Telugu") == "Dude"
    assert indexer.clean_movie('Bujjaama (From "Ka")', "Ka") == "Ka"
    assert indexer.clean_movie("Nee Chitram Choosi", "L") == ""
    assert indexer.clean_movie("Any", "Salaar") == "Salaar"


VID = "abcdefghij1"
LINK = f"https://www.youtube.com/watch?v={VID}"


@pytest.fixture()
def laptop(client, monkeypatch):
    monkeypatch.setattr(importer, "start_worker", lambda: None)  # nothing is downloaded in tests
    with main.get_conn() as conn:
        conn.execute("DELETE FROM imports")
    return TestClient(main.app, base_url="http://localhost:8000", client=("127.0.0.1", 5000))


def test_songs_can_be_added_from_home_devices_only(client, laptop):
    def add(host, ip, **headers):
        device = TestClient(main.app, base_url=f"https://{host}", client=(ip, 5000), headers=headers)
        return device.post("/api/imports/csv", json={"csv": LINK}).status_code

    home = "192.168.1.161:8443"
    assert laptop.get("/api/imports").status_code == 200
    assert add(home, "192.168.1.5", origin=f"https://{home}") == 200  # phone
    assert add(home, "::ffff:192.168.1.6") == 200  # tablet, IPv4 written as IPv6
    assert client.get("/api/imports").status_code == 403
    assert add(home, "8.8.8.8") == 403  # internet
    assert add("evil.example", "192.168.1.5") == 403  # another name pointed at the laptop
    assert add(home, "192.168.1.5", origin="https://evil.example") == 403  # another website
    assert add(home, "127.0.0.1", origin="null") == 403


@pytest.mark.parametrize("url,ok", [
    (LINK, True), (f"youtu.be/{VID}?si=x", True), (f"https://music.youtube.com/watch?v={VID}&list=PL1", True),
    (f"https://youtube.com/shorts/{VID}", True), ("https://youtube.com/playlist?list=PL1", False),
    (f"https://evil.example/watch?v={VID}", False), (f"https://youtube.com.evil.example/watch?v={VID}", False),
    ("file:///C:/x", False), ("--exec calc", False), ("", False),
])
def test_only_single_youtube_videos_are_accepted(url, ok):
    assert importer.video_id(url) == (VID if ok else "")


def test_csv_with_and_without_header(laptop):
    text = f"\ufeffURL;Song;Film\n{LINK};My Song;My Film\nnot a link;;\n{LINK};again;\n"
    res = laptop.post("/api/imports/csv", json={"csv": text}).json()
    assert (res["queued"], [p["row"] for p in res["problems"]]) == (1, [3])
    with main.get_conn() as conn:
        assert importer.json.loads(conn.execute("SELECT details FROM imports").fetchone()[0]) == {
            "title": "My Song", "movie": "My Film"}
    assert laptop.post("/api/imports/csv", json={"csv": f"{LINK}\nhttps://youtu.be/abcdefghij2"}).json() == {
        "queued": 1, "duplicate": 0, "waiting": 1, "added": 0, "problems": []}
    assert laptop.post("/api/imports/csv", json={"csv": " \n"}).status_code == 400
    assert laptop.post("/api/imports/csv", json={"csv": "\n".join([LINK] * 501)}).status_code == 400
    assert laptop.delete("/api/imports/waiting").json() == {"removed": 2}


def test_duplicate_is_refused(laptop):
    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET yt_id = ? WHERE id = 1", (VID,))
        indexer.give(conn, indexer.first_space(conn), [1])
    assert laptop.post("/api/imports", json={"url": LINK}).status_code == 409


def fake_youtube(monkeypatch, fail=False):
    class Fake:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download):
            if download:
                folder = Path(self.options["outtmpl"]).parent
                (folder / f"{VID}.jpg").write_bytes(b"jpg")
                if fail:
                    raise RuntimeError("ERROR: [youtube] abcdefghij1: Video unavailable")
                (folder / f"{VID}.mp3").write_bytes(b"mp3")
            return {"id": VID, "title": 'Zumbari (From "Lokam") | Full Video', "duration": 200, "upload_date": "20250102"}

    from types import SimpleNamespace as NS

    monkeypatch.setattr(importer, "_ydl", lambda **o: Fake(o))
    monkeypatch.setattr(importer, "ffmpeg_dir", lambda: "x")
    monkeypatch.setattr(importer, "MP3", lambda p: NS(info=NS(length=200, bitrate=192000)))


def test_new_song_is_saved_and_recognised_at_once(client, monkeypatch):
    fake_youtube(monkeypatch)
    track_id, _ = importer.download(VID, {"artist": "Someone New"})
    track = next(t for t in client.get("/api/tracks").json()["tracks"] if t["id"] == track_id)
    assert (track["artist"], track["movie"], track["release_date"]) == ("Someone New", "Lokam", "2025-01-02")
    with main.get_conn() as conn:
        song = importer.SONGS_DIR / conn.execute("SELECT filename FROM tracks WHERE id = ?", (track_id,)).fetchone()[0]
    assert song.is_file()
    assert voice_resolver.resolve_transcript("play zoom bari")["corrected"].startswith("play Zumbari")
    song.unlink()
    (importer.COVERS_DIR / f"{VID}.jpg").unlink()


@pytest.fixture()
def trimmed_song(client, laptop, monkeypatch):
    """A song that was cut to fit its lyrics while it was added."""
    from types import SimpleNamespace as NS

    fake_youtube(monkeypatch)

    def fit(staged, details):
        short = staged.with_name("trimmed.mp3")
        short.write_bytes(b"short")
        return Prepared("trimmed", "11 s cut from the start", 7, "[00:01.00]x", [(12.0, "thinnava")], [(1.0, "thinnava")],
                        [(0.0, 11.0, "start")], song=short)

    monkeypatch.setattr(importer, "_fit_to_lyrics", fit)
    monkeypatch.setattr(songlyrics, "MP3", lambda p: NS(info=NS(length=211, bitrate=192000)))
    laptop.post("/api/imports", json={"url": LINK})
    steps = []
    track_id, _ = importer.download(VID, {}, steps.append)
    assert steps == ["Checking lyrics"]
    with main.get_conn() as conn:
        conn.execute("UPDATE imports SET status = 'done', track_id = ?", (track_id,))
        conn.execute("UPDATE tracks SET gain_db = -3 WHERE id = ?", (track_id,))
        song = importer.SONGS_DIR / conn.execute("SELECT filename FROM tracks WHERE id = ?", (track_id,)).fetchone()[0]
    yield track_id, song
    for path in importer.SONGS_DIR.rglob(f"*{VID}*"):
        path.unlink()
    (importer.COVERS_DIR / f"{VID}.jpg").unlink(missing_ok=True)


def test_a_song_is_cut_to_its_lyrics_while_it_is_added(client, laptop, trimmed_song):
    track_id, song = trimmed_song
    original = songlyrics.ORIGINALS_DIR / song.name
    assert song.read_bytes() == b"short" and original.read_bytes() == b"mp3"
    track = client.get(f"/api/tracks/{track_id}").json()
    assert (track["trimmed"], track["lyrics_version"], track["stream_url"]) == (True, 1, f"/api/stream/{track_id}")
    found = client.get(f"/api/lyrics/{track_id}").json()
    assert (found["lines"], found["stream_url"]) == ([[1.0, "thinnava"]], track["stream_url"])
    [item] = laptop.get("/api/imports").json()["items"]
    assert (item["note"], item["trimmed"]) == ("11 s cut from the start", 1)
    assert client.get("/api/lyrics/1").status_code == 404 and songlyrics.next_due() is None


def test_word_times_are_made_once_and_again_when_the_lyrics_change(client, laptop, trimmed_song, monkeypatch):
    import wordtimes

    track_id, _ = trimmed_song
    times = [[(1.0, 1.4)]]
    monkeypatch.setattr(wordtimes, "listen", lambda *a: times)
    row = songlyrics.next_untimed()
    assert row["id"] == track_id and songlyrics.time_song(row)
    assert songlyrics.next_untimed() is None
    assert client.get(f"/api/lyrics/{track_id}").json()["words"] == [[[1.0, 1.4]]]
    laptop.post(f"/api/tracks/{track_id}/undo-trim")
    for _ in range(songlyrics.WORDS_TRIES):  # as if listening crashed each time
        assert songlyrics.next_untimed()["id"] == track_id
    assert songlyrics.next_untimed() is None


def test_undoing_a_cut_brings_back_the_song_as_downloaded(client, laptop, trimmed_song):
    track_id, song = trimmed_song
    assert client.get(f"/api/lyrics/{track_id}").json()["words"] is None
    assert not songlyrics.save_words(track_id, [(1.0, "corrected meanwhile")], [[(1.0, 1.5)]])
    assert songlyrics.save_words(track_id, [(1.0, "thinnava")], [[(1.0, 1.5)]])
    assert client.get(f"/api/lyrics/{track_id}").json()["words"] == [[[1.0, 1.5]]]
    assert client.get(f"/api/tracks/{track_id}").json()["lyrics_version"] == 2
    assert client.post(f"/api/tracks/{track_id}/undo-trim").status_code == 403  # not from home
    track = laptop.post(f"/api/tracks/{track_id}/undo-trim").json()
    assert song.read_bytes() == b"mp3" and not list(songlyrics.ORIGINALS_DIR.iterdir())
    assert (track["trimmed"], track["duration"], track["gain_db"], track["stream_url"]) == (False, 211, None, f"/api/stream/{track_id}?v=1")
    found = client.get(f"/api/lyrics/{track_id}").json()
    assert (found["lines"], found["stream_url"]) == ([[12.0, "thinnava"]], track["stream_url"])
    assert found["words"] is None  # they were for the cut version
    assert client.get(f"/api/stream/{track_id}").status_code == 410  # the cut version is gone
    assert client.get(track["stream_url"]).content == b"mp3"
    assert laptop.post(f"/api/tracks/{track_id}/undo-trim").status_code == 404


def test_a_failed_undo_changes_nothing(laptop, trimmed_song):
    track_id, song = trimmed_song
    with main.get_conn() as conn:
        conn.execute("CREATE TRIGGER no_update BEFORE UPDATE ON lyrics BEGIN SELECT RAISE(ABORT, 'no'); END")
    try:
        with pytest.raises(sqlite3.Error):
            laptop.post(f"/api/tracks/{track_id}/undo-trim")
    finally:
        with main.get_conn() as conn:
            conn.execute("DROP TRIGGER no_update")
    assert song.read_bytes() == b"short" and (songlyrics.ORIGINALS_DIR / song.name).read_bytes() == b"mp3"
    assert laptop.get(f"/api/tracks/{track_id}").json()["trimmed"] is True


def test_deleting_a_cut_song_keeps_both_versions_aside(laptop, trimmed_song):
    track_id, song = trimmed_song
    assert laptop.delete(f"/api/tracks/{track_id}").status_code == 200
    assert not list(songlyrics.ORIGINALS_DIR.iterdir())
    assert {p.read_bytes() for p in main.DELETED_DIR.glob(f"*{VID}*")} == {b"short", b"mp3"}
    with main.get_conn() as conn:
        assert not conn.execute("SELECT * FROM lyrics").fetchall()


def test_lyrics_trouble_saves_the_song_uncut_and_is_tried_again(client, monkeypatch):
    from types import SimpleNamespace as NS
    import prepare

    fake_youtube(monkeypatch)
    monkeypatch.setattr(songlyrics, "MP3", lambda p: NS(info=NS(length=189, bitrate=192000)))

    def broken(*a, **k):
        raise songlyrics.LyricsUnavailable(5)

    monkeypatch.setattr(prepare, "prepare", broken)
    track_id, _ = importer.download(VID, {})
    with main.get_conn() as conn:
        song = importer.SONGS_DIR / conn.execute("SELECT filename FROM tracks WHERE id = ?", (track_id,)).fetchone()[0]
    try:
        assert song.read_bytes() == b"mp3" and songlyrics.next_due() is None  # not before an hour has passed
        with main.get_conn() as conn:
            conn.execute("UPDATE lyrics SET next_try = datetime('now', '-1 minute')")

        def works(source, target, *a):
            target.write_bytes(b"short")
            return Prepared("trimmed", "ok", 7, "x", [(12.0, "a")], [(1.0, "a")], [(0.0, 11.0, "start")], song=target)

        monkeypatch.setattr(prepare, "prepare", works)
        due = songlyrics.next_due()
        assert songlyrics.next_due() is None  # nobody else gets the same song

        def busy(*a):
            raise songlyrics.SongInUse

        with monkeypatch.context() as m:
            m.setattr(songlyrics, "_rename", busy)
            songlyrics.look_again(due)
        track = client.get(f"/api/tracks/{track_id}").json()
        assert not track["trimmed"] and client.get(f"/api/lyrics/{track_id}").json()["lines"] == [[12.0, "a"]]
        with main.get_conn() as conn:
            conn.execute("UPDATE lyrics SET next_try = datetime('now', '-1 minute')")
        songlyrics.look_again(songlyrics.next_due())
        track = client.get(f"/api/tracks/{track_id}").json()
        assert (track["trimmed"], track["stream_url"]) == (True, f"/api/stream/{track_id}?v=1")
        assert song.read_bytes() == b"short" and (songlyrics.ORIGINALS_DIR / song.name).read_bytes() == b"mp3"
        assert songlyrics.next_due() is None
    finally:
        for path in importer.SONGS_DIR.rglob(f"*{VID}*"):
            path.unlink()
        (importer.COVERS_DIR / f"{VID}.jpg").unlink(missing_ok=True)


def test_failed_download_leaves_nothing_behind(client, monkeypatch):
    fake_youtube(monkeypatch, fail=True)
    with pytest.raises(importer.ImportProblem, match="^Video unavailable$"):
        importer.download(VID, {})
    assert not list(importer.SONGS_DIR.rglob(f"*{VID}*"))
    with main.get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == len(SONGS)


@pytest.mark.skipif(not main.FRONTEND_DIST.exists(), reason="frontend not built")
@pytest.mark.parametrize(
    "path",
    ["/../../certs/rootCA.pem", "/..\\..\\certs\\rootCA.pem", "/E:/music-app/certs/rootCA.pem", "//C:/Windows/win.ini",
     "/../src/App.tsx", "/a\x00b"],
)
def test_files_outside_the_web_folder_are_not_served(path):
    import asyncio

    out = []

    messages = [{"type": "http.request", "body": b"", "more_body": False}]

    async def receive():
        if not messages:
            await asyncio.Event().wait()  # the browser stays connected
        return messages.pop()

    async def send(message):
        out.append(message)

    scope = dict(type="http", asgi={"version": "3.0"}, http_version="1.1", method="GET", scheme="http", path=path,
                 raw_path=path.encode(), query_string=b"", root_path="", headers=[], client=("x", 1), server=("x", 80))
    asyncio.run(main.app(scope, receive, send))
    body = b"".join(m.get("body", b"") for m in out)
    assert body == (main.FRONTEND_DIST / "index.html").read_bytes()


def test_youtube_streaming_is_gone(client):
    assert not [r for r in main.app.openapi()["paths"] if "youtube" in r]
    assert client.get("/api/youtube/audio/abc").status_code == 404


def test_other_websites_get_no_cors_access(client):
    res = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in res.headers


def test_optional_password(client, monkeypatch):
    monkeypatch.setattr(main, "APP_PASSWORD", "päss")
    assert client.get("/api/tracks").status_code == 401
    assert client.get("/api/tracks", auth=("me", "wrong")).status_code == 401
    assert client.get("/api/tracks", headers={"Authorization": "Basic !!"}).status_code == 401
    import base64

    good = base64.b64encode("me:päss".encode()).decode()
    assert client.get("/api/tracks", headers={"Authorization": f"Basic {good}"}).status_code == 200


def test_play_counts_work_on_a_fresh_database(client):
    assert client.post("/api/tracks/1/play").json() == {"id": 1, "plays": 1}
    assert client.post("/api/tracks/999/play").status_code == 404
    assert sqlite3.connect(os.environ["DHWANI_DB"]).execute("SELECT COUNT(*) FROM play_history").fetchone()[0] == 1


def event(kind, track_id, at, n, **extra):
    return {"id": f"event-{n:04}", "kind": kind, "track_id": track_id, "at": at * 1000, "device": "Phone", **extra}


def test_likes_and_plays_from_away_count_once(client):
    events = [event("play", 1, 1_700_000_000, 1), event("play", 1, 1_700_000_500, 2), event("play", 999, 1_700_000_000, 3),
              event("like", 2, 1_700_000_000, 4, liked=True)]
    for _ in range(2):  # the first answer was lost, so the phone sends them again
        got = {t["id"]: t for t in client.post("/api/sync", json={"events": events}).json()["tracks"]}
        assert got[1] == {"id": 1, "liked": False, "plays": 2, "last_played_at": "2023-11-14 22:21:40"}
        assert got[2]["liked"] is True and 999 not in got
    with main.get_conn() as conn:
        rows = [tuple(r) for r in conn.execute("SELECT device_id, played_at FROM play_history ORDER BY played_at")]
    assert rows == [("Phone", "2023-11-14 22:13:20"), ("Phone", "2023-11-14 22:21:40")]


def test_the_newest_like_wins(client):
    def send(*events):
        return client.post("/api/sync", json={"events": events}).json()["tracks"][0]["liked"]

    assert send(event("like", 1, 1_700_000_500, 1, liked=True)) is True
    assert send(event("like", 1, 1_700_000_000, 2, liked=False)) is True  # older, from a phone that was away
    assert send(event("like", 1, 1_700_000_900, 3, liked=False)) is False
    assert client.post("/api/tracks/1/like").json()["liked"] is True  # now
    assert send(event("like", 1, 1_700_001_000, 4, liked=False)) is True


def test_a_play_never_moves_the_last_played_time_back_or_into_the_future(client):
    client.post("/api/tracks/1/play")
    now = client.get("/api/tracks/1").json()["last_played_at"]
    client.post("/api/sync", json={"events": [event("play", 1, 1_700_000_000, 1)]})
    assert client.get("/api/tracks/1").json()["last_played_at"] == now
    client.post("/api/sync", json={"events": [event("play", 1, 9_000_000_000_000, 2)]})
    assert client.get("/api/tracks/1").json()["last_played_at"][:4] == now[:4]


def report(level):
    return f"[ebur128] t: 1 I: -30.0 LUFS\nSummary:\n\n  Integrated loudness:\n    I:   {level} LUFS\n    Threshold: -18.5 LUFS\n"


@pytest.mark.parametrize("level,gain", [("-8.0", -6.0), ("-14.0", 0.0), ("-20.3", 0.0), ("-70.0", 0.0), ("-inf", 0.0), ("nan", 0.0)])
def test_loud_songs_are_turned_down_and_never_up(level, gain):
    assert loudness.gain_from(report(level)) == gain


def test_unreadable_loudness_report():
    assert loudness.gain_from("Invalid data found") is None
    assert loudness.measure(TMP / "missing.mp3", str(TMP)) is None  # no ffmpeg there either


def test_each_song_is_measured_once(client, monkeypatch):
    asked = []

    def measure(path, folder):
        asked.append(path.name)
        return None if path.name == "2.mp3" else -3.5

    monkeypatch.setattr(loudness, "measure", measure)
    failed = set()
    assert loudness.measure_missing("x", failed) == len(SONGS) - 1
    assert loudness.measure_missing("x", failed) == 0
    assert len(asked) == len(SONGS) and failed == {2}
    gains = {t["id"]: t["gain_db"] for t in client.get("/api/tracks").json()["tracks"]}
    assert gains[1] == -3.5 and gains[2] is None


@pytest.fixture()
def song_file():
    path = importer.SONGS_DIR / "2.mp3"
    path.write_bytes(b"song two")
    yield path
    path.unlink(missing_ok=True)
    for p in main.DELETED_DIR.glob("2*.mp3"):
        p.unlink()


def test_deleting_a_song_removes_it_everywhere_but_keeps_the_mp3(client, laptop, song_file):
    made = client.post("/api/playlists", json={"name": "P", "track_ids": [1, 2, 3]}).json()
    client.put("/api/queue", json={"track_ids": [1, 2, 3], "current_index": 2, "label": "Q"})
    client.post("/api/tracks/2/play")
    assert laptop.delete("/api/tracks/2").json() == {"deleted": 2}
    assert not song_file.exists() and (main.DELETED_DIR / "2.mp3").read_bytes() == b"song two"
    assert 2 not in [t["id"] for t in client.get("/api/tracks").json()["tracks"]]
    assert next(p for p in client.get("/api/playlists").json()["playlists"] if p["id"] == made["id"])["track_ids"] == [1, 3]
    assert client.get("/api/queue").json() == {"track_ids": [1, 3], "current_index": 1, "label": "Q"}
    assert laptop.delete("/api/tracks/2").status_code == 404
    song_file.write_bytes(b"other")
    assert main.set_aside(song_file).name == "2 (2).mp3"  # never overwrites an earlier one


def test_songs_can_only_be_deleted_from_home(client, song_file):
    assert client.delete("/api/tracks/2").status_code == 403
    away = TestClient(main.app, base_url="https://192.168.1.161:8443", client=("8.8.8.8", 5000))
    assert away.delete("/api/tracks/2").status_code == 403
    assert song_file.exists()


def test_a_failed_delete_puts_the_mp3_back(client, laptop, song_file):
    with main.get_conn() as conn:
        conn.execute("CREATE TRIGGER no_delete BEFORE DELETE ON tracks BEGIN SELECT RAISE(ABORT, 'no'); END")
    try:
        with pytest.raises(sqlite3.Error):
            laptop.delete("/api/tracks/2")
    finally:
        with main.get_conn() as conn:
            conn.execute("DROP TRIGGER no_delete")
    assert song_file.read_bytes() == b"song two"
    assert client.get("/api/tracks/2").status_code == 200


@pytest.mark.skipif(os.name != "nt", reason="only Windows locks open files")
def test_a_song_in_use_is_not_deleted(client, laptop, song_file, monkeypatch):
    monkeypatch.setattr(main.time, "sleep", lambda s: None)
    with open(song_file, "rb"):
        assert laptop.delete("/api/tracks/2").status_code == 409
    assert song_file.exists() and client.get("/api/tracks/2").status_code == 200


PHONE, LAPTOP = "phone-0001", "laptop-0001"


def test_a_command_reaches_only_the_chosen_device():
    import asyncio
    import json

    import remote

    async def news(stream):
        return json.loads((await asyncio.wait_for(anext(stream), 2)).removeprefix("data: "))

    async def scenario():
        laptop_stream = remote.listen(LAPTOP, "Laptop")
        assert [d["name"] for d in (await news(laptop_stream))["devices"]] == ["Laptop"]
        phone_stream = remote.listen(PHONE, "Phone")
        assert [d["name"] for d in (await news(phone_stream))["devices"]] == ["Laptop", "Phone"]
        assert len((await news(laptop_stream))["devices"]) == 2

        await remote.update_state(LAPTOP, remote.State(name="Laptop", track_id=3, playing=True, position=12.5))
        assert (await news(phone_stream))["devices"][0]["track_id"] == 3
        await news(laptop_stream)

        await remote.send_command(LAPTOP, remote.Command(sender=PHONE, action="seek", position=40))
        got = await news(laptop_stream)
        assert (got["type"], got["command"]["action"], got["command"]["position"]) == ("command", "seek", 40)
        assert remote.devices[PHONE].events.empty()
        with pytest.raises(remote.HTTPException) as stranger:
            await remote.send_command(LAPTOP, remote.Command(sender="somebody", action="pause"))
        assert stranger.value.status_code == 403

        # Reconnecting keeps what it was playing, and the old stream ends without removing the new one
        again = remote.listen(LAPTOP, "Laptop")
        assert next(d for d in (await news(again))["devices"] if d["id"] == LAPTOP)["track_id"] == 3
        await laptop_stream.aclose()
        assert LAPTOP in remote.devices

        await again.aclose()
        listings = [await news(phone_stream) for _ in range(remote.devices[PHONE].events.qsize())]
        assert [d["name"] for d in listings[-1]["devices"]] == ["Phone"]
        with pytest.raises(remote.HTTPException) as gone:
            await remote.send_command(LAPTOP, remote.Command(sender=PHONE, action="pause"))
        assert gone.value.status_code == 404

        remote.devices[PHONE].seen -= remote.STALE_SECONDS + 1
        remote.announce()
        assert not remote.devices

    asyncio.run(scenario())


def test_devices_can_only_be_controlled_from_home(client, laptop):
    command = {"sender": PHONE, "action": "pause"}
    assert client.post(f"/api/devices/{LAPTOP}/command", json=command).status_code == 403
    assert client.get("/api/devices/events", params={"id": LAPTOP, "name": "x"}).status_code == 403
    assert laptop.post(f"/api/devices/{LAPTOP}/command", json=command).status_code == 404
    assert laptop.post(f"/api/devices/{LAPTOP}/command", json={**command, "action": "shutdown"}).status_code == 422


def test_playlist_lifecycle(client):
    made = client.post("/api/playlists", json={"name": " Road ", "track_ids": [1, 2, 2]}).json()
    assert (made["name"], made["track_ids"]) == ("Road", [1, 2])
    url = f"/api/playlists/{made['id']}"
    assert client.patch(url, json={"track_ids": [2, 3]}).json() == {"id": made["id"], "name": "Road", "track_ids": [2, 3]}
    assert client.get("/api/playlists").json()["playlists"][0]["track_ids"] == [2, 3]
    assert client.post("/api/playlists", json={"name": "  "}).status_code == 400
    client.delete(url)
    assert client.get("/api/playlists").json()["playlists"] == []
    assert client.patch(url, json={"name": "x"}).status_code == 404


def test_ca_certificate_is_a_certificate(client):
    res = client.get("/dhwani-ca.crt")
    if not (main.CERTS_DIR / "rootCA.pem").exists():
        assert res.status_code == 404
    else:
        assert res.content.startswith(b"-----BEGIN CERTIFICATE-----") and b"PRIVATE" not in res.content


@pytest.fixture()
def song_without_lyrics(client, monkeypatch):
    """A song LRCLIB has no lyrics for, ready to be listened to."""
    from types import SimpleNamespace as NS
    import prepare

    fake_youtube(monkeypatch)
    monkeypatch.setattr(songlyrics, "MP3", lambda p: NS(info=NS(length=189, bitrate=192000)))
    monkeypatch.setattr(prepare, "prepare", lambda *a: Prepared("none", "No timed lyrics found"))
    track_id, _ = importer.download(VID, {})
    yield track_id
    with main.get_conn() as conn:
        conn.execute("DELETE FROM tracks WHERE id = ?", (track_id,))
    for path in importer.SONGS_DIR.rglob(f"*{VID}*"):
        path.unlink()
    (importer.COVERS_DIR / f"{VID}.jpg").unlink(missing_ok=True)


def due_now():
    with main.get_conn() as conn:
        conn.execute("UPDATE lyrics SET next_try = datetime('now', '-1 minute') WHERE next_try IS NOT NULL")
    return songlyrics.next_due()


def test_missing_lyrics_are_written_from_the_singing_until_better_ones_exist(client, song_without_lyrics, monkeypatch):
    import hear
    import prepare

    track_id, url = song_without_lyrics, f"/api/lyrics/{song_without_lyrics}"
    monkeypatch.setattr(hear, "write", lambda path, language: [(1.0, "Thinnava")])
    assert client.get(url).json()["lines"] == []  # the download didn't wait for it
    songlyrics.look_again(songlyrics.next_due())
    found = client.get(url).json()
    assert (found["lines"], found["auto"], found["editable"]) == ([[1.0, "Thinnava"]], True, True)
    assert songlyrics.next_due() is None

    def never(*a):
        raise AssertionError("listened twice")

    def offline(*a):
        raise songlyrics.LyricsUnavailable(5)

    monkeypatch.setattr(hear, "write", never)
    songlyrics.look_again(due_now())
    assert client.get(url).json()["lines"] == [[1.0, "Thinnava"]] and songlyrics.next_due() is None
    with monkeypatch.context() as m:
        m.setattr(prepare, "prepare", offline)
        songlyrics.look_again(due_now())
    assert client.get(url).json()["lines"] == [[1.0, "Thinnava"]]
    monkeypatch.setattr(prepare, "prepare", lambda *a: Prepared("fits", "Lyrics fit", 7, "x", [(1.2, "Tinnava")], [(1.2, "Tinnava")]))
    songlyrics.look_again(due_now())
    found = client.get(url).json()
    assert (found["lines"], found["auto"], found["editable"]) == ([[1.2, "Tinnava"]], False, False)


def test_the_page_is_told_that_lyrics_are_on_their_way_and_when_they_are_ready(client, laptop, song_without_lyrics, monkeypatch):
    import hear
    import wordtimes

    def seen():
        res = laptop.get("/api/imports").json()
        item = next(i for i in res["items"] if i["video_id"] == VID)
        return res["writing"], item["step"]

    importer.enqueue(VID + "x")  # stands for a song that is still waiting
    with main.get_conn() as conn:
        conn.execute("INSERT INTO imports(video_id, status, track_id) VALUES (?, 'done', ?)", (VID, song_without_lyrics))
    before = client.get("/api/health").json()["lyrics"]
    assert seen() == (1, importer.WRITING_NEXT)
    importer.clear("waiting")
    assert seen() == (1, importer.WRITING)
    monkeypatch.setattr(hear, "write", lambda *a: [(1.0, "x")])
    songlyrics.look_again(songlyrics.next_due())
    assert seen() == (0, importer.TIMING) and laptop.get("/api/imports").json()["timing"] == 1
    assert client.get("/api/health").json()["lyrics"] == before + 1
    monkeypatch.setattr(wordtimes, "listen", lambda *a: [[(1.0, 1.4)]])
    songlyrics.time_song(songlyrics.next_untimed())
    assert seen() == (0, "") and laptop.get("/api/imports").json()["timing"] == 0
    assert client.get("/api/health").json()["lyrics"] == before + 2  # open pages fetch the word times


def test_a_song_from_a_link_gets_its_words_timed_by_the_worker(client, laptop, monkeypatch):
    import wordtimes

    class Stop(BaseException):
        pass

    def stop(*a):
        raise Stop

    fake_youtube(monkeypatch)
    lines = [(1.0, "Gumma nee"), (3.0, "padham")]
    monkeypatch.setattr(importer, "_fit_to_lyrics", lambda *a: Prepared("fits", "Lyrics fit", 7, "x", lines, lines))
    heard = []
    monkeypatch.setattr(wordtimes, "listen", lambda path, found, language: heard.append(path.is_file()) or [[(1.0, 1.5), (1.5, 2.0)], None])
    monkeypatch.setattr(importer._wake, "wait", stop)  # nothing left to do
    assert laptop.post("/api/imports", json={"url": LINK}).status_code == 200
    with pytest.raises(Stop):
        importer._work()
    [item] = laptop.get("/api/imports").json()["items"]
    found = client.get(f"/api/lyrics/{item['track_id']}").json()
    assert (item["status"], item["step"], heard) == ("done", "", [True])
    assert found["words"] == [[[1.0, 1.5], [1.5, 2.0]], None]
    with main.get_conn() as conn:
        conn.execute("DELETE FROM tracks WHERE id = ?", (item["track_id"],))
    for path in importer.SONGS_DIR.rglob(f"*{VID}*"):
        path.unlink()
    (importer.COVERS_DIR / f"{VID}.jpg").unlink(missing_ok=True)


def test_unclear_singing_shows_nothing_and_is_not_heard_again(client, song_without_lyrics, monkeypatch):
    import hear

    heard = []
    monkeypatch.setattr(hear, "write", lambda *a: heard.append(1) or [])
    songlyrics.look_again(songlyrics.next_due())
    songlyrics.look_again(due_now())
    track = client.get(f"/api/tracks/{song_without_lyrics}").json()
    assert (len(heard), track["lyrics_version"], songlyrics.next_due()) == (1, 0, None)


def test_corrected_lyrics_are_kept(client, laptop, song_without_lyrics, monkeypatch):
    import hear
    import prepare

    url = f"/api/lyrics/{song_without_lyrics}"
    fix = {"lines": [[5, "b"], [1, " a "], [7, " "]]}
    assert laptop.put(url, json=fix).status_code == 404  # nothing written yet
    monkeypatch.setattr(hear, "write", lambda *a: [(1.0, "x")])
    songlyrics.look_again(songlyrics.next_due())
    assert client.put(url, json=fix).status_code == 403  # not from home
    assert laptop.put(url, json={"lines": [[-1, "a"]]}).status_code == 422
    due = due_now()  # a new search is under way while the user saves
    before = client.get(f"/api/tracks/{song_without_lyrics}").json()["lyrics_version"]
    assert laptop.put(url, json=fix).json()["lyrics_version"] == before + 1
    monkeypatch.setattr(prepare, "prepare", lambda *a: Prepared("fits", "Lyrics fit", 7, "x", [(1.2, "y")], [(1.2, "y")]))
    songlyrics.look_again(due)
    found = client.get(url).json()
    assert (found["lines"], found["auto"], found["editable"]) == ([[1.0, "a"], [5.0, "b"]], False, True)
    assert songlyrics.next_due() is None


def test_import_interrupted_while_checking_lyrics_is_saved_without_them_first(client, monkeypatch):
    """The speech library can crash the app; the same song must not crash it again and again."""
    with main.get_conn() as conn:
        for vid, step in (("aaaaaaaaaaa", importer.CHECKING), ("bbbbbbbbbbb", "")):
            conn.execute("INSERT INTO imports(video_id, title, status, step) VALUES (?, 'x', 'downloading', ?)", (vid, step))
    importer.resume()
    asked = {}

    class Done(BaseException):
        pass

    def download(vid, details, step, check_lyrics, checked, lyrics):
        asked[vid] = check_lyrics
        if len(asked) == 2:
            raise Done
        raise importer.ImportProblem("enough")

    monkeypatch.setattr(importer, "download", download)
    with pytest.raises(Done):
        importer._work()
    assert asked == {"aaaaaaaaaaa": False, "bbbbbbbbbbb": True}


def test_csv_songs_without_lyrics_stay_without_them_until_asked(client, laptop, monkeypatch):
    fake_youtube(monkeypatch)
    monkeypatch.setattr(importer, "_fit_to_lyrics", lambda *a: pytest.fail("lyrics were looked for"))
    assert laptop.post("/api/imports/csv", json={"csv": LINK, "lyrics": False}).json()["queued"] == 1
    waits = []

    class Done(BaseException):
        pass

    def wait(seconds):
        waits.append(seconds)
        raise Done

    monkeypatch.setattr(importer, "_wake", type("Wake", (), {"wait": staticmethod(wait), "clear": lambda: None, "set": lambda: None}))
    with pytest.raises(Done):
        importer._work()  # the list, then everything that is left to do in the background
    with main.get_conn() as conn:
        done = dict(conn.execute("SELECT status, note, track_id FROM imports WHERE video_id = ?", (VID,)).fetchone())
    track_id = done["track_id"]
    try:
        assert (done["status"], done["note"], len(waits)) == ("done", importer.NO_LYRICS, 1)
        track = next(t for t in client.get("/api/tracks").json()["tracks"] if t["id"] == track_id)
        assert track["movie"] == "Lokam" and songlyrics.get(track_id) is None and songlyrics.next_due() is None
        with main.get_conn() as conn:  # "Fetch details and lyrics" still finds it
            missing = conn.execute(f"SELECT 1 FROM tracks t LEFT JOIN lyrics l ON l.track_id = t.id WHERE t.id = ? AND {songlyrics.MISSING}", (track_id,))
            assert missing.fetchone()
    finally:
        with main.get_conn() as conn:
            conn.execute("DELETE FROM tracks WHERE id = ?", (track_id,))
            conn.execute("DELETE FROM imports")
        for path in importer.SONGS_DIR.rglob(f"*{VID}*"):
            path.unlink()
        (importer.COVERS_DIR / f"{VID}.jpg").unlink(missing_ok=True)


def test_a_single_link_can_be_added_without_lyrics(laptop, monkeypatch):
    monkeypatch.setattr(importer, "start_worker", lambda: None)
    for body, expected in (({}, ""), ({"lyrics": True}, ""), ({"lyrics": False}, "1")):
        assert laptop.post("/api/imports", json={"url": LINK, "details": {"title": "x"}, **body}).json() == {"status": "queued"}
        with main.get_conn() as conn:
            assert conn.execute("SELECT no_lyrics FROM imports WHERE video_id = ?", (VID,)).fetchone()[0] == expected
            conn.execute("DELETE FROM imports")


def test_the_choice_about_lyrics_is_the_latest_one(client):
    def chosen():
        with main.get_conn() as conn:
            return conn.execute("SELECT no_lyrics FROM imports WHERE video_id = ?", (VID,)).fetchone()[0]

    importer.enqueue(VID, lyrics=False)
    assert chosen() == "1"
    with main.get_conn() as conn:
        conn.execute("UPDATE imports SET status = 'failed'")
    importer.enqueue(VID)
    assert chosen() == ""
    with main.get_conn() as conn:
        conn.execute("DELETE FROM imports")


def test_old_lyrics_are_written_again_once_unless_the_new_ones_are_doubtful(client, song_without_lyrics, monkeypatch):
    import hear
    import joint

    track_id, url = song_without_lyrics, f"/api/lyrics/{song_without_lyrics}"
    monkeypatch.setattr(hear, "write", lambda *a: [(1.0, "Tinava nuvu"), (3.0, "ra")])
    songlyrics.look_again(songlyrics.next_due())
    assert songlyrics.next_rewrite() is None  # the models aren't on this PC
    monkeypatch.setattr(joint, "available", lambda: True)

    def writes(**found):
        monkeypatch.setattr(joint, "write", lambda *a: joint.Written(**found))

    def again():
        with main.get_conn() as conn:
            conn.execute("UPDATE lyrics SET writer = '', writer_tries = 0 WHERE track_id = ?", (track_id,))
        return songlyrics.rewrite(songlyrics.next_rewrite())

    def offline(*a):
        raise songlyrics.LyricsUnavailable("offline")

    monkeypatch.setattr(joint, "write", offline)
    for _ in range(songlyrics.WRITER_TRIES + 1):  # an outage doesn't use up the tries
        with pytest.raises(songlyrics.LyricsUnavailable):
            songlyrics.rewrite(songlyrics.next_rewrite())
    writes(why="too unclear")
    assert again() == "kept" and songlyrics.next_rewrite() is None
    writes(lines=[(1.0, "Mm")], words=[None])
    assert again() == "kept" and client.get(url).json()["lines"][0][1] == "Tinava nuvu"
    writes(lines=[(1.0, "Thinnava nuvvu")], words=[[(1.0, 1.4), (1.5, 2.0)]])
    assert again() == "heard"
    found = client.get(url).json()
    assert (found["lines"], found["words"], found["auto"]) == ([[1.0, "Thinnava nuvvu"]], [[[1.0, 1.4], [1.5, 2.0]]], True)
    assert songlyrics.next_untimed() is None
    with main.get_conn() as conn:
        conn.execute("UPDATE lyrics SET writer = '', writer_tries = 0 WHERE track_id = ?", (track_id,))
    row = songlyrics.next_rewrite()
    songlyrics.edit(track_id, [(1.0, "Corrected")])  # while it is being written
    assert songlyrics.rewrite(row) == "changed meanwhile" and client.get(url).json()["lines"] == [[1.0, "Corrected"]]
    assert songlyrics.next_rewrite() is None  # corrected lyrics are never written again


def test_lyrics_from_people_without_times_are_not_called_auto_generated(client, song_without_lyrics, monkeypatch):
    import joint

    monkeypatch.setattr(joint, "available", lambda: True)
    monkeypatch.setattr(joint, "write", lambda *a: joint.Written([(1.0, "Thinnava")], [None], {"id": 7, "plainLyrics": "Thinnava"}))
    songlyrics.look_again(songlyrics.next_due())
    found = client.get(f"/api/lyrics/{song_without_lyrics}").json()
    assert (found["auto"], found["editable"], found["lines"]) == (False, False, [[1.0, "Thinnava"]])
    assert songlyrics.next_rewrite() is None and due_now() is not None  # LRCLIB may get timed ones


def test_lrclib_lines_are_put_where_they_are_sung_and_missing_ones_are_written(laptop, monkeypatch):
    import joint
    import test_sections
    import trim

    monkeypatch.setattr(joint, "available", lambda: True)
    lines, extra = test_sections.LINES, test_sections.EXTRA
    raw = "\n".join(f"[00:{4 * n:02}.00] {line}" for n, line in enumerate(lines))
    right = [[14.0 + 4 * n, line] for n, line in enumerate(lines)]
    words = test_sections.sung(lines, 14.0) + test_sections.sung(extra, 60.0)
    singing = {"language": "te", "words": words, "sure": -0.2, "sung": [(13.0, 80.0)], "talk": [0.8] * 40}
    monkeypatch.setattr(joint, "listen", lambda *a, **k: singing)
    monkeypatch.setattr(joint, "listen_ahead", lambda songs: None)
    track_id = 1

    def put(shown):
        with main.get_conn() as conn:
            conn.execute("DELETE FROM lyrics WHERE track_id = ?", (track_id,))
            conn.execute("INSERT INTO lyrics(track_id, state, raw, lines, words, cuts, message) VALUES (?, 'trimmed', ?, ?, '[null]', '[[2.0, 5.0, \"start\"]]', 'Cut')",
                         (track_id, raw, json.dumps(shown)))
            conn.execute("UPDATE tracks SET duration = 90 WHERE id = ?", (track_id,))

    def stored():
        with main.get_conn() as conn:
            return conn.execute("SELECT * FROM lyrics WHERE track_id = ?", (track_id,)).fetchone()

    with main.get_conn() as conn:
        before = conn.execute("SELECT duration FROM tracks WHERE id = ?", (track_id,)).fetchone()[0]
    try:
        put([[at * 1.3, line] for at, line in right])
        row = songlyrics.next_unchecked()
        assert songlyrics.check(row) == "lines moved, 2 lines written"
        now, found = stored(), songlyrics.get(track_id)
        shown, uncut = json.loads(now["lines"]), json.loads(now["lines_uncut"])
        assert [text for _, text in shown[: len(lines)]] == lines and all(abs(a[0] - b[0]) < 0.5 for a, b in zip(shown, right))
        assert [round(trim.after_cuts(at, [(2.0, 5.0)]), 2) for at, _ in uncut] == [at for at, _ in shown]
        assert (found["written"], found["editable"], found["auto"]) == ([len(lines), len(lines) + 1], True, False)
        assert songlyrics.next_unchecked() is None and songlyrics.check(row) == "changed meanwhile"

        with main.get_conn() as conn:
            conn.execute("UPDATE lyrics SET writer = '' WHERE track_id = ?", (track_id,))
        assert songlyrics.check(songlyrics.next_unchecked()) == "times kept, 2 lines written"  # still marked after another check
        assert (stored()["written"], stored()["lines"]) == (now["written"], now["lines"])

        # Corrected by hand: nothing touches it any more, and the uncut song keeps matching times
        assert laptop.put(f"/api/lyrics/{track_id}", json={"lines": shown[:-1]}).status_code == 200
        now = stored()
        assert (now["state"], now["written"], songlyrics.next_unchecked()) == ("edited", "[]", None)
        assert [round(trim.after_cuts(at, [(2.0, 5.0)]), 2) for at, _ in json.loads(now["lines_uncut"])] == [at for at, _ in shown[:-1]]

        put(right)
        singing["talk"] = [0.0] * 40  # the same words, but spoken
        assert songlyrics.check(songlyrics.next_unchecked()).endswith("0 lines written") and stored()["written"] == "[]"
        put(right)
        monkeypatch.setattr(joint, "listen", lambda *a, **k: (_ for _ in ()).throw(joint.Busy("voice")))
        for _ in range(songlyrics.WRITER_TRIES + 1):  # being busy doesn't use up the tries
            with pytest.raises(joint.Busy):
                songlyrics.check(songlyrics.next_unchecked())
    finally:
        with main.get_conn() as conn:
            conn.execute("DELETE FROM lyrics WHERE track_id = ?", (track_id,))
            conn.execute("UPDATE tracks SET duration = ? WHERE id = ?", (before, track_id))


@pytest.mark.parametrize(
    "info, movie",
    [
        ({"title": 'Boom Boom - From "Dude (Telugu)"', "description": "Movie: Other"}, "Dude"),
        ({"title": "Namaste", "album": "DC (Original Motion Picture Soundtrack)"}, "DC"),
        ({"title": "Cucumba", "album": "Beast (Original Background Score)"}, "Beast"),
        ({"title": "Ammaye Sannaga", "description": "Movie Details:\nMovie Name: Kushi\nCast: X"}, "Kushi"),
        ({"title": "Sweety Sweety", "description": "Album/Movie:Race Gurram \nSong: Sweety"}, "Race Gurram"),
        ({"title": "Mutyala Dhaarani", "description": "Movie - 7th Sense"}, "7th Sense"),
        ({"title": "Chakkani Bike Undi || Julayi Movie Song || Allu Arjun, Ileana"}, "Julayi"),
        ({"title": "Sweety Sweety Video Song |Race Gurram Video Songs | Allu Arjun"}, "Race Gurram"),
        ({"title": "Soniya Soniya Video Song | Ratchagan Tamil Movie | Nagarjuna"}, "Ratchagan"),
        ({"title": "Rooba Rooba Video Song | Orange - ఆరెంజ్ Telugu Movie Songs | Ram Charan"}, "Orange"),
        ({"title": "Yenno Yenno : Malli Malli Idi Rani Roju Full Video Songs"}, "Malli Malli Idi Rani Roju"),
        ({"title": "Final Battle", "description": "Movie: Pushpa 2 The Rule OST"}, "Pushpa 2 The Rule"),
        # Nothing here names a film, so none may be guessed
        ({"title": "Sundari (Official Video) Sanju Rathod | G-Spark | Marathi Song 2025"}, ""),
        ({"title": "Aane Wala Star", "album": "Aane Wala Star"}, ""),
        ({"title": "Chitti Nadumune Full Video Song Hd | Latest Telugu Video Songs"}, ""),
        ({"title": "Rap", "description": "Film Credits:\nFULL LENGTH MOVIES - http://goo.gl/x\nMovies : https://youtube.com/x"}, ""),
        ({"title": None, "album": None, "description": None}, ""),
    ],
)
def test_film_is_read_from_youtube_details(info, movie):
    assert importer.find_movie(info) == movie
    assert importer.describe(info)["movie"] == movie


def test_composer_and_singer_are_edited_and_searched_separately(client):
    def found(q, scope):
        return [t["title"] for t in client.get("/api/tracks", params={"q": q, "scope": scope}).json()["tracks"]]

    got = client.patch("/api/tracks/1/tags", json={"music_director": "Thaman S", "singer": "Sid Sriram"}).json()
    assert (got["music_director"], got["singer"], got["artist"]) == ("Thaman S", "Sid Sriram", "Thaman S")
    assert found("Sid Sriram", "singer") == ["Keka"] and found("Thaman S", "music_director") == ["Keka"]
    assert found("Thaman S", "singer") == [] and found("Sid Sriram", "all") == ["Keka"]
    # Changing only the singer keeps the composer shown under the song
    assert client.patch("/api/tracks/1/tags", json={"singer": "Karthik"}).json()["artist"] == "Thaman S"
    assert client.patch("/api/tracks/2/tags", json={"mood": "Gym"}).json()["artist"] == "Mani Sharma"


def test_composer_and_singer_of_a_new_song_are_saved(client, laptop, monkeypatch):
    fake_youtube(monkeypatch)
    text = f"url,composer,singer\n{LINK},Thaman S,Karthik\n"
    assert laptop.post("/api/imports/csv", json={"csv": text}).json()["queued"] == 1
    with main.get_conn() as conn:
        chosen = importer.json.loads(conn.execute("SELECT details FROM imports").fetchone()[0])
        track_id, _ = importer.download(VID, chosen)
        row = conn.execute("SELECT artist, music_director, singer FROM tracks WHERE id = ?", (track_id,)).fetchone()
    assert tuple(row) == ("Thaman S", "Thaman S", "Karthik")
    for path in importer.SONGS_DIR.rglob(f"*{VID}*"):
        path.unlink()
    (importer.COVERS_DIR / f"{VID}.jpg").unlink(missing_ok=True)

@pytest.mark.parametrize("address, field", [("/api/rag/query", "query"), ("/api/voice/resolve", "text")])
def test_a_request_full_of_spaces_is_answered_quickly(client, address, field):
    begin = time.perf_counter()
    res = client.post(address, json={field: "play" + " " * 200_000 + "songs" + " x" * 50_000})
    assert res.status_code == 200
    assert time.perf_counter() - begin < 2  # it took minutes


def test_only_spare_spaces_and_a_very_long_tail_are_cut_from_a_request():
    assert main.tidy_request("  play   Devara\tsongs ") == "play Devara songs"
    assert main.tidy_request("a" * 299 + " b c") == "a" * 299 + " "
