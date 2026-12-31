"""Comparing library songs with YouTube and Apple, with made-up answers from both."""
import json

import pytest

from test_app import SONGS, client  # noqa: F401
from test_catalogue import song

import catalogue
import identify
import importer
import main
import prepare
import review
import songlyrics
from fastapi.testclient import TestClient


@pytest.fixture()
def home(client, monkeypatch):  # noqa: F811
    with main.get_conn() as conn:
        conn.execute("DELETE FROM reviews")
        conn.execute("DELETE FROM tracks WHERE id > 2")
        conn.execute("UPDATE tracks SET filename = title || '.mp3', duration = 250, music_director = '', singer = ''")
        conn.execute("UPDATE tracks SET youtube_url = 'https://youtu.be/abcdefghij1' WHERE id = 1")
    video = {"title": "Keka Video Song | Raghavendra", "description": "Music: Mani Sharma\nSinger: Karthik", "duration": 250}
    monkeypatch.setattr(importer, "_look_up", lambda vid: dict(video))
    shelf = [song("Keka", "Raghavendra", "Karthik", 250), song("Keka", "Pellikani Prasad", "Jassie Gift", 400)]
    monkeypatch.setattr(catalogue, "_fetch", lambda term: shelf if "keka" in term.lower() else [])
    monkeypatch.setattr(catalogue, "PACE", 0)
    monkeypatch.setattr(identify, "identify", lambda path, **options: {"sure": identify.UNSURE, "details": {}, "facts": []})
    c = TestClient(main.app, base_url="http://localhost", client=("127.0.0.1", 5000))
    c.video, c.shelf = video, shelf
    return c


def run():
    review.start()
    review._worker.join(20)
    assert not review._worker.is_alive()


def test_sources_are_rated_side_by_side(home):
    got = home.post("/api/tracks/1/compare").json()
    [singer, *_] = got["options"]["singer"]
    assert (singer["value"], singer["sources"], singer["rating"]) == ("Karthik", ["YouTube", "Apple"], 3)
    assert set(singer["facts"]) >= {"film", "length", "singer"}
    [composer] = got["options"]["music_director"]
    assert (composer["value"], composer["sources"], composer["rating"]) == ("Mani Sharma", ["YouTube"], 2)
    assert "Your library" in got["options"]["movie"][0]["sources"]


def test_another_songs_video_is_not_trusted(home):
    home.video["title"] = "Parvati Full Song | Hanuman Ansh"
    got = home.post("/api/tracks/1/compare").json()
    assert got["note"] == review.WRONG_VIDEO
    assert all("YouTube" not in o["sources"] for found in got["options"].values() for o in found)


def test_a_check_fills_empty_details_and_asks_about_the_rest(home):
    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET singer = 'Someone Else' WHERE id = 1")
    run()
    got = home.get("/api/reviews").json()
    assert (got["checked"], got["total"], got["open"], [i["id"] for i in got["items"]]) == (2, 2, 1, [1])
    song = home.get("/api/tracks/1").json()
    assert (song["singer"], song["music_director"], song["title"]) == ("Someone Else", "Mani Sharma", "Keka")
    saved = home.post("/api/reviews/1", json={"singer": "Karthik"}).json()
    assert (saved["singer"], saved["movie"], saved["title"]) == ("Karthik", "Raghavendra", "Keka")
    assert home.get("/api/reviews").json()["open"] == 0


def test_keeping_a_song_closes_it_unchanged(home):
    run()
    before = home.get("/api/tracks/1").json()
    assert home.post("/api/reviews/1", json={}).json() == before
    assert home.get("/api/reviews").json()["open"] == 0


def test_keeping_several_songs_closes_only_those(home):
    with main.get_conn() as conn:
        conn.executemany("INSERT INTO reviews(track_id, state, found) VALUES (?, 'open', ?)", [(i, '{"options": {}, "note": ""}') for i in (1, 2)])
    before = home.get("/api/tracks").json()
    got = home.post("/api/reviews/keep", json={"ids": [1]}).json()
    assert (got["open"], [i["id"] for i in got["items"]]) == (1, [2])
    assert home.post("/api/reviews/keep", json={"ids": [2, 999]}).json()["open"] == 0
    assert home.get("/api/tracks").json() == before
    away = TestClient(main.app, base_url="http://example.com", client=("8.8.8.8", 5000))
    assert away.post("/api/reviews/keep", json={"ids": [1]}).status_code == 403


