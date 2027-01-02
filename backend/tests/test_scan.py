"""The scan of the songs folder, on a folder and library of its own."""
import json
from pathlib import Path
import shutil
import subprocess
import wave

from fastapi.testclient import TestClient
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, ID3, TALB, TCOM, TDRC, TIT2, TLAN, TPE1
from mutagen.mp4 import MP4, MP4Cover
import pytest

import importer
import indexer
import main
import songfiles
import songlyrics

JPG = b"\xff\xd8\xff\xe0" + b"cover" * 20
PNG = b"\x89PNG\r\n\x1a\n" + b"cover" * 20


@pytest.fixture()
def folder(tmp_path, monkeypatch):
    songs = tmp_path / "songs"
    songs.mkdir()
    for module in (indexer, main, importer, songlyrics):
        monkeypatch.setattr(module, "SONGS_DIR", songs)
        if hasattr(module, "COVERS_DIR"):
            monkeypatch.setattr(module, "COVERS_DIR", tmp_path / "covers")
    monkeypatch.setattr(main, "DELETED_DIR", songs / ".deleted")
    monkeypatch.setattr(songlyrics, "ORIGINALS_DIR", songs / ".originals")
    monkeypatch.setattr(indexer, "DB_PATH", tmp_path / "scan.db")
    monkeypatch.setattr(indexer, "YOUTUBE_JSON", tmp_path / "none.json")
    monkeypatch.setattr(indexer, "MANIFEST_PATH", tmp_path / "none2.json")
    monkeypatch.setattr(indexer.time, "sleep", lambda s: None)
    indexer.init_db()
    return songs


def mp3(path: Path, *tags, frames: int = 100) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((b"\xff\xfb\x90\x00" + bytes(413)) * frames)  # silent 128 kbit/s frames
    if tags:
        made = ID3()
        for tag in tags:
            made.add(tag)
        made.save(path)
    return path


def flac(path: Path) -> Path:
    info = (4096).to_bytes(2, "big") * 2 + bytes(6) + ((44100 << 44) | (1 << 41) | (15 << 36) | 88200).to_bytes(8, "big") + bytes(16)
    path.write_bytes(b"fLaC\x80" + len(info).to_bytes(3, "big") + info + bytes(100))
    return path


def songs(where="missing = 0"):
    with indexer.get_conn() as conn:
        return {r["filename"]: dict(r) for r in conn.execute(f"SELECT * FROM tracks WHERE {where}")}


def test_names_that_used_to_stop_the_scan(folder):
    for name in ("నువ్వు నేను", "చిన్న మాట", "A very long song name number one", "A very long song name number two", "!!!", "???".replace("?", "~")):
        mp3(folder / f"{name}.mp3")
    assert indexer.index_library()["added"] == 6
    found = songs()
    assert len({s["yt_id"] for s in found.values()}) == 6
    assert not any(importer.video_id(f"youtu.be/{s['yt_id']}") for s in found.values())  # not taken for videos
    assert found["నువ్వు నేను.mp3"]["language"] == "Telugu"
    assert indexer.index_library()["added"] == 0


def test_tags_and_cover_are_used(folder, tmp_path):
    mp3(folder / "01 track.mp3", TIT2(3, "Neeli Megham - SomeSongs.com"), TPE1(3, ["Singer One", "Singer Two"]), TCOM(3, "A Composer"),
        TALB(3, "A Film (Original Motion Picture Soundtrack)"), TLAN(3, "tam"), TDRC(3, "2019-05-01"),
        APIC(3, "image/png", 4, "back", PNG), APIC(3, "image/jpeg", 3, "front", JPG))
    indexer.index_library()
    s = songs()["01 track.mp3"]
    assert (s["title"], s["singer"], s["music_director"], s["artist"]) == ("Neeli Megham", "Singer One, Singer Two", "A Composer", "A Composer")
    assert (s["movie"], s["language"], s["release_date"]) == ("A Film", "Tamil", "2019-05-01")
    assert (tmp_path / "covers" / s["cover_file"]).read_bytes() == JPG


