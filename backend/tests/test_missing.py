"""The "Fetch details and lyrics" button, its lyrics part: only songs without lyrics are looked up, and their files stay as they are."""
import threading

from fastapi.testclient import TestClient
import pytest

import hear
import importer
import indexer
import joint
import main
import prepare
import songlyrics
from prepare import Prepared
from test_scan import flac, folder, mp3  # noqa: F401

LINES = '[[1.0, "Mine"]]'
URL = "/api/fetch"


@pytest.fixture()
def laptop(folder, monkeypatch):  # noqa: F811
    monkeypatch.setattr(main.review, "start", lambda **options: None)  # test_review.py is about details
    monkeypatch.setattr(joint, "halted", threading.Event())
    monkeypatch.setattr(importer, "start_worker", lambda: None)
    for name in ("new", "unclear", "has", "edited", "gone"):
        mp3(folder / f"{name}.mp3")
    indexer.index_library()
    with indexer.get_conn() as conn:
        ids = {r["filename"][:-4]: r["id"] for r in conn.execute("SELECT id, filename FROM tracks")}
        for name, state, lines in (("unclear", "unclear", "[]"), ("has", "heard", LINES), ("edited", "edited", "[]")):
            conn.execute("INSERT INTO lyrics(track_id, state, lines) VALUES (?, ?, ?)", (ids[name], state, lines))
        conn.execute("UPDATE tracks SET missing = 1 WHERE id = ?", (ids["gone"],))
    return TestClient(main.app, base_url="http://localhost:8000", client=("127.0.0.1", 5000))


def rows():
    with indexer.get_conn() as conn:
        return {r["filename"][:-4]: dict(r) for r in conn.execute("SELECT t.filename, l.* FROM lyrics l JOIN tracks t ON t.id = l.track_id")}


def ask(client):
    assert client.post(URL).status_code == 200
    return songlyrics.missing_progress()


def details_done():
    with indexer.get_conn() as conn:
        conn.execute("UPDATE tracks SET fill_details = 0")


def work():
    done = []
    while due := songlyrics.next_due():
        done.append(due["filename"][:-4])
        songlyrics.look_again(due)
    return sorted(done)


def test_only_songs_without_lyrics_are_looked_up(laptop, folder, monkeypatch):  # noqa: F811
    before, cuts = rows(), []

    def found(source, target, title, artist, movie, language, model, cut):
        cuts.append(cut)
        return Prepared("fits", "Lyrics fit", 7, "x", [(1.0, "Found")], [(1.0, "Found")]) if source.stem == "new" else Prepared("none", "None")

    monkeypatch.setattr(prepare, "prepare", found)
    assert songlyrics.missing_progress() == {"missing": 2, "waiting": 0, "found": 0, "failed": 0}
    assert ask(laptop)["waiting"] == 2
    assert ask(laptop)["waiting"] == 2  # pressed twice
    assert work() == ["new", "unclear"] and cuts == [False, False]
    assert songlyrics.missing_progress() == {"missing": 1, "waiting": 0, "found": 1, "failed": 0}
    after = rows()
    assert (after["has"], after["edited"]) == (before["has"], before["edited"]) and "gone" not in after
    details_done()
    assert ask(laptop) == {"missing": 1, "waiting": 1, "found": 0, "failed": 0}
    assert work() == ["unclear"]


def test_one_song_is_looked_up_before_the_others_and_never_cut(laptop, monkeypatch):
    with indexer.get_conn() as conn:
        ids = {r["filename"][:-4]: r["id"] for r in conn.execute("SELECT id, filename FROM tracks")}
    before, cuts = rows(), []
    monkeypatch.setattr(prepare, "prepare", lambda *a: cuts.append(a[7]) or Prepared("fits", "Lyrics fit", 7, "x", [(1.0, "Found")], [(1.0, "Found")]))
    assert laptop.post(f"/api/lyrics/{ids['unclear']}").json() == {"status": "queued"}
    assert "new" not in rows() and work() == ["unclear"]  # only that song
    ask(laptop)
    assert laptop.post(f"/api/lyrics/{ids['new']}").json() == {"status": "queued"}  # also when it waits already
    due = songlyrics.next_due()
    assert due["filename"] == "new.mp3"
    assert laptop.post(f"/api/lyrics/{ids['new']}").json() == {"status": "working"} and songlyrics.next_due() is None
    songlyrics.look_again(due)
    assert cuts == [False, False]
    for name in ("new", "has", "edited", "gone"):
        assert laptop.post(f"/api/lyrics/{ids[name]}").status_code == 409
    assert laptop.post("/api/lyrics/999999").status_code == 409
    after = rows()
    assert (after["has"], after["edited"]) == (before["has"], before["edited"]) and "gone" not in after