def test_check_continues_after_apple_was_unreachable(home, monkeypatch):
    answers = catalogue._fetch

    def down(term):
        raise catalogue.CatalogueUnavailable("offline")

    monkeypatch.setattr(catalogue, "_fetch", down)
    run()
    got = home.get("/api/reviews").json()
    assert got["checked"] == 0 and "could not be reached" in got["problem"] and not got["checking"]
    assert home.post("/api/tracks/1/compare").status_code == 503
    monkeypatch.setattr(catalogue, "_fetch", answers)
    run()
    assert home.get("/api/reviews").json()["checked"] == 2


def test_reviews_are_for_the_home_network_only(home):
    away = TestClient(main.app, base_url="http://example.com", client=("8.8.8.8", 5000))
    assert away.get("/api/reviews").status_code == 403 and away.post("/api/reviews/start", json={}).status_code == 403


def test_the_songs_own_language_picks_between_dubbed_versions(monkeypatch):
    dubbed = [song("Guns and Roses", "OG", "Deepak Blue", 253, "Tamil"), song("Guns and Roses", "OG", "Harsha Darivemula", 253, "Telugu")]
    monkeypatch.setattr(catalogue, "_fetch", lambda term: dubbed)
    info = {"title": "Guns and Roses", "duration": 253}
    assert catalogue.check(info, "OG", language="Telugu")[0]["artist"] == "Harsha Darivemula"
    assert catalogue.check(info, "OG", language="Tamil")[0]["artist"] == "Deepak Blue"


def test_a_dubbed_version_ranks_below_the_songs_own_language(monkeypatch):
    dubbed = [song("Guns and Roses", "OG", "Deepak Blue", 253, "Tamil"), song("Guns and Roses", "OG", "Harsha Darivemula", 253, "Telugu")]
    monkeypatch.setattr(catalogue, "_fetch", lambda term: dubbed)
    info = {"title": "Guns and Roses", "duration": 253, "description": "Telugu: Harsha Darivemula. Tamil: Deepak Blue"}
    assert catalogue.rank(info, "OG", language="Telugu")[1][0]["artist"] == "Harsha Darivemula"


def test_unsure_answers_are_shown_only_where_something_is_missing():
    def found(rating, *sources):
        return {"value": "X", "sources": list(sources), "rating": rating, "facts": []}

    empty = {f: [] for f in importer.CHOICES}
    assert review.differs({**empty, "movie": [found(1, "Apple")]})
    assert not review.differs({**empty, "movie": [found(1, "Apple"), found(0, "Your library")]})
    assert review.differs({**empty, "movie": [found(2, "Apple"), found(0, "Your library")]})
    assert not review.differs({**empty, "movie": [found(3, "Apple", "Your library")]})


def test_repeated_words_and_the_librarys_spelling():
    assert catalogue.alike("Jimmy Jimmy Aaja", "Jimmy Jimmy Jimmy Aaja") and not catalogue.alike("Chiru Chiru", "Chiru Nama")
    got = importer.options({"music_director": "A.R. Rahman"}, [], {"music_director": "AR Rahman"})["music_director"]
    assert [(o["value"], o["sources"]) for o in got] == [("AR Rahman", ["YouTube", "Your library"])]


def fill(home):
    """The details part of "Fetch details and lyrics"."""
    review.ask_missing()
    review.start(check=False)
    review._worker.join(20)
    return {**home.get("/api/reviews").json(), **review.fetch_progress()}


def kept(track_id):
    """What fetching found but didn't ask about."""
    with main.get_conn() as conn:
        row = conn.execute("SELECT found FROM reviews WHERE track_id = ? AND state = 'same' AND json_extract(found, '$.kept')", (track_id,)).fetchone()
    return json.loads(row["found"])


def test_only_empty_details_are_filled_in(home):
    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET singer = 'My Singer', artist = 'Various Artists' WHERE id = 1")
        before = dict(conn.execute("SELECT * FROM tracks WHERE id = 1").fetchone())
    got = fill(home)
    assert (got["filled"], got["details"], got["fetching"]) == (1, 0, False)
    with main.get_conn() as conn:
        after = dict(conn.execute("SELECT * FROM tracks WHERE id = 1").fetchone())
    assert after == {**before, "music_director": "Mani Sharma", "artist": "Mani Sharma", "fill_details": review.FILLED}


