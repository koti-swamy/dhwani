"""Spaces: what each person has for themselves, and what all share."""
import json
import sqlite3
import subprocess
import sys
import os

import pytest
from fastapi.testclient import TestClient

import conftest  # noqa: F401  (sets up the temporary library)

import importer
import indexer
import loudness
import main
import spaces
import voice_resolver

loudness.start = lambda: None
importer.start_worker = lambda: None

HOME = {"base_url": "http://localhost", "client": ("127.0.0.1", 50000)}
SONGS = [("Keka", "Mani Sharma", "Mass"), ("River Song", "Someone", "Melody"), ("Temple Bells", "Another", "Devotional")]


@pytest.fixture()
def home():
    with TestClient(main.app, **HOME) as c:
        with main.get_conn() as conn:
            for table in ("playlists", "play_history", "imports", "import_spaces", "upload_spaces", "sync_events", "voice_learned", "tracks", "spaces"):
                conn.execute(f"DELETE FROM {table}")
            first = conn.execute("INSERT INTO spaces(name) VALUES ('My space')").lastrowid
            for i, (title, artist, category) in enumerate(SONGS, 1):
                conn.execute(
                    "INSERT INTO tracks(id, yt_id, filename, title, artist, category, mood) VALUES (?, ?, ?, ?, ?, ?, 'Drive')",
                    (i, f"video00000{i}", f"{i}.mp3", title, artist, category),
                )
            indexer.give(conn, first, [1, 2, 3])
        spaces._tries.clear()
        c.first = first
        yield c
        # All test files share one library: a PIN left on the first space would lock the next ones out
        with main.get_conn() as conn:
            conn.execute("UPDATE spaces SET pin_hash = '', pin_salt = ''")


def make(home, name, **more):
    made = home.post("/api/spaces", json={"name": name, **more})
    assert made.status_code == 200, made.text
    made = made.json()
    return made["id"], {"X-Dhwani-Space": str(made["id"]), "X-Dhwani-Space-Key": made["key"]}


def tracks(home, headers=None):
    return {t["id"]: t for t in home.get("/api/tracks", headers=headers).json()["tracks"]}


def test_new_space_starts_with_all_songs_or_none(home):
    full, _ = make(home, "Amma", start="all")
    empty, in_empty = make(home, "Nanna")
    shown = {s["id"]: (s["name"], s["songs"], s["locked"]) for s in home.get("/api/spaces").json()["spaces"]}
    assert shown == {home.first: ("My space", 3, False), full: ("Amma", 3, False), empty: ("Nanna", 0, False)}
    assert len(tracks(home, in_empty)) == 3  # all songs are always sent, with who has them
    assert tracks(home, in_empty)[1]["space_ids"] == [home.first, full]
    assert home.post("/api/spaces", json={"name": " amma "}).status_code == 409
    assert home.post("/api/spaces", json={"name": "  "}).status_code == 400


def test_songs_are_added_and_taken_out_without_touching_others(home):
    space, mine = make(home, "Amma")
    assert home.post("/api/spaces/songs", json={"track_ids": [1, 2, 99]}, headers=mine).json()["songs"] == 2
    home.post("/api/tracks/1/like", headers=mine)
    assert home.post("/api/spaces/songs", json={"track_ids": [1], "add": False}, headers=mine).json()["songs"] == 1
    got = tracks(home, mine)
    assert got[1]["space_ids"] == [home.first] and got[1]["liked"] is True  # the like stays
    assert got[2]["space_ids"] == [home.first, space]


def test_everything_personal_is_apart(home):
    _, mine = make(home, "Amma", start="all")
    assert home.post("/api/tracks/1/like", headers=mine).json()["liked"] is True
    assert home.post("/api/tracks/2/play", headers=mine).json()["plays"] == 1
    made = home.post("/api/playlists", json={"name": "Hers", "track_ids": [1]}, headers=mine).json()
    home.put("/api/queue", json={"track_ids": [3, 1], "current_index": 1}, headers=mine)
    assert (tracks(home, mine)[1]["liked"], tracks(home, mine)[2]["plays"]) == (True, 1)
    assert (tracks(home)[1]["liked"], tracks(home)[2]["plays"]) == (False, 0)
    assert home.get("/api/queue", headers=mine).json()["track_ids"] == [3, 1]
    assert home.get("/api/queue").json()["track_ids"] == []
    assert home.get("/api/playlists").json()["playlists"] == []
    assert home.patch(f"/api/playlists/{made['id']}", json={"name": "Stolen"}).status_code == 404
    home.delete(f"/api/playlists/{made['id']}")
    assert [p["name"] for p in home.get("/api/playlists", headers=mine).json()["playlists"]] == ["Hers"]
    assert [t["id"] for t in home.get("/api/tracks?liked=true", headers=mine).json()["tracks"]] == [1]
    assert home.get("/api/tracks?liked=true").json()["tracks"] == []


