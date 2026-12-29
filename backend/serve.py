"""Keep Dhwani running: start the server, and start it again if it crashes or freezes.

The speech library can bring the whole process down, or leave it hanging, while it checks a song's lyrics.
Usage: python serve.py main:app --port 8000 ...   (the same options as uvicorn)
"""
from __future__ import annotations

import logging
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request

CHECK_SECONDS = 15.0
ANSWER_SECONDS = 10.0
FROZEN_CHECKS = 4  # this many checks in a row without an answer: the server hangs
PAUSE = 2.0


def health_url(options: list[str]) -> str:
    port = options[options.index("--port") + 1] if "--port" in options else "8000"
    return f"{'https' if '--ssl-certfile' in options else 'http'}://127.0.0.1:{port}/api/health"


def answers(url: str) -> bool:
    own_certificate = ssl._create_unverified_context()  # this laptop only; the certificate is for its network name
    try:
        with urllib.request.urlopen(url, timeout=ANSWER_SECONDS, context=own_certificate if url.startswith("https") else None):
            return True
    except urllib.error.HTTPError:
        return True  # an error page is an answer too
    except OSError:
        return False


def watch(server: subprocess.Popen, url: str) -> tuple[bool, int | None]:
    """Wait until the server ends or hangs. Returns whether it ever worked, and its exit code (None: it hangs)."""
    worked, silent = False, 0
    while True:
        try:
            return worked, server.wait(CHECK_SECONDS if worked else min(1.0, CHECK_SECONDS))
        except subprocess.TimeoutExpired:
            pass
        if answers(url):
            worked, silent = True, 0
        elif worked:
            silent += 1
            if silent >= FROZEN_CHECKS:
                return worked, None


def run(options: list[str], program: str = __file__) -> int:
    url = health_url(options)
    while True:
        server = subprocess.Popen([sys.executable, program, "--server", *options])
        try:
            worked, code = watch(server, url)
        except KeyboardInterrupt:  # Ctrl+C reaches the server too: let it finish
            try:
                server.wait(10)
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                server.kill()
            return 0
        if code is None:
            server.kill()
            server.wait()
        elif code == 0 or not worked:  # stopped on purpose, or it can't start at all (such as a port in use)
            return code
        print(f"[dhwani] The server {'stopped answering' if code is None else 'crashed'}. Starting it again...", flush=True)
        time.sleep(PAUSE)


def _server(options: list[str]) -> None:
    import uvicorn

    sys.path.insert(0, ".")
    logging.getLogger("uvicorn.access").addFilter(lambda record: "/api/health" not in record.getMessage())
    uvicorn.main(options)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--server"]:
        _server(sys.argv[2:])
    else:
        sys.exit(run(sys.argv[1:]))