def test_song_without_tags(folder):
    mp3(folder / "03 - Some_Song.mp3")
    mp3(folder / "7 Rings.mp3")
    indexer.index_library()
    s = songs()
    assert s["03 - Some_Song.mp3"]["title"] == "Some Song"
    assert s["03 - Some_Song.mp3"]["language"] == "Unknown"
    assert s["7 Rings.mp3"]["title"] == "7 Rings"


def test_folders_formats_and_broken_files(folder):
    mp3(folder / "Album" / "Song.mp3")
    mp3(folder / "Other" / "Song.mp3")
    flac(folder / "lossless.FLAC")
    with wave.open(str(folder / "plain.wav"), "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", ""))
        w.writeframes(bytes(16000))
    mp3(folder / ".deleted" / "gone.mp3")
    mp3(folder / ".originals" / "uncut.mp3")
    (folder / "broken.mp3").write_bytes(b"not music")
    (folder / "notes.txt").write_text("no")
    done = indexer.index_library()
    assert set(songs()) == {"Album/Song.mp3", "Other/Song.mp3", "lossless.FLAC", "plain.wav"}
    assert (done["unreadable"], done["unreadable_count"]) == (["broken.mp3"], 1)


def test_flac_tags(folder):
    song = FLAC(str(flac(folder / "a.flac")))
    song["title"], song["artist"], song["language"] = "Named", ["One", "Two"], "Hindi"
    picture = Picture()
    picture.type, picture.data = 3, PNG
    song.add_picture(picture)
    song.save()
    read = songfiles.read(folder / "a.flac")
    assert (read.title, read.performer, read.language, read.cover, read.duration) == ("Named", "One, Two", "Hindi", PNG, 2.0)


@pytest.mark.skipif(not importer.ffmpeg_dir(), reason="needs FFmpeg")
@pytest.mark.parametrize("ending", ["m4a", "ogg", "opus"])
def test_other_formats(folder, ending):
    path = folder / f"a.{ending}"
    tool = shutil.which("ffmpeg", path=importer.ffmpeg_dir())
    codec = {"m4a": "aac", "ogg": "libvorbis", "opus": "libopus"}[ending]
    subprocess.run([tool, "-v", "error", "-f", "lavfi", "-i", "sine=d=2", "-c:a", codec, "-metadata", "title=Named", "-metadata", "artist=Someone",
                    str(path)], check=True)
    if ending == "m4a":
        song = MP4(str(path))
        song["covr"] = [MP4Cover(JPG)]
        song.save()
    read = songfiles.read(path)
    assert (read.title, read.performer) == ("Named", "Someone") and abs(read.duration - 2) < 0.2
    assert read.cover == (JPG if ending == "m4a" else b"")


def test_what_the_user_changed_stays(folder):
    mp3(folder / "a.mp3", TIT2(3, "From the file"))
    indexer.index_library()
    with indexer.get_conn() as conn:
        conn.execute("UPDATE tracks SET title = 'Mine', liked = 1, gain_db = -3")
    indexer.index_library()
    s = songs()["a.mp3"]
    assert (s["title"], s["liked"], s["gain_db"], s["audio_version"]) == ("Mine", 1, -3, 0)
    mp3(folder / "a.mp3", frames=300)  # another recording under the same name
    indexer.index_library()
    s = songs()["a.mp3"]
    assert (s["title"], s["gain_db"], s["audio_version"]) == ("Mine", None, 1)


def test_moved_song_keeps_its_row(folder):
    mp3(folder / "a.mp3")
    mp3(folder / ".originals" / "a.mp3", frames=200)
    indexer.index_library()
    before = songs()["a.mp3"]["id"]
    (folder / "Album").mkdir()
    (folder / "a.mp3").rename(folder / "Album" / "a.mp3")
    done = indexer.index_library()
    assert (done["moved"], done["added"], done["removed"]) == (1, 0, 0)
    assert songs()["Album/a.mp3"]["id"] == before
    assert (folder / ".originals" / "Album" / "a.mp3").is_file()


def test_copies_are_not_mixed_up(folder):
    mp3(folder / "a.mp3")
    mp3(folder / "b.mp3")
    mp3(folder / "keep.mp3", frames=50)
    indexer.index_library()
    (folder / "a.mp3").unlink()
    (folder / "b.mp3").unlink()
    mp3(folder / "c.mp3")  # the same size as both: nobody can tell which one it was
    done = indexer.index_library()
    assert (done["moved"], done["added"], done["removed"]) == (0, 1, 2)


