"""Songs that a phone kept while the laptop was off, and looking for songs on YouTube."""
import base64
import hashlib
import random
import ssl

from fastapi.testclient import TestClient
import pytest

from conftest import TMP  # sets up the temporary library

import importer
import loudness
import main
import phone
import samesong
import soundmatch
import spaces
import updates
from test_identify import tone

loudness.start = lambda: None
importer.start_worker = lambda: None
SONGS = TMP / "songs"
NOTES = range(200, 2000, 37)


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    folder = tmp_path_factory.mktemp("phone")
    notes = random.Random(2).choices(NOTES, k=60)
    return {
        "ours": tone(folder / "ours.mp3", *notes).read_bytes(),
        "again": tone(folder / "again.mp3", *notes[2:], quality="32k").read_bytes(),
        "remake": tone(folder / "remake.mp3", *random.Random(3).choices(NOTES, k=60)).read_bytes(),
    }


@pytest.fixture()
def home():
    with TestClient(main.app, base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        with main.get_conn() as conn:
            for table in ("imports", "import_spaces", "upload_spaces", "fingerprints", "tracks", "spaces"):
                conn.execute(f"DELETE FROM {table}")
            c.first = conn.execute("INSERT INTO spaces(name) VALUES ('My space')").lastrowid
            c.second = conn.execute("INSERT INTO spaces(name, pin_hash, pin_salt) VALUES ('Amma', 'x', '00')").lastrowid
        spaces._tries.clear()
        yield c
    for path in SONGS.glob("*.mp3"):
        path.unlink()


def send(home, name, data, space):
    return home.post(f"/api/songs?name={name}&find_same=true", content=data, headers={"X-Dhwani-Space": str(space)})


def find(home, space, **what):
    return home.post("/api/songs/find", json=what, headers={"X-Dhwani-Space": str(space)}).json()["track"]


def owners(track_id):
    with main.get_conn() as conn:
        return [r[0] for r in conn.execute("SELECT space_id FROM space_tracks WHERE track_id = ? AND in_space = 1 ORDER BY space_id", (track_id,))]


def test_a_song_of_the_phone_joins_its_space_once(home, files):
    sha = hashlib.sha256(files["ours"]).hexdigest()
    what = {"size": len(files["ours"]), "sha256": sha}
    assert find(home, home.second, **what) is None
    # Amma's space is locked now, but her phone may still hand in what she added
    sent = send(home, "Kept.mp3", files["ours"], home.second).json()
    assert sent == {"name": "Kept.mp3"}
    assert find(home, home.second, name="Kept.mp3") is None  # until the scan
    home.post("/api/reindex")
    track = find(home, home.second, name="Kept.mp3")
    assert track["stream_url"].startswith(f"/api/stream/{track['id']}") and owners(track["id"]) == [home.second]
    # The same file from someone else isn't sent at all
    assert find(home, home.first, **what)["id"] == track["id"] and owners(track["id"]) == [home.first, home.second]
    assert find(home, home.first, size=len(files["ours"]), sha256="0" * 64) is None


def test_the_same_recording_is_not_kept_twice_but_a_remake_is(home, files):
    send(home, "Song.mp3", files["ours"], home.first)
    home.post("/api/reindex")
    have = find(home, home.first, name="Song.mp3")["id"]
    again = send(home, "Another%20name.mp3", files["again"], home.second).json()
    assert again["same"]["id"] == have and owners(have) == [home.first, home.second]
    assert [p.name for p in SONGS.glob("*.mp3")] == ["Song.mp3"] and not list((SONGS / ".incoming").glob("upload-*"))
    # The same title and length, but another recording
    assert send(home, "Song.mp3", files["remake"], home.second).json() == {"name": "Song (2).mp3"}


def test_a_fingerprint_is_made_once_for_each_version_of_a_file(home, files, monkeypatch):
    send(home, "Song.mp3", files["ours"], home.first)
    home.post("/api/reindex")
    made, real = [], soundmatch.fingerprint
    monkeypatch.setattr(soundmatch, "fingerprint", lambda path: made.append(path.name) or real(path))
    for _ in range(2):
        assert samesong.by_sound(SONGS / "Song.mp3", 60)
    assert made == ["Song.mp3"] * 3  # the sent one twice, the library's once
    with main.get_conn() as conn:
        conn.execute("UPDATE tracks SET file_size = file_size + 1")
    samesong.by_sound(SONGS / "Song.mp3", 60)
    assert len(made) == 5


def test_without_ffmpeg_the_song_is_kept(home, files, monkeypatch):
    send(home, "Song.mp3", files["ours"], home.first)
    home.post("/api/reindex")
    monkeypatch.setattr(importer, "ffmpeg_dir", lambda: "")
    assert send(home, "Two.mp3", files["again"], home.first).json() == {"name": "Two.mp3"}


def test_a_removed_space_loses_no_song(home, files):
    send(home, "Song.mp3", files["ours"], 999)
    home.post("/api/reindex")
    assert owners(find(home, home.first, name="Song.mp3")["id"]) == [home.first]


def test_youtube_search_says_what_is_there(home, monkeypatch):
    videos = [
        {"id": "aaaaaaaaaaa", "title": "Mine", "channel": "Label", "duration": 200.0},
        {"id": "bbbbbbbbbbb", "title": "Theirs", "uploader": "Someone", "duration": 100},
        {"id": "ccccccccccc", "title": "New", "duration": 61},
        {"id": "ddddddddddd", "title": "Live now", "duration": None},
        {"id": "eeeeeeeeeee", "title": "Three hours", "duration": 10800},
        {"id": "UCchannel-of-someone", "title": "A channel"},
        None,
    ]
    asked = []

    class Fake:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def extract_info(self, what, download):
            asked.append((what, download))
            return {"entries": videos}

    monkeypatch.setattr(importer, "_ydl", lambda **_: Fake())
    with main.get_conn() as conn:
        for i, (vid, space) in enumerate((("aaaaaaaaaaa", home.first), ("bbbbbbbbbbb", home.second)), 1):
            conn.execute("INSERT INTO tracks(id, yt_id, filename, title) VALUES (?, ?, ?, ?)", (i, vid, f"{i}.mp3", vid))
            main.give(conn, space, [i])
    found = home.get("/api/imports/search?q=river%20song").json()["results"]
    assert [(r["title"], r["channel"], r["seconds"], r["have"]) for r in found] == [
        ("Mine", "Label", 200, "space"), ("Theirs", "Someone", 100, "laptop"), ("New", "", 61, "")]
    assert asked == [("ytsearch20:river song", False)]

    def broken(**_):
        raise RuntimeError("no internet")

    monkeypatch.setattr(importer, "_ydl", broken)
    assert home.get("/api/imports/search?q=x").status_code == 502
    with TestClient(main.app, base_url="http://localhost", client=("8.8.8.8", 5)) as outside:
        assert outside.get("/api/imports/search?q=x").status_code == 403
        assert outside.post("/api/songs/find", json={}).status_code == 403


VIDEO = "abcdefghijk"


def test_the_sound_of_a_video_from_a_phone_is_not_downloaded_again(home, files, monkeypatch):
    asked = []

    class Fake:
        def __init__(self, **options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def extract_info(self, what, download):
            asked.append(self.options["skip_download"])

    monkeypatch.setattr(importer, "_ydl", lambda **options: Fake(**options))
    monkeypatch.setattr(importer, "_look_up", lambda vid: {})
    monkeypatch.setattr(importer, "suggest", lambda *_, **__: {
        "title": "Flute", "artist": "A", "music_director": "A", "singer": "", "movie": "", "release_date": "", "language": "Tamil",
        "category": "Melody", "mood": "Calm", "checked": ""})
    headers = {"X-Dhwani-Space": str(home.second)}
    look = {"video": VIDEO, "size": len(files["ours"])}
    assert home.post("/api/songs/find", json=look, headers=headers).json()["problem"]  # never sent
    sent = home.post(f"/api/songs?name=x.mp3&find_same=true&video={VIDEO}", content=files["ours"], headers=headers)
    assert sent.json() == {"name": "", "video": VIDEO}
    assert home.post("/api/songs/find", json=look, headers=headers).json() == {"track": None, "problem": ""}  # the laptop works on it
    track, title = importer.download(VIDEO, {}, lyrics=False)
    assert (title, asked) == ("Flute", [True])
    found = find(home, home.second, **look)
    assert (found["id"], found["yt_id"], found["language"]) == (track, VIDEO, "Tamil")
    assert owners(track) == [home.second]
    assert not list((SONGS / ".incoming" / "phones").glob("*"))
    again = home.post(f"/api/songs?name=x.mp3&find_same=true&video={VIDEO}", content=files["again"], headers=headers)
    assert again.json()["same"]["id"] == track
    assert home.post("/api/songs?name=x.mp3&video=../../x", content=b"", headers=headers).status_code == 422


def test_a_song_that_is_taken_off_the_list_leaves_no_file(home, files):
    home.post(f"/api/songs?name=x.mp3&video={VIDEO}", content=files["ours"])
    assert len(list((SONGS / ".incoming" / "phones").glob("*"))) == 1
    importer.clear("waiting")
    assert not list((SONGS / ".incoming" / "phones").glob("*"))


def test_phones_get_the_android_app_if_there_is_one(home, tmp_path, monkeypatch):
    monkeypatch.setenv("DHWANI_HOST", "192.168.1.20")
    monkeypatch.setenv("DHWANI_PHONE_PORTS", "8000,8443")
    monkeypatch.setattr(phone, "APK", tmp_path / "dhwani.apk")
    monkeypatch.setattr(phone, "CERTS_DIR", tmp_path)
    assert home.get("/api/app").json() == {"version": None}
    assert home.get("/dhwani.apk").status_code == 404
    assert home.get("/api/phone").json()["addresses"]["start"] == "http://192.168.1.20:8000/phone"
    assert 'const known = "",' in home.get("/phone").text
    phone.APK.write_bytes(b"PK")
    (tmp_path / "rootCA.pem").write_text(ssl.DER_cert_to_PEM_cert(b"certificate"))
    mark = base64.urlsafe_b64encode(hashlib.sha256(b"certificate").digest()).decode().rstrip("=")
    assert home.get("/api/app").json() == {"version": updates.VERSION}
    assert home.get("/dhwani.apk").content == b"PK"
    start = home.get("/api/phone").json()["addresses"]["start"]
    assert start == f"http://192.168.1.20:8000/phone#{mark}" and len(start) <= 106  # what the QR code can hold
    assert f'const known = "{mark}", mark = /^#[\\w-]{{43}}$/' in home.get("/phone").text