def test_doubtful_details_are_filled_with_the_best_answer(home):
    def option(value, rating):
        return {"value": value, "sources": ["Apple"] if rating else ["Your library"], "rating": rating, "facts": []}

    def fill_in(note="", **offered):
        with main.get_conn() as conn:
            conn.execute("UPDATE tracks SET singer = '', movie = 'My Film', language = 'Unknown' WHERE id = 1")
            track = conn.execute("SELECT * FROM tracks WHERE id = 1").fetchone()
        found = {"note": note, "options": {**{f: [] for f in importer.CHOICES}, **offered}}
        review._fill(track, found)
        song = home.get("/api/tracks/1").json()
        return song["singer"], song["movie"], song["language"], found.get("guessed", {})

    assert fill_in(singer=[option("A", 1)]) == ("A", "My Film", "Unknown", {"singer": "A"})
    assert fill_in(singer=[option("A", 2), option("B", 2)])[::3] == ("A", {"singer": "A"})
    assert fill_in(singer=[option("A", 2), option("B", 1)])[::3] == ("A", {})
    assert fill_in(review.WRONG_VIDEO, singer=[option("A", 3)])[::3] == ("A", {"singer": "A"})
    assert fill_in(movie=[option("Other", 3)], language=[option("Unknown", 0)]) == ("", "My Film", "Unknown", {})


def test_a_guessed_language_is_shown_but_not_used_for_lyrics(home, monkeypatch):
    def compare(track, patient=False):
        guess = {"value": "Tamil", "sources": ["Apple"], "rating": 1, "facts": []}
        return {"note": "", "options": {**{f: [] for f in importer.CHOICES}, "language": [guess]}}

    monkeypatch.setattr(review, "compare", compare)
    monkeypatch.setattr(review, "_unknown", lambda track, found: False)
    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET language = 'Unknown' WHERE id = 1")
    for _ in range(2):  # a second fetch doesn't make it certain
        assert fill(home)["open"] == 0
        assert home.get("/api/tracks/1").json()["language"] == "Tamil" and review.sung_in(1, "Tamil") == ""
    home.post("/api/reviews/1", json={"language": "Tamil"})
    assert review.sung_in(1, "Tamil") == "Tamil"  # the user said so


def test_filling_in_continues_after_a_restart_unless_stopped(home, monkeypatch):
    answers = catalogue._fetch

    def down(term):
        raise catalogue.CatalogueUnavailable("offline")

    monkeypatch.setattr(catalogue, "_fetch", down)
    got = fill(home)
    assert got["details"] == 2 and got["problem"] and got["filled"] == 0
    monkeypatch.setattr(catalogue, "_fetch", answers)
    review.resume()
    review._worker.join(20)
    assert review.fetch_progress()["filled"] == 1
    review.ask_missing()
    left = review.fetch_progress()["details"]
    assert home.post("/api/reviews/stop").status_code == 200 and review.fetch_progress()["details"] == left > 0
    monkeypatch.setattr(review, "start", lambda **options: pytest.fail("it went on by itself"))
    review.resume()


def test_details_continue_where_they_were_stopped(home):
    with main.get_conn() as conn:
        conn.execute("INSERT INTO tracks(id, filename, title) VALUES (3, 'three.mp3', 'Three')")
        conn.execute("UPDATE tracks SET movie = ''")
        ids = [r["id"] for r in conn.execute("SELECT id FROM tracks ORDER BY id")]
        marks = [review.FILLED, review.WAITING, review.LISTEN]
        conn.executemany("UPDATE tracks SET fill_details = ? WHERE id = ?", list(zip(marks, ids)))

    def now():
        with main.get_conn() as conn:
            return [r["fill_details"] for r in conn.execute("SELECT fill_details FROM tracks ORDER BY id")]

    before = now()
    review.stop()
    assert review.fetch_progress()["details"] == 2 and review._next()[0] is None
    review.ask_missing(more=True)
    assert now() == before  # and what was found before still counts
    review.stop()
    with main.get_conn() as conn:  # the user fills one in
        conn.execute("UPDATE tracks SET movie = 'x', music_director = 'x', singer = 'x', language = 'Telugu' WHERE id = ?", (ids[1],))
    assert review.fetch_progress()["details"] == 1
    review.ask_missing(more=True)
    assert now() == [review.FILLED, 0, review.LISTEN]


DETAILS = {"title": "Rahasyam", "movie": "", "music_director": "ozzie", "singer": "Kavin Lavari", "language": "Telugu"}