def test_lost_file_hides_the_song_until_it_is_back(folder):
    mp3(folder / "a.mp3")
    mp3(folder / "b.mp3", frames=200)
    indexer.index_library()
    lost = songs()["a.mp3"]["id"]
    with indexer.get_conn() as conn:
        conn.execute("UPDATE space_tracks SET liked = 1 WHERE track_id = ?", (lost,))
        conn.execute("INSERT OR REPLACE INTO space_queue(space_id, track_ids, current_index) VALUES (1, ?, 1)", (json.dumps([lost, songs()["b.mp3"]["id"]]),))
    (folder / "a.mp3").rename(folder.parent / "a.mp3")
    assert indexer.index_library()["removed"] == 1
    assert [t["title"] for t in main.list_tracks(q="", scope="")["tracks"]] == ["b"]
    assert (main.health()["tracks"], main.health()["liked"]) == (1, 0)
    assert main.get_queue()["track_ids"] == [songs()["b.mp3"]["id"]] and main.get_queue()["current_index"] == 0
    (folder.parent / "a.mp3").rename(folder / "a.mp3")
    assert indexer.index_library()["returned"] == 1
    assert (main.get_track(lost)["title"], main.get_track(lost)["liked"]) == ("a", True)


def test_missing_drive_changes_nothing(folder):
    mp3(folder / "a.mp3")
    indexer.index_library()
    (folder / "a.mp3").unlink()
    done = indexer.index_library()
    assert done["problem"] and done["total"] == 1 and len(songs()) == 1


def test_lost_song_added_again_by_link_keeps_its_likes(folder):
    with indexer.get_conn() as conn:
        for name, vid, missing in (("old.mp3", "AAAAAAAAAAA", 1), ("other.mp3", "BBBBBBBBBBB", 0)):
            conn.execute("INSERT INTO tracks(yt_id, filename, title, liked, missing) VALUES (?, ?, 'Old', 1, ?)", (vid, name, missing))
        assert importer.existing_track(conn, "AAAAAAAAAAA") is None
        assert importer.existing_track(conn, "BBBBBBBBBBB")
        conn.execute("UPDATE tracks SET yt_id = 'lost', filename = 'lost' WHERE id = 1")
        new = conn.execute("INSERT INTO tracks(yt_id, filename, title) VALUES ('AAAAAAAAAAA', 'new.mp3', 'New')").lastrowid
        assert importer._take_place_of(conn, new, 1) == 1
    s = songs()["new.mp3"]
    assert (s["id"], s["title"], s["liked"], s["yt_id"], s["audio_version"]) == (1, "New", 1, "AAAAAAAAAAA", 1)


def test_scan_play_and_delete_through_the_app(folder, monkeypatch):
    monkeypatch.setattr(importer, "resume", lambda: None)
    monkeypatch.setattr(main.loudness, "start", lambda: None)
    mp3(folder / "Album" / "a.mp3", TIT2(3, "One"), APIC(3, "image/png", 3, "", PNG))
    mp3(folder / ".originals" / "Album" / "a.mp3")
    with TestClient(main.app, base_url="http://127.0.0.1", client=("127.0.0.1", 5000)) as client:
        flac(folder / "b.flac")
        assert client.post("/api/reindex").json()["added"] == 1
        tracks = {t["title"]: t for t in client.get("/api/tracks").json()["tracks"]}
        part = client.get(tracks["b"]["stream_url"], headers={"Range": "bytes=0-3"})
        assert (part.status_code, part.content, part.headers["content-type"]) == (206, b"fLaC", "audio/flac")
        assert client.get(tracks["One"]["cover_url"]).headers["content-type"] == "image/png"
        assert client.delete(f"/api/tracks/{tracks['One']['id']}").status_code == 200
        assert not (folder / "Album" / "a.mp3").exists() and not (folder / ".originals" / "Album" / "a.mp3").exists()
        assert client.post("/api/reindex").json()["added"] == 0
        with main._scanning:
            assert client.post("/api/reindex").status_code == 409
        assert client.post("/api/reindex", headers={"Origin": "https://evil.example"}).status_code == 403