def test_a_waiting_song_goes_ahead_when_it_is_asked_for(laptop):
    with indexer.get_conn() as conn:
        ids = {r["filename"][:-4]: r["id"] for r in conn.execute("SELECT id, filename FROM tracks")}
    for name in ("new", "unclear"):
        ask(laptop)
        with indexer.get_conn() as conn:
            conn.execute("UPDATE lyrics SET next_try = datetime('now', '-1 hour') WHERE asked = 1")
        laptop.post(f"/api/lyrics/{ids[name]}")
        assert songlyrics.next_due()["filename"] == f"{name}.mp3"


def test_the_list_of_added_songs_offers_lyrics_only_where_there_are_none(laptop):
    with indexer.get_conn() as conn:
        ids = {r["filename"][:-4]: r["id"] for r in conn.execute("SELECT id, filename FROM tracks")}
        for name in ("new", "has"):
            conn.execute("INSERT INTO imports(video_id, title, status, track_id) VALUES (?, ?, 'done', ?)", (name, name, ids[name]))
        conn.execute("INSERT INTO imports(video_id, title, status) VALUES ('deleted', 'deleted', 'done')")
    try:
        def seen():
            return {i["title"]: (i["no_lyrics"], i["step"]) for i in importer.progress()["items"]}

        assert seen() == {"new": (True, ""), "has": (False, importer.TIMING), "deleted": (False, "")}
        laptop.post(f"/api/lyrics/{ids['new']}")
        assert seen()["new"] == (False, importer.GETTING) and importer.progress()["writing"] == 1
    finally:
        with indexer.get_conn() as conn:
            conn.execute("DELETE FROM imports")


def test_no_internet_is_reported_and_tried_again(laptop, monkeypatch):
    def offline(*a):
        raise songlyrics.LyricsUnavailable(5)

    monkeypatch.setattr(prepare, "prepare", offline)
    laptop.post(URL)
    work()
    assert songlyrics.missing_progress() == {"missing": 2, "waiting": 0, "found": 0, "failed": 2}
    with indexer.get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM lyrics WHERE asked = 3 AND next_try < datetime('now', '+2 hours')").fetchone()[0] == 2


def test_a_song_nobody_knows_is_written_from_the_singing(laptop, monkeypatch):
    monkeypatch.setattr(prepare, "prepare", lambda *a: Prepared("none", "None"))
    monkeypatch.setattr(hear, "write", lambda path, language: [(1.0, "Heard")])
    laptop.post(URL)
    work()
    assert rows()["new"]["state"] == "heard" and rows()["unclear"]["state"] == "unclear"


def test_only_home_devices_may_ask(laptop):
    away = TestClient(main.app, base_url="http://localhost:8000", client=("8.8.8.8", 5000))
    assert away.get(URL).status_code == away.post(URL).status_code == away.post(URL + "/stop").status_code == 403


def test_other_file_types_can_be_read(tmp_path, monkeypatch):
    monkeypatch.setattr(prepare.lyrics, "search", lambda *a: [])
    assert prepare.prepare(flac(tmp_path / "a.flac"), tmp_path / "b.mp3", "Song").state == "none"


def test_a_song_that_must_stay_whole_is_not_even_planned_to_be_cut(tmp_path, monkeypatch):
    import faster_whisper
    from types import SimpleNamespace as NS

    record = {"id": 1, "syncedLyrics": "[00:01.00]La la", "duration": 3}
    monkeypatch.setattr(prepare.lyrics, "search", lambda *a: [record])
    monkeypatch.setattr(prepare.lyrics, "shortlist", lambda *a: [record])
    monkeypatch.setattr(faster_whisper, "decode_audio", lambda p: [])
    monkeypatch.setattr(prepare.align, "check_song", lambda *a: (record, NS(agree=1, usable=1, missing=[], extra=[]), []))
    monkeypatch.setattr(prepare.align, "place", lambda *a: [(1.0, "La la")])
    monkeypatch.setattr(prepare.trim, "plan", lambda *a: pytest.fail("a cut was planned"))
    done = prepare.prepare(mp3(tmp_path / "a.mp3"), tmp_path / "b.mp3", "Song", model=object(), cut=False)
    assert (done.state, done.song, done.lines) == ("fits", None, [(1.0, "La la")])


