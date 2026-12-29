"""Song files on disk: finding them, and reading what they say about themselves (tags, length, cover)."""
from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
from typing import Any

import mutagen
from mutagen.flac import Picture
from mutagen.id3 import ID3
from mutagen.mp4 import MP4Tags

TYPES = {
    ".mp3": "audio/mpeg", ".flac": "audio/flac", ".m4a": "audio/mp4", ".ogg": "audio/ogg", ".opus": "audio/ogg", ".wav": "audio/wav",
}
MOST_COVER_BYTES = 10 * 1024 * 1024
MOST_LETTERS = 200

FIELDS = ("title", "performer", "band", "composer", "album", "language", "date")
ID3_KEYS = dict(zip(FIELDS, ("TIT2", "TPE1", "TPE2", "TCOM", "TALB", "TLAN", "TDRC")))
MP4_KEYS = dict(zip(FIELDS, ("\xa9nam", "\xa9ART", "aART", "\xa9wrt", "\xa9alb", "", "\xa9day")))
OTHER_KEYS = dict(zip(FIELDS, ("title", "artist", "albumartist", "composer", "album", "language", "date")))

LANGUAGES = {
    "Telugu": ("tel", "te"), "Tamil": ("tam", "ta"), "Hindi": ("hin", "hi"), "Kannada": ("kan", "kn"), "Malayalam": ("mal", "ml"),
    "Marathi": ("mar", "mr"), "Sanskrit": ("san", "sa"), "Punjabi": ("pan", "pa"), "Bengali": ("ben", "bn"), "Gujarati": ("guj", "gu"),
    "English": ("eng", "en"),
}
# First letter of each script's block in Unicode; every block has 128. Devanagari is taken for Hindi
SCRIPTS = {0x0900: "Hindi", 0x0980: "Bengali", 0x0A00: "Punjabi", 0x0A80: "Gujarati", 0x0B80: "Tamil", 0x0C00: "Telugu", 0x0C80: "Kannada",
           0x0D00: "Malayalam"}

# Download sites write their address into the tags: "Song - SomeSongs.com"
_SITE = re.compile(
    r"[\s\-–|~:]*[\[(]?\s*(?:www\.[\w.-]+|[\w-]*(?:songs?|mp3|wap|music|masti|tunes)[\w-]*\.(?:com|info|net|org|in|me|co|fm|pk|se))\b\s*[\])]?",
    re.IGNORECASE,
)
_SOUNDTRACK = re.compile(r"\s*[\[(-]\s*(?:the\s+)?(?:original\s+)?(?:motion\s+picture\s+)?(?:soundtrack|ost)\s*[\])]?\s*$", re.IGNORECASE)
_NOTHING = {"", "unknown", "unknown artist", "unknown album", "various", "various artists", "untitled"}


@dataclass
class Song:
    duration: float
    bitrate: int
    size: int
    title: str = ""
    performer: str = ""
    composer: str = ""
    album: str = ""
    language: str = ""
    date: str = ""
    cover: bytes = b""


def find(folder: Path) -> dict[str, Path]:
    """Every song in the folder and the folders in it, by its path from there ("Album/Song.mp3").

    Hidden folders (Dhwani's .deleted, .originals and .incoming) and the covers folder are left out."""
    found: dict[str, Path] = {}
    for place, folders, files in os.walk(folder):
        top = Path(place) == folder
        folders[:] = sorted(f for f in folders if not f.startswith(".") and not (top and f.lower() == "covers"))
        for name in sorted(files):
            if not name.startswith(".") and Path(name).suffix.lower() in TYPES:
                path = Path(place) / name
                found[path.relative_to(folder).as_posix()] = path
    return found


