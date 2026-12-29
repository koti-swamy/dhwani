"""The launcher starts the server again after a crash or a freeze, but not when it was stopped or can't start."""
import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import serve  # noqa: E402

# Each start writes a line. The first server crashes, the second hangs, the third ends normally.
APP = '''
import os, sys, time
with open("starts.txt", "a") as f: f.write("x")
turn = os.path.getsize("starts.txt")
asked = 0
async def app(scope, receive, send):
    global asked
    if scope["type"] != "http": return
    asked += 1
    if asked > 1:
        if turn == 1: os.abort()
        if turn == 2: time.sleep(60)
        os._exit(0)
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})
'''


@pytest.fixture()
def options(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(serve, "CHECK_SECONDS", 0.2)
    monkeypatch.setattr(serve, "ANSWER_SECONDS", 0.5)
    monkeypatch.setattr(serve, "FROZEN_CHECKS", 2)
    monkeypatch.setattr(serve, "PAUSE", 0)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    return ["tiny:app", "--host", "127.0.0.1", "--port", str(port)]


def test_starts_again_after_a_crash_and_a_freeze(options, tmp_path, capsys):
    (tmp_path / "tiny.py").write_text(APP)
    assert serve.run(options) == 0
    assert len((tmp_path / "starts.txt").read_text()) == 3
    out = capsys.readouterr().out
    assert "crashed" in out and "stopped answering" in out


def test_gives_up_if_it_cannot_start(options, tmp_path):
    (tmp_path / "tiny.py").write_text('open("starts.txt", "a").write("x"); raise SystemExit(3)')
    assert serve.run(options) == 3
    assert (tmp_path / "starts.txt").read_text() == "x"


def test_health_address():
    assert serve.health_url(["main:app", "--port", "8443", "--ssl-certfile", "c"]) == "https://127.0.0.1:8443/api/health"
    assert serve.health_url(["main:app"]) == "http://127.0.0.1:8000/api/health"