def test_the_first_start_fetches_nothing_by_itself(folder, monkeypatch):  # noqa: F811
    monkeypatch.setattr(main.review, "resume", lambda: None)
    monkeypatch.setattr(importer, "start_worker", lambda: None)
    monkeypatch.setattr(main.loudness, "start", lambda: None)
    mp3(folder / "one.mp3")
    mp3(folder / "two.mp3")
    main.on_startup()
    assert songlyrics.missing_progress() == {"missing": 2, "waiting": 0, "found": 0, "failed": 0}
    assert main.review.fetch_progress()["details"] == 0


def test_one_button_starts_details_before_lyrics_and_stop_ends_both(laptop, monkeypatch):
    order, before = [], rows()
    monkeypatch.setattr(main.review, "start", lambda **options: order.append(options))
    monkeypatch.setattr(importer, "start_worker", lambda: order.append("lyrics"))
    got = laptop.post(URL).json()
    assert order == [{"check": False}, "lyrics"]
    assert (got["running"], got["missing"], got["lyrics"], got["details"]) == (True, 2, 2, got["gaps"]) and got["gaps"] > 0
    got = laptop.post(URL + "/stop").json()
    assert (got["running"], got["missing"], got["lyrics"], got["details"]) == (False, 2, 2, got["gaps"])  # still to do
    assert songlyrics.next_due() is None and {k: v["state"] for k, v in rows().items()} == {k: v["state"] for k, v in before.items()}
    assert ask(laptop)["waiting"] == 2 and work() == ["new", "unclear"]


def test_stop_also_ends_the_song_being_worked_on(laptop, monkeypatch):
    monkeypatch.setattr(prepare, "prepare", lambda *a: Prepared("fits", "Lyrics fit", 7, "x", [(1.0, "Found")], [(1.0, "Found")]))
    laptop.post(URL)
    due = songlyrics.next_due()  # as after a restart, too: claimed, and nobody works on it
    got = laptop.post(URL + "/stop").json()
    assert (got["running"], got["lyrics"], got["missing"]) == (False, 2, 2)
    songlyrics.look_again(due)
    got = laptop.get(URL).json()
    assert (got["running"], got["lyrics"], got["missing"]) == (False, 2, 2)  # its result was not kept, so it is still to do


def test_after_stop_the_next_click_looks_only_at_songs_not_checked_yet(laptop, monkeypatch):
    monkeypatch.setattr(prepare, "prepare", lambda *a: Prepared("unclear", "Unclear"))
    laptop.post(URL)
    details_done()
    first = songlyrics.next_due()
    songlyrics.look_again(first)
    other = ({"new", "unclear"} - {first["filename"][:-4]}).pop()
    for _ in range(2):  # stopping twice loses nothing
        got = laptop.post(URL + "/stop").json()
        assert (got["running"], got["lyrics"], got["missing"], got["details"]) == (False, 1, 2, 0)
    assert songlyrics.next_due() is None
    got = laptop.post(URL).json()
    assert (got["running"], got["lyrics"], got["details"]) == (True, 1, 0)  # details aren't started over either
    assert work() == [other]
    assert laptop.get(URL).json()["lyrics"] == 0
    got = laptop.post(URL).json()  # all were checked: a new fetch looks at every song again
    assert got["lyrics"] == 2 and got["details"] == got["gaps"] > 0


def test_a_song_that_could_not_be_checked_is_left_for_the_next_click(laptop, monkeypatch):
    def offline(*a):
        raise songlyrics.LyricsUnavailable(5)

    monkeypatch.setattr(prepare, "prepare", offline)
    laptop.post(URL)
    details_done()
    songlyrics.look_again(songlyrics.next_due())
    got = laptop.post(URL + "/stop").json()
    assert (got["lyrics"], got["failed"]) == (2, 0)


def test_after_stop_no_work_on_songs_until_asked_again(laptop, monkeypatch):
    claimed = []

    class Rest(Exception):
        pass

    def rest(seconds):
        raise Rest

    monkeypatch.setattr(importer._wake, "wait", rest)
    for name in ("next_due", "next_untimed", "next_unchecked", "next_rewrite"):
        monkeypatch.setattr(songlyrics, name, lambda name=name: claimed.append(name))
    laptop.post(URL + "/stop")
    with pytest.raises(Rest):
        importer._work()
    assert claimed == []
    joint.halted.clear()
    with pytest.raises(Rest):
        importer._work()
    assert claimed == ["next_due", "next_untimed", "next_unchecked", "next_rewrite"]