@pytest.fixture()
def nameless(home, monkeypatch):
    """Song 2 is "track 01", and `home.heard` is what listening finds."""
    with main.get_conn() as conn:
        conn.execute("DELETE FROM tracks WHERE id = 1")
        conn.execute("UPDATE tracks SET title = 'track 01', filename = 'track 01.mp3', artist = 'Unknown Artist', movie = '', language = 'Unknown', youtube_url = '', yt_id = 'local_0'")
    home.asked = []
    home.heard = {"sure": identify.SURE, "details": dict(DETAILS), "facts": ["Apple: length", "Apple: sound", "YouTube: title"]}
    monkeypatch.setattr(identify, "identify", lambda path, **options: home.asked.append(path.name) or home.heard)
    return home


def test_a_song_without_a_known_name_is_listened_to(nameless):
    got = fill(nameless)
    song = nameless.get("/api/tracks/2").json()
    assert (song["title"], song["singer"], song["music_director"], song["language"], song["artist"]) == ("Rahasyam", "Kavin Lavari", "ozzie", "Telugu", "ozzie")
    assert (got["filled"], got["details"], got["open"], kept(2)["note"]) == (1, 0, 0, review.HEARD_SURE)
    best = kept(2)["options"]["title"][0]
    assert (best["value"], best["sources"], best["rating"], best["facts"]) == ("Rahasyam", [review.LISTENED, "Your library"], 3, ["length", "sound"])
    assert nameless.post("/api/reviews/2", json={"title": "Rahasyam"}).json()["title"] == "Rahasyam"


def test_a_likely_song_fills_in_its_details_as_guesses(nameless):
    nameless.heard["sure"] = identify.LIKELY
    got = fill(nameless)
    song = nameless.get("/api/tracks/2").json()
    assert (song["title"], song["singer"], song["music_director"], song["language"]) == ("Rahasyam", "Kavin Lavari", "ozzie", "Telugu")
    assert (got["filled"], got["open"], kept(2)["note"]) == (1, 0, review.HEARD_LIKELY)
    assert set(kept(2)["guessed"]) == {"title", "singer", "music_director", "language"}


def test_fetching_asks_nothing(nameless):
    got = fill(nameless)
    song = nameless.get("/api/tracks/2").json()
    assert (got["filled"], got["open"], got["checked"]) == (1, 0, 1)
    assert (song["title"], song["singer"]) == ("Rahasyam", "Kavin Lavari")
    assert review.heard_title(2) == "Rahasyam"  # lyrics still look under the real title


def test_fetching_closes_open_questions_and_fills_songs_kept_while_empty(home):
    empty = json.dumps({"note": "", "options": {f: [] for f in importer.CHOICES}})
    for state in ("open", "done"):
        with main.get_conn() as conn:
            conn.execute("UPDATE tracks SET singer = '', music_director = '' WHERE id = 1")
            conn.execute("INSERT OR REPLACE INTO reviews(track_id, state, found) VALUES (1, ?, ?)", (state, empty))
        assert fill(home)["open"] == 0
        assert home.get("/api/tracks/1").json()["singer"] == "Karthik"


def test_only_a_title_that_is_the_files_name_is_replaced(home):
    def title(now, filename="Merise Merise Video Song.mp3"):
        with main.get_conn() as conn:
            conn.execute("UPDATE tracks SET title = ?, filename = ? WHERE id = 1", (now, filename))
            track = conn.execute("SELECT * FROM tracks WHERE id = 1").fetchone()
        options = [{"value": "Merise Merise", "sources": ["Apple"], "rating": 1, "facts": []}, {"value": now, "sources": ["Your library"], "rating": 0, "facts": []}]
        found = {"note": "", "options": {**{f: [] for f in importer.CHOICES}, "title": options}}
        review._fill(track, found)
        return home.get("/api/tracks/1").json()["title"], [o["sources"] for o in found["options"]["title"]]

    assert title("Merise Merise Video Song") == ("Merise Merise", [["Apple", "Your library"], ["File name"]])
    assert title("My own title") == ("My own title", [["Apple"], ["Your library"]])


def test_check_my_songs_shows_what_fetching_kept(nameless):
    fill(nameless)
    run()
    [item] = nameless.get("/api/reviews").json()["items"]
    assert item["note"] == review.HEARD_SURE and len(nameless.asked) == 1  # without listening again


def test_details_that_are_there_are_never_replaced(nameless):
    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET singer = 'My Singer' WHERE id = 2")
    fill(nameless)
    assert nameless.get("/api/tracks/2").json()["singer"] == "My Singer"
    assert {o["value"] for o in kept(2)["options"]["singer"]} == {"My Singer", "Kavin Lavari"}