def test_likes_from_a_phone_reach_their_own_space(home):
    space, mine = make(home, "Amma", pin="1234")
    event = {"id": "abcdefgh1", "kind": "like", "track_id": 1, "liked": True, "at": 1_700_000_000_000}
    assert home.post("/api/sync", json={"events": [event]}, headers=mine).json()["tracks"][0]["liked"] is True
    play = {"id": "abcdefgh2", "kind": "play", "track_id": 1, "at": 1_700_000_000_000}
    # The phone has left the locked space since: taken, but nothing is told about it
    assert home.post("/api/sync", json={"events": [play]}, headers={"X-Dhwani-Space": str(space)}).json() == {"tracks": []}
    assert (tracks(home, mine)[1]["liked"], tracks(home, mine)[1]["plays"]) == (True, 1)
    assert tracks(home)[1]["plays"] == 0


def test_search_ai_and_voice_follow_the_space(home):
    _, mine = make(home, "Amma")
    home.post("/api/spaces/songs", json={"track_ids": [3]}, headers=mine)

    def ask(query, scope):
        return home.post("/api/rag/query", json={"query": query, "scope": scope}, headers=mine).json()

    assert [ask("river song", "space")[k] for k in ("count", "elsewhere")] == [0, 1]
    assert [ask("river song", "all")[k] for k in ("count", "elsewhere")] == [1, 0]
    assert ask("temple bells", "space")["track_ids"] == [3]
    assert ask("play something", "space")["track_ids"] == [3]
    found = home.post("/api/ai/playlist", json={"prompt": "songs", "scope": "space", "model": "none"}, headers=mine).json()
    assert found["track_ids"] == [3]
    heard = lambda scope: home.post("/api/voice/resolve", json={"text": "play keyka", "scope": scope}, headers=mine).json()  # noqa: E731
    assert heard("all")["corrected"] == "play Keka" and heard("space")["corrected"] != "play Keka"


def test_a_song_outside_the_space_is_not_taken_for_one_inside(home):
    _, mine = make(home, "Amma")
    with main.get_conn() as conn:
        for i, title in ((4, "Dhol Beats"), (5, "City Lights")):
            conn.execute("INSERT INTO tracks(id, yt_id, filename, title) VALUES (?, ?, ?, ?)", (i, f"video00000{i}", f"{i}.mp3", title))
    home.post("/api/spaces/songs", json={"track_ids": [4]}, headers=mine)
    answer = home.post("/api/rag/query", json={"query": "City Lights", "scope": "space"}, headers=mine).json()
    assert (answer["count"], answer["elsewhere"], answer["suggestions"]) == (0, 1, [])
    heard = home.post("/api/voice/resolve", json={"text": "play City Lights", "scope": "space"}, headers=mine).json()
    assert (heard["suggestions"], heard["confidence"] >= voice_resolver.STRONG) == ([], True)


def test_pin_locks_what_is_personal(home):
    space, mine = make(home, "Amma", pin="1234", start="all")
    without = {"X-Dhwani-Space": str(space)}
    for path in ("/api/tracks", "/api/queue", "/api/playlists"):
        refused = home.get(path, headers=without)
        assert (refused.status_code, refused.headers["x-dhwani-space"]) == (403, "locked")
        assert home.get(path, headers=mine).status_code == 200
    assert home.patch(f"/api/spaces/{space}", json={"pin": ""}).status_code == 403
    assert home.delete(f"/api/spaces/{space}").status_code == 403
    assert home.post(f"/api/spaces/{space}/open", json={"pin": "9999"}).status_code == 403
    key = home.post(f"/api/spaces/{space}/open", json={"pin": "1234"}).json()["key"]
    assert home.get("/api/tracks", headers={**without, "X-Dhwani-Space-Key": key}).status_code == 200
    # A new PIN: every device has to enter it
    new = home.patch(f"/api/spaces/{space}", json={"pin": "5678"}, headers=mine).json()["key"]
    assert home.get("/api/tracks", headers=mine).status_code == 403
    assert home.get("/api/tracks", headers={**without, "X-Dhwani-Space-Key": new}).status_code == 200
    with main.get_conn() as conn:
        assert "5678" not in json.dumps([dict(r) for r in conn.execute("SELECT * FROM spaces")])
    assert home.post("/api/spaces", json={"name": "X", "pin": "12"}).status_code == 422


