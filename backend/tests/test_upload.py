"""Adding song files from the browser."""
import io
import wave

from fastapi.testclient import TestClient
import pytest

from conftest import TMP  # sets up the temporary library

import importer  # noqa: E402
import loudness  # noqa: E402
import main  # noqa: E402

loudness.start = lambda: None  # no background work while testing
importer.start_worker = lambda: None
SONGS = TMP / "songs"


def song(seconds=1):
    data = io.BytesIO()
    with wave.open(data, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(8000)
        file.writeframes(b"\0\0" * 8000 * seconds)
    return data.getvalue()


@pytest.fixture()
def client():
    with TestClient(main.app, base_url="http://localhost", client=("127.0.0.1", 5000)) as c:
        yield c


@pytest.fixture(autouse=True)
def tidy():
    yield
    for path in SONGS.glob("Upload*"):
        path.unlink()
    assert not list((SONGS / ".incoming").glob("upload-*"))  # nothing half-done stays


def send(client, name, data, **more):
    return client.post("/api/songs", params={"name": name}, content=data, **more)


def test_an_uploaded_song_is_found_by_the_scan(client):
    assert send(client, "Upload one.wav", song()).json() == {"name": "Upload one.wav"}
    assert client.post("/api/reindex").json()["added"] >= 1
    assert "Upload one" in [t["title"] for t in client.get("/api/tracks").json()["tracks"]]


def test_the_same_song_is_kept_once_but_another_with_its_name_is_not_lost(client):
    send(client, "Upload.wav", song())
    assert send(client, "Upload.wav", song()).json() == {"name": "Upload.wav"}
    assert send(client, "Upload.wav", song(2)).json() == {"name": "Upload (2).wav"}
    assert (SONGS / "Upload.wav").read_bytes() == song()


@pytest.mark.parametrize("name", ["../../Upload x.wav", "C:\\Users\\Upload x.wav", "/etc/Upload x.wav"])
def test_a_name_cannot_leave_the_songs_folder(client, name):
    assert send(client, name, song()).json() == {"name": "Upload x.wav"}
    assert (SONGS / "Upload x.wav").is_file()


def test_other_files_are_refused(client):
    assert send(client, "Upload.exe", song()).status_code == 415
    assert send(client, ".wav", song()).status_code == 415
    assert send(client, "Upload.mp3", b"not a song").status_code == 422
    assert not list(SONGS.glob("Upload*"))


def test_too_large_a_file_is_refused(client, monkeypatch):
    monkeypatch.setattr(main, "MOST_SONG_BYTES", 1000)
    assert send(client, "Upload.wav", song()).status_code == 413


def test_other_websites_and_the_internet_cannot_upload(client):
    assert send(client, "Upload.wav", song(), headers={"Origin": "https://example.com"}).status_code == 403
    assert send(client, "Upload.wav", song(), headers={"Host": "example.com"}).status_code == 403