def test_an_unrecognised_song_is_no_question(nameless):
    nameless.heard = {"sure": identify.UNSURE, "details": {}, "facts": []}
    got = fill(nameless)
    assert (got["open"], got["details"], got["fetching"], nameless.asked) == (0, 0, False, ["track 01.mp3"])


def test_songs_with_a_known_name_and_plain_checks_need_no_listening(nameless):
    run()
    assert nameless.asked == []
    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET title = 'Keka', filename = 'Keka.mp3', movie = 'Raghavendra', duration = 250")
    fill(nameless)
    assert nameless.asked == []


def test_listening_continues_after_a_restart_unless_stopped(nameless, monkeypatch):
    def busy(path, **options):
        raise review.joint.Busy("spoken commands")

    answer = identify.identify
    monkeypatch.setattr(identify, "identify", busy)
    got = fill(nameless)
    assert (got["details"], got["fetching"]) == (1, False) and "Spoken commands" in got["problem"]
    monkeypatch.setattr(identify, "identify", answer)
    review.resume()
    review._worker.join(20)
    assert review.fetch_progress()["filled"] == 1
    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET fill_details = ?", (review.LISTEN,))
    assert nameless.post("/api/reviews/stop").status_code == 200 and review._next()[0] is None


def test_an_answer_after_stop_is_not_used(nameless, monkeypatch):
    monkeypatch.setattr(identify, "identify", lambda path, **options: review.stop() or nameless.heard)
    assert fill(nameless)["filled"] == 0 and nameless.get("/api/tracks/2").json()["singer"] == ""


def test_only_one_song_is_listened_to_at_a_time():
    import threading
    import time
    import voice

    now, most = [], []

    @voice.one_at_a_time
    def listen(inner=False):
        now.append(1)
        most.append(len(now))
        time.sleep(0.02)
        now.pop()

    threads = [threading.Thread(target=listen) for _ in range(4)]
    [t.start() for t in threads]
    [t.join(5) for t in threads]
    assert most == [1] * 4


@pytest.fixture()
def lyrics_too(nameless, monkeypatch):
    """Lyrics were asked for as well; `nameless.titles` is what they are searched under. No worker runs by itself."""
    monkeypatch.setattr(importer, "start_worker", lambda: None)
    nameless.titles = []

    def none(source, target, title, *rest):
        nameless.titles.append(title)
        return prepare.Prepared("none", "No timed lyrics found")

    monkeypatch.setattr(prepare, "prepare", none)
    monkeypatch.setattr(songlyrics, "_write", lambda path, song: prepare.Prepared("heard", "Written", before=[(1.0, "la")], lines=[(1.0, "la")]))
    with main.get_conn() as conn:
        conn.execute("DELETE FROM lyrics")
        conn.execute("UPDATE tracks SET missing = 0")
    songlyrics.ask_missing()
    yield nameless
    with main.get_conn() as conn:
        conn.execute("DELETE FROM lyrics")


def look():
    while due := songlyrics.next_due():
        songlyrics.look_again(due)


def test_lyrics_wait_for_the_details_and_use_the_real_title(lyrics_too, monkeypatch):
    during, answer = [], identify.identify

    def listen(path, **options):
        during.append(songlyrics.next_due())
        return answer(path)

    monkeypatch.setattr(identify, "identify", listen)
    fill(lyrics_too)
    assert during == [None]
    look()
    assert lyrics_too.titles == ["Rahasyam"] and lyrics_too.get("/api/tracks/2").json()["title"] == "Rahasyam"


def test_lyrics_go_on_if_the_details_stopped(lyrics_too, monkeypatch):
    def down(term):
        raise catalogue.CatalogueUnavailable("offline")

    monkeypatch.setattr(catalogue, "_fetch", down)
    assert fill(lyrics_too)["details"] == 1
    look()
    assert lyrics_too.titles == ["track 01"]


def test_a_title_the_user_picked_is_searched_again(lyrics_too):
    lyrics_too.heard["sure"] = identify.LIKELY
    fill(lyrics_too)
    look()
    lyrics_too.post("/api/reviews/2", json={"title": "Another Name"})
    look()
    assert lyrics_too.titles == ["Rahasyam", "Another Name"]


def test_a_title_the_user_refused_is_not_searched(lyrics_too):
    fill(lyrics_too)
    lyrics_too.post("/api/reviews/2", json={"title": "track 01"})  # back to the file's name
    look()
    assert lyrics_too.titles == ["track 01"]