def test_guessing_a_pin_is_slowed_down(home):
    space, _ = make(home, "Amma", pin="1234")
    guesses = [home.post(f"/api/spaces/{space}/open", json={"pin": f"000{i}"}).status_code for i in range(6)]
    assert guesses == [403] * 5 + [429]
    assert home.post(f"/api/spaces/{space}/open", json={"pin": "1234"}).status_code == 429
    spaces._tries[space] = (5, spaces.time.monotonic() - 61)
    assert home.post(f"/api/spaces/{space}/open", json={"pin": "1234"}).status_code == 200


def test_forgotten_pin(home):
    space, _ = make(home, "Amma", pin="1234")
    done = subprocess.run([sys.executable, "spaces.py", "reset-pin", "amma"], capture_output=True, text=True,
                          cwd=os.path.dirname(spaces.__file__))
    assert done.returncode == 0, done.stderr
    assert home.get("/api/tracks", headers={"X-Dhwani-Space": str(space)}).status_code == 200
    assert not spaces.reset_pin("nobody")


def test_removed_space(home):
    space, mine = make(home, "Amma", start="all")
    home.post("/api/playlists", json={"name": "Hers"}, headers=mine)
    assert home.delete(f"/api/spaces/{space}").status_code == 200
    gone = home.get("/api/tracks", headers=mine)
    assert (gone.status_code, gone.headers["x-dhwani-space"]) == (404, "gone")
    with main.get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM playlists").fetchone()[0] == 0
    assert len(tracks(home)) == 3
    assert home.delete(f"/api/spaces/{home.first}").status_code == 409  # the last one
    assert home.get("/api/tracks", headers={"X-Dhwani-Space": "nonsense"}).status_code == 404


def test_only_home_devices_change_spaces(home):
    with TestClient(main.app, base_url="http://localhost", client=("8.8.8.8", 1)) as away:
        assert away.post("/api/spaces", json={"name": "X"}).status_code == 403
        assert away.delete(f"/api/spaces/{home.first}").status_code == 403


def test_link_that_another_space_has_is_not_downloaded_again(home):
    _, mine = make(home, "Amma")
    body = {"url": "https://youtu.be/video000001"}
    assert home.post("/api/imports/preview", json=body, headers=mine).json() == {"existing": {"id": 1, "title": "Keka"}}
    assert home.post("/api/imports", json=body, headers=mine).json() == {"status": "added"}
    assert len(tracks(home, mine)[1]["space_ids"]) == 2
    assert home.post("/api/imports", json=body, headers=mine).status_code == 409
    assert home.get("/api/imports").json()["items"] == []
    done = home.post("/api/imports/csv", json={"csv": "https://youtu.be/video000002\nhttps://youtu.be/video000001"}, headers=mine).json()
    assert (done["added"], done["duplicate"], done["queued"]) == (1, 1, 0)


def test_download_goes_to_everyone_who_asked(home):
    a, in_a = make(home, "Amma")
    b, in_b = make(home, "Nanna")
    body = {"url": "https://youtu.be/newvideo001"}
    assert home.post("/api/imports", json=body, headers=in_a).json() == {"status": "queued"}
    assert home.post("/api/imports", json=body, headers=in_b).json() == {"status": "waiting"}
    with main.get_conn() as conn:
        conn.execute("INSERT INTO tracks(id, yt_id, filename, title) VALUES (9, 'newvideo001', '9.mp3', 'New')")
        importer._give_to_askers(conn, "newvideo001", 9)
        assert conn.execute("SELECT COUNT(*) FROM import_spaces").fetchone()[0] == 0
    assert tracks(home)[9]["space_ids"] == [a, b]


def test_deleting_a_song_takes_it_out_of_every_space(home):
    _, mine = make(home, "Amma", start="all")
    for headers in (None, mine):
        home.put("/api/queue", json={"track_ids": [1, 2, 3], "current_index": 2}, headers=headers)
        home.post("/api/playlists", json={"name": "P", "track_ids": [1, 2]}, headers=headers)
    assert home.delete("/api/tracks/1").status_code == 200
    for headers in (None, mine):
        queue = home.get("/api/queue", headers=headers).json()
        assert (queue["track_ids"], queue["current_index"]) == ([2, 3], 1)
        assert home.get("/api/playlists", headers=headers).json()["playlists"][0]["track_ids"] == [2]


