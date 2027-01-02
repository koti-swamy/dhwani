"""yt-dlp on the phone: search, download, and update itself. Answers are JSON text, for Kotlin."""
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

RESULTS = 10
LONGEST = 30 * 60  # seconds, as on the laptop

_options: dict = {}
_updates = Path()
_log: list[str] = []
_percent = 0


class _Logger:
    def debug(self, text):
        _log.append(text)

    info = warning = error = debug


def _forget_modules() -> None:
    for name in [n for n in sys.modules if n.split(".")[0] in ("yt_dlp", "yt_dlp_ejs")]:
        del sys.modules[name]


def _use_newest() -> None:
    """Import the newest yt-dlp there is. A broken update must never take the downloader away."""
    ready = _updates / "ready.json"
    wheels = [str(_updates / name) for name in json.loads(ready.read_text())] if ready.is_file() else []
    sys.path[:] = [p for p in sys.path if not p.startswith(str(_updates))]
    _forget_modules()
    sys.path[:0] = wheels
    try:
        import yt_dlp
        import yt_dlp_ejs  # noqa: F401
    except Exception:
        if not wheels:
            raise
        ready.unlink()
        del sys.path[:len(wheels)]
        _forget_modules()
        import yt_dlp  # noqa: F401


def setup(qjs: str, work: str, updates: str) -> None:
    global _updates
    _updates = Path(updates)
    _options.update(
        js_runtimes={"quickjs": {"path": qjs}},
        cachedir=str(Path(work) / "cache"),
        logger=_Logger(),
        verbose=True,
        noprogress=True,
        noplaylist=True,
        socket_timeout=20,
        retries=3,
    )
    from importlib.metadata import version

    ready = _updates / "ready.json"
    if ready.is_file():
        # A new app can bring a newer yt-dlp than the one it fetched long ago
        fetched = next((name.split("-")[1] for name in json.loads(ready.read_text()) if name.startswith("yt_dlp-")), "0")
        if _numbers(fetched) < _numbers(version("yt-dlp")):
            ready.unlink()
    _use_newest()


def _numbers(version: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", version))


def about() -> str:
    import yt_dlp.version
    import yt_dlp_ejs

    return json.dumps({"version": yt_dlp.version.__version__, "ejs": yt_dlp_ejs.version, "from": yt_dlp.__file__})


def plain(message: str) -> str:
    """What to tell the user."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", message)
    if re.search(r"resolve|unreachable|timed out|Connection|getaddrinfo|No address|urlopen error", text, re.I):
        return "YouTube can't be reached. Is this phone connected to the internet?"
    text = re.sub(r"^\w*(Error|Exception): ", "", text)
    text = re.sub(r"^ERROR:\s*(\[[^\]]+\]\s*[\w-]*:\s*)?", "", text)
    text = re.split(r"(?:; please report|\. See  ?https|Confirm you are on the latest)", text)[0].strip()
    return text[:200] or "The download did not work"


def may_be_old(message: str) -> bool:
    """Whether a newer yt-dlp could help: not if the video is gone or there is no internet."""
    return not re.search(r"can't be reached|unavailable|private|removed|not a youtube|members|age", plain(message), re.I)


def search(words: str) -> str:
    import yt_dlp

    with yt_dlp.YoutubeDL({**_options, "extract_flat": True}) as ydl:
        found = ydl.extract_info(f"ytsearch{2 * RESULTS}:{words}", download=False)["entries"]
    return json.dumps({"results": [
        {"id": f["id"], "title": f.get("title") or f["id"], "channel": f.get("channel") or f.get("uploader") or "", "seconds": int(f["duration"]), "have": ""}
        for f in found
        if f and re.fullmatch(r"[\w-]{11}", f.get("id") or "") and 0 < (f.get("duration") or 0) <= LONGEST and not f.get("live_status") == "is_live"
    ][:RESULTS]})


def _count(now: dict) -> None:
    global _percent
    whole = now.get("total_bytes") or now.get("total_bytes_estimate") or 0
    _percent = int(100 * (now.get("downloaded_bytes") or 0) / whole) if whole else 0


def progress() -> int:
    return _percent


def download(video: str, folder: str) -> str:
    global _percent
    import yt_dlp

    if not re.fullmatch(r"[\w-]{11}", video):
        raise ValueError("Not a YouTube video")
    _log.clear()
    _percent = 0
    with yt_dlp.YoutubeDL({
        **_options,
        "format": "bestaudio[ext=m4a]/bestaudio[acodec=opus]",
        "outtmpl": str(Path(folder) / "%(id)s.%(ext)s"),
        "fixup": "never",  # Kotlin makes an ordinary file of it
        "progress_hooks": [_count],
        "match_filter": yt_dlp.utils.match_filter_func(f"!is_live & duration <= {LONGEST}"),
    }) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={video}", download=True)
    if not info or not info.get("requested_downloads"):
        raise ValueError("Live streams and videos over 30 minutes can't be added")
    return json.dumps({
        "path": info["requested_downloads"][0]["filepath"], "video": video, "title": info.get("track") or info["title"],
        "artist": info.get("artist") or info.get("channel") or "", "album": info.get("album") or "", "seconds": info.get("duration") or 0,
    })


def log() -> str:
    return "\n".join(_log)


def _wheel(package: str, version: str = "") -> tuple[dict, dict]:
    with urllib.request.urlopen(f"https://pypi.org/pypi/{package}/{version + '/' if version else ''}json", timeout=30) as answer:
        about_it = json.load(answer)
    return about_it["info"], next(f for f in about_it["urls"] if f["filename"].endswith("-py3-none-any.whl"))


def update() -> bool:
    """Fetch the newest yt-dlp, with the challenge scripts it asks for. False if this is the newest already."""
    import yt_dlp.version

    info, ytdlp = _wheel("yt-dlp")
    if _numbers(info["version"]) <= _numbers(yt_dlp.version.__version__):
        return False
    needs = next(m[1] for r in info["requires_dist"] if (m := re.match(r"yt-dlp-ejs==([\d.]+)", r)))
    names = []
    for file in (ytdlp, _wheel("yt-dlp-ejs", needs)[1]):
        with urllib.request.urlopen(file["url"], timeout=120) as answer:
            data = answer.read()
        if hashlib.sha256(data).hexdigest() != file["digests"]["sha256"]:
            raise ValueError("The update arrived damaged")
        name = Path(file["filename"]).name
        (_updates / name).write_bytes(data)
        names.append(name)
    (_updates / "ready.tmp").write_text(json.dumps(names))
    (_updates / "ready.tmp").replace(_updates / "ready.json")
    _use_newest()
    for old in _updates.glob("*.whl"):
        if old.name not in names:
            old.unlink()
    return True