def _clean(value: Any) -> str:
    values = getattr(value, "text", value)
    parts = values if isinstance(values, (list, tuple)) else [values]
    text = ", ".join(str(p) for p in parts if p is not None).replace("\x00", ", ")
    text = re.sub(r"\s+", " ", _SITE.sub("", text)).strip(" -–|,")
    return "" if text.lower() in _NOTHING else text[:MOST_LETTERS]


def picture_type(data: bytes) -> str:
    """The file ending for a picture, or "" if it isn't one that browsers show."""
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    return ".webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else ""


def _cover(file: Any, tags: Any) -> bytes:
    pictures: list[tuple[int, bytes]] = []  # kind (3: front cover), picture
    if isinstance(tags, ID3):
        pictures = [(p.type, p.data) for p in tags.getall("APIC")]
    elif isinstance(tags, MP4Tags):
        pictures = [(3, bytes(p)) for p in tags.get("covr", [])]
    else:
        found = list(getattr(file, "pictures", []))
        for text in (tags.get("metadata_block_picture") or []) if tags else []:
            found.append(Picture(base64.b64decode(text)))
        pictures = [(p.type, p.data) for p in found]
    good = [(kind != 3, n, data) for n, (kind, data) in enumerate(pictures) if picture_type(data) and len(data) <= MOST_COVER_BYTES]
    return min(good)[2] if good else b""


def read(path: Path) -> Song | None:
    """What a file says about its song, or None if it can't be played."""
    try:
        size = path.stat().st_size
        file = mutagen.File(str(path))
        length = float(file.info.length or 0) if file is not None else 0.0
    except Exception:  # mutagen has many kinds of errors for broken files
        return None
    if length <= 0:
        return None
    song = Song(length, int(getattr(file.info, "bitrate", 0) or 0), size)
    tags = file.tags
    keys = ID3_KEYS if isinstance(tags, ID3) else MP4_KEYS if isinstance(tags, MP4Tags) else OTHER_KEYS
    try:
        said = {field: _clean(tags.get(key)) if tags and key and tags.get(key) else "" for field, key in keys.items()}
    except Exception:
        said = dict.fromkeys(FIELDS, "")
    song.title, song.composer = said["title"], said["composer"]
    song.performer = said["performer"] or said["band"]
    song.album = _SOUNDTRACK.sub("", said["album"]).strip()
    song.date = said["date"][:10] if re.match(r"\d{4}", said["date"]) else ""
    code = said["language"].lower()
    song.language = next((name for name, codes in LANGUAGES.items() if code == name.lower() or code in codes), "")
    try:
        song.cover = _cover(file, tags)
    except Exception:
        pass
    return song


def title_from_name(path: Path) -> str:
    """A title for a song without one: its file name without the track number and the video's id."""
    name = re.sub(r"\s*\[[\w-]{11}\]$", "", path.stem).split("｜")[0].replace("_", " ")
    name = re.sub(r"^0\d{1,2}[\s.-]+(?=\S)", "", name)
    return re.sub(r"\s+", " ", _SITE.sub("", name)).strip(" -–") or path.stem


def written_language(*texts: str) -> str:
    """The language that the names tell: "(Tamil)", or letters of its script. "" if they don't."""
    text = " ".join(texts)
    for name in LANGUAGES:
        if re.search(rf"(?<![a-z]){name}(?![a-z])", text, re.IGNORECASE):
            return name
    return next((SCRIPTS[ord(c) & ~0x7F] for c in text if ord(c) & ~0x7F in SCRIPTS), "")


def save_cover(data: bytes, folder: Path) -> str:
    """Keep a cover and return its file name. Songs with the same cover share it. "" if it can't be kept."""
    if not data:
        return ""
    name = f"local_{hashlib.sha256(data).hexdigest()[:24]}{picture_type(data)}"
    try:
        if not (folder / name).is_file():
            folder.mkdir(parents=True, exist_ok=True)
            unfinished = folder / f"{name}.part"
            unfinished.write_bytes(data)
            unfinished.replace(folder / name)
    except OSError:
        return ""
    return name
