"""Settings from the .env file in Dhwani's folder. Import this before reading os.environ.

Variables that are already set win over the file, and empty lines in it count as not set.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, found, value = line.partition("=")
        name, value = name.strip(), value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if found and value and not name.startswith("#"):
            os.environ.setdefault(name, value)


load(ROOT / ".env")

SONGS_DIR = Path(os.environ.get("DHWANI_SONGS_DIR") or ROOT / "songs")
INDIC_DIR = Path(os.environ.get("DHWANI_INDIC_DIR") or ROOT / "lyrics-models")
