"""yt-dlp on the phone: search, download, and update itself. Answers are JSON text, for Kotlin."""
import hashlib
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

_options: dict = {}
_updates = Path()
_log: list[str] = []


class _Logger:
    def debug(self, text):
        _log.append(text)

    info = warning = error = debug


def setup(qjs: str, work: str, updates: str) -> str:
    """Choose the newest yt-dlp there is, before it is imported. Returns its version."""
    global _updates
    _updates = Path(updates)
    ready = _updates / "ready.json"
    wheels = [str(_updates / name) for name in json.loads(ready.read_text())] if ready.is_file() else []
    sys.path[:0] = wheels
    try:
        import yt_dlp.version
    except Exception:  # a broken update must never take the downloader away
        if not wheels:
            raise
        ready.unlink()
        del sys.path[:len(wheels)]
        for name in [n for n in sys.modules if n.split(".")[0] in ("yt_dlp", "yt_dlp_ejs")]:
            del sys.modules[name]
        import yt_dlp.version
    _options.update(
        js_runtimes={"quickjs": {"path": qjs}},
        cachedir=str(Path(work) / "cache"),
        logger=_Logger(),
        verbose=True,
        noprogress=True,
        noplaylist=True,
    )
    return about()


def about() -> str:
    import yt_dlp
    import yt_dlp.version
    import yt_dlp_ejs

    return json.dumps({
        "version": yt_dlp.version.__version__, "ejs": yt_dlp_ejs.version, "from": yt_dlp.__file__, "python": sys.version.split()[0],
    })


def search(words: str) -> str:
    import yt_dlp

    with yt_dlp.YoutubeDL({**_options, "extract_flat": True}) as ydl:
        found = ydl.extract_info(f"ytsearch5:{words}", download=False)["entries"]
    return json.dumps([{"id": f["id"], "title": f["title"], "by": f.get("channel") or "", "seconds": f.get("duration")} for f in found])


def download(video: str, folder: str) -> str:
    import yt_dlp

    if not re.fullmatch(r"[\w-]{11}", video):
        raise ValueError("Not a YouTube video")
    _log.clear()
    begun = time.monotonic()
    with yt_dlp.YoutubeDL({
        **_options,
        "format": "bestaudio[ext=m4a]/bestaudio",
        "outtmpl": str(Path(folder) / "%(id)s.%(ext)s"),
        "fixup": "never",  # FFmpeg is a library here, not a program: Kotlin calls it next
    }) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={video}", download=True)
    return json.dumps({
        "path": info["requested_downloads"][0]["filepath"], "title": info["title"], "by": info.get("channel") or "",
        "format": f"{info['format_id']} {info.get('acodec')} {info.get('abr')}k", "seconds": round(time.monotonic() - begun, 1),
    })


def log() -> str:
    return "\n".join(_log)


def _wheel(package: str, version: str = "") -> tuple[dict, dict]:
    with urllib.request.urlopen(f"https://pypi.org/pypi/{package}/{version + '/' if version else ''}json", timeout=30) as answer:
        about_it = json.load(answer)
    return about_it["info"], next(f for f in about_it["urls"] if f["filename"].endswith("-py3-none-any.whl"))


def update() -> str:
    """Fetch the newest yt-dlp, with the challenge scripts it asks for. It is used from the next start of the app."""
    info, ytdlp = _wheel("yt-dlp")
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
    for old in _updates.glob("*.whl"):
        if old.name not in names and str(old) not in sys.path:
            old.unlink()
    return json.dumps({"version": info["version"], "ejs": needs})