def test_library_from_before_spaces(tmp_path, monkeypatch):
    """Everything goes to the first space, a copy is kept, and doing it twice changes nothing."""
    path = tmp_path / "old.db"
    monkeypatch.setattr(indexer, "DB_PATH", path)
    indexer.init_db()
    with sqlite3.connect(path) as conn:  # back to how it was
        conn.executescript(
            """
            DROP TABLE space_tracks; DROP TABLE space_queue; DROP TABLE space_keys; DROP TABLE import_spaces; DROP TABLE upload_spaces;
            DROP TABLE playlists; DROP TABLE play_history; DROP TABLE spaces;
            CREATE TABLE playlists (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
                cover_url TEXT NOT NULL DEFAULT '', ai_prompt TEXT NOT NULL DEFAULT '', track_ids TEXT NOT NULL DEFAULT '[]', created_at TEXT);
            CREATE TABLE play_history (id INTEGER PRIMARY KEY AUTOINCREMENT, track_id INTEGER NOT NULL, device_id TEXT NOT NULL DEFAULT 'laptop',
                played_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE queue_state (id INTEGER PRIMARY KEY CHECK (id = 1), track_ids TEXT, current_index INTEGER, label TEXT, updated_at TEXT);
            INSERT INTO queue_state VALUES (1, '[2, 1]', 1, 'Mix', NULL);
            INSERT INTO tracks(id, yt_id, filename, title, liked, liked_at, plays, last_played_at, added_at, missing) VALUES
                (1, 'a', 'a.mp3', 'A', 1, '2026-01-01 00:00:00', 7, '2026-02-02 00:00:00', '2025-01-01 00:00:00', 0),
                (2, 'b', 'b.mp3', 'B', 0, NULL, 0, NULL, '2025-01-02 00:00:00', 1);
            INSERT INTO playlists(name, track_ids) VALUES ('Old', '[1]');
            INSERT INTO play_history(track_id) VALUES (1);
            PRAGMA user_version = 2;
            """
        )
    for _ in range(2):
        indexer.init_db()
        with indexer.get_conn() as conn:
            space = indexer.first_space(conn)
            mine = spaces.personal(conn, space)
            assert conn.execute("SELECT COUNT(*) FROM spaces").fetchone()[0] == 1
            assert (mine[1]["liked"], mine[1]["plays"], mine[1]["last_played_at"]) == (1, 7, "2026-02-02 00:00:00")
            assert mine[1]["added_at"] == "2025-01-01 00:00:00" and mine[2]["in_space"] == 1  # hidden songs too
            assert tuple(conn.execute("SELECT track_ids, current_index, label FROM space_queue").fetchone()) == ("[2, 1]", 1, "Mix")
            assert conn.execute("SELECT space_id FROM playlists").fetchone()[0] == space
            assert conn.execute("SELECT space_id FROM play_history").fetchone()[0] == space
            conn.execute("UPDATE space_tracks SET liked = 1 WHERE track_id = 1")
    copy = sqlite3.connect(tmp_path / "old.db.before-spaces")
    assert copy.execute("PRAGMA user_version").fetchone()[0] == 2 and copy.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 2
    assert not copy.execute("SELECT 1 FROM sqlite_master WHERE name = 'spaces'").fetchone()
    copy.close()


def test_scanned_and_uploaded_songs_go_to_who_added_them(home, tmp_path, monkeypatch):
    from test_scan import mp3

    monkeypatch.setattr(indexer, "SONGS_DIR", tmp_path)
    monkeypatch.setattr(main, "SONGS_DIR", tmp_path)
    monkeypatch.setattr(indexer.time, "sleep", lambda s: None)
    a, in_a = make(home, "Amma")
    b, in_b = make(home, "Nanna")
    mp3(tmp_path / "copied.mp3", frames=150)
    source = tmp_path / ".source.mp3"
    mp3(source, frames=200)
    assert home.post("/api/songs?name=sent.mp3", content=source.read_bytes(), headers=in_b).status_code == 200
    assert home.post("/api/reindex", headers=in_a).json()["added"] == 2  # somebody else's scan finds it
    having = {t["title"]: t["space_ids"] for t in tracks(home).values()}
    assert having == {"copied": [a], "sent": [b]}
    # The same file from another person: not stored twice
    home.post("/api/songs?name=sent.mp3", content=source.read_bytes(), headers=in_a)
    assert home.post("/api/reindex", headers=in_a).json()["added"] == 0
    assert {t["title"]: t["space_ids"] for t in tracks(home).values()}["sent"] == [a, b]


def test_likes_without_a_space_or_for_a_removed_one_never_get_stuck(home):
    space, mine = make(home, "Amma")
    with main.get_conn() as conn:
        spaces._set_pin(conn, home.first, "1234")
    play = {"kind": "play", "track_id": 1, "at": 1_700_000_000_000}
    assert home.post("/api/sync", json={"events": [{**play, "id": "abcdefgh1"}]}).json() == {"tracks": []}  # from before spaces
    home.delete(f"/api/spaces/{space}")
    assert home.post("/api/sync", json={"events": [{**play, "id": "abcdefgh2"}]}, headers=mine).json() == {"tracks": []}
    with main.get_conn() as conn:
        assert [tuple(r) for r in conn.execute("SELECT space_id, plays FROM space_tracks WHERE plays > 0")] == [(home.first, 1)]
