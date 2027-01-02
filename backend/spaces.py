"""Spaces: each person at home has their own songs, likes, playlists, Up Next and play counts.

The song files, their details and their lyrics are shared. A request says which space it is for in the header
X-Dhwani-Space; without one it is the first space, as for pages from before there were spaces.
A PIN keeps family members out of each other's space. It is not meant to stop an attacker.

Forgotten PIN: python spaces.py reset-pin "Name"
"""
from __future__ import annotations

from contextvars import ContextVar
import hashlib
import json
import secrets
import sqlite3
import sys
import threading
import time
from typing import Any, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from indexer import first_space, get_conn, give

MOST_SPACES = 30
MOST_TRIES = 5  # wrong PINs in a row, then a pause
PAUSE_SECONDS = 60

Scope = Literal["space", "all"]

# What the request being answered said: the space's id, and the key that opening it with its PIN gave
_asked: ContextVar[tuple[str, str]] = ContextVar("space", default=("", ""))
_tries: dict[int, tuple[int, float]] = {}  # wrong PINs in a row, and when the last one was
_trying = threading.Lock()

router = APIRouter(prefix="/api/spaces")


def remember(space: str, key: str) -> None:
    _asked.set((space.strip(), key.strip()))


def _hash_pin(pin: str, salt: str) -> str:
    return hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


def _hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _has_key(conn: sqlite3.Connection, space: int) -> bool:
    key = _asked.get()[1]
    return bool(key and conn.execute("SELECT 1 FROM space_keys WHERE space_id = ? AND key_hash = ?", (space, _hash_key(key))).fetchone())


def asked_for(conn: sqlite3.Connection) -> Optional[int]:
    """The space a request names, whether or not it may open it. None if it names none or one that is gone."""
    said = _asked.get()[0]
    row = conn.execute("SELECT id FROM spaces WHERE id = ?", (int(said),)).fetchone() if said.isascii() and said.isdigit() and len(said) < 19 else None
    return row["id"] if row else None


def for_sync(conn: sqlite3.Connection) -> Optional[int]:
    """Where a device's likes and plays go: its space, locked or not. None if that was removed."""
    return asked_for(conn) if _asked.get()[0] else first_space(conn)


def for_songs(conn: sqlite3.Connection) -> int:
    """Where a song that is sent goes: its space, locked or not. The first one if that was removed, so that no song is lost."""
    return asked_for(conn) or first_space(conn)


def check_open(conn: sqlite3.Connection, space: int) -> None:
    row = conn.execute("SELECT name, pin_hash FROM spaces WHERE id = ?", (space,)).fetchone()
    if not row:
        raise HTTPException(404, "This space was removed", headers={"X-Dhwani-Space": "gone"})
    if row["pin_hash"] and not _has_key(conn, space):
        raise HTTPException(403, f"{row['name']}'s space needs its PIN", headers={"X-Dhwani-Space": "locked"})


def current(conn: sqlite3.Connection) -> int:
    """The space this request is for. Refuses one that was removed, or that is locked with a PIN."""
    space = asked_for(conn)
    if space is None:
        if _asked.get()[0]:
            raise HTTPException(404, "This space was removed", headers={"X-Dhwani-Space": "gone"})
        space = first_space(conn)
    check_open(conn, space)
    return space


def personal(conn: sqlite3.Connection, space: int) -> dict[int, dict[str, Any]]:
    """What is this space's own about each song it knows."""
    return {r["track_id"]: dict(r) for r in conn.execute("SELECT * FROM space_tracks WHERE space_id = ?", (space,))}


def members(conn: sqlite3.Connection) -> dict[int, list[int]]:
    """The spaces that have each song."""
    found: dict[int, list[int]] = {}
    for r in conn.execute("SELECT track_id, space_id FROM space_tracks WHERE in_space = 1 ORDER BY space_id"):
        found.setdefault(r["track_id"], []).append(r["space_id"])
    return found


def songs(conn: sqlite3.Connection, scope: Scope = "all") -> list[sqlite3.Row]:
    """The library's songs, or only those of the space the request is for."""
    if scope == "all":
        return conn.execute("SELECT * FROM tracks WHERE missing = 0").fetchall()
    return conn.execute(
        "SELECT * FROM tracks WHERE missing = 0 AND id IN (SELECT track_id FROM space_tracks WHERE space_id = ? AND in_space = 1)",
        (current(conn),),
    ).fetchall()


def like(conn: sqlite3.Connection, space: int, track_id: int, liked: bool, at: str) -> None:
    """A like may come late from a phone that was away: a newer one wins."""
    conn.execute(
        """
        INSERT INTO space_tracks(space_id, track_id, in_space, liked, liked_at) VALUES (?, ?, 0, ?, ?)
        ON CONFLICT(space_id, track_id) DO UPDATE SET liked = excluded.liked, liked_at = excluded.liked_at
        WHERE COALESCE(liked_at, '') <= excluded.liked_at
        """,
        (space, track_id, int(liked), at),
    )


def play(conn: sqlite3.Connection, space: int, track_id: int, at: str, device: str) -> None:
    conn.execute(
        """
        INSERT INTO space_tracks(space_id, track_id, in_space, plays, last_played_at) VALUES (?, ?, 0, 1, ?)
        ON CONFLICT(space_id, track_id) DO UPDATE SET plays = plays + 1,
            last_played_at = MAX(COALESCE(last_played_at, ''), excluded.last_played_at)
        """,
        (space, track_id, at),
    )
    conn.execute("INSERT INTO play_history(track_id, device_id, played_at, space_id) VALUES (?, ?, ?, ?)", (track_id, device[:32], at, space))


def forget_song(conn: sqlite3.Connection, track_id: int) -> None:
    """Take a song that is being deleted out of every playlist and Up Next."""
    for p in conn.execute("SELECT id, track_ids FROM playlists").fetchall():
        ids = json.loads(p["track_ids"] or "[]")
        if track_id in ids:
            conn.execute("UPDATE playlists SET track_ids = ? WHERE id = ?", (json.dumps([i for i in ids if i != track_id]), p["id"]))
    for q in conn.execute("SELECT space_id, track_ids, current_index FROM space_queue").fetchall():
        ids = json.loads(q["track_ids"] or "[]")
        if track_id in ids:
            index = q["current_index"] - (ids.index(track_id) < q["current_index"])
            ids.remove(track_id)
            conn.execute(
                "UPDATE space_queue SET track_ids = ?, current_index = ? WHERE space_id = ?",
                (json.dumps(ids), max(0, min(index, len(ids) - 1)), q["space_id"]),
            )


# --- Making, opening and changing spaces -----------------------------------------


def _describe(conn: sqlite3.Connection, space: Optional[int] = None) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT s.id, s.name, s.color, s.pin_hash != '' AS locked,
               (SELECT COUNT(*) FROM space_tracks m JOIN tracks t ON t.id = m.track_id
                WHERE m.space_id = s.id AND m.in_space = 1 AND t.missing = 0) AS songs
        FROM spaces s WHERE ? IS NULL OR s.id = ? ORDER BY s.id
        """,
        (space, space),
    ).fetchall()
    return [{**dict(r), "locked": bool(r["locked"])} for r in rows]


def _new_key(conn: sqlite3.Connection, space: int) -> str:
    key = secrets.token_urlsafe(24)
    conn.execute("INSERT INTO space_keys(key_hash, space_id) VALUES (?, ?)", (_hash_key(key), space))
    return key


def _set_pin(conn: sqlite3.Connection, space: int, pin: str) -> str:
    """Set the PIN, or remove it with "". Devices that had the space open need the new one. Returns a key for this device."""
    conn.execute("DELETE FROM space_keys WHERE space_id = ?", (space,))
    salt = secrets.token_hex(16) if pin else ""
    conn.execute("UPDATE spaces SET pin_hash = ?, pin_salt = ? WHERE id = ?", (_hash_pin(pin, salt) if pin else "", salt, space))
    return _new_key(conn, space) if pin else ""


def _free_name(conn: sqlite3.Connection, name: str, but: int = 0) -> str:
    name = " ".join(name.split())
    if not name:
        raise HTTPException(400, "Give the space a name")
    if any(r["name"].casefold() == name.casefold() for r in conn.execute("SELECT name FROM spaces WHERE id != ?", (but,))):
        raise HTTPException(409, f"There is already a space called {name}")
    return name


PIN = r"^(\d{4,8})?$"
COLOR = r"^#[0-9a-fA-F]{6}$"


class SpaceCreate(BaseModel):
    name: str = Field(max_length=40)
    color: str = Field("#78c6a3", pattern=COLOR)
    pin: str = Field("", pattern=PIN)
    start: Literal["all", "empty"] = "empty"  # "all": with every song that is on the laptop now


class SpaceUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=40)
    color: Optional[str] = Field(None, pattern=COLOR)
    pin: Optional[str] = Field(None, pattern=PIN)  # "": no PIN any more


class SpaceOpen(BaseModel):
    pin: str = Field(max_length=20)


class SpaceSongs(BaseModel):
    track_ids: list[int] = Field(max_length=20000)
    add: bool = True


@router.get("")
def list_spaces() -> dict:
    with get_conn() as conn:
        return {"spaces": _describe(conn)}


def create(body: SpaceCreate) -> dict:
    with get_conn() as conn:
        name = _free_name(conn, body.name)
        if conn.execute("SELECT COUNT(*) FROM spaces").fetchone()[0] >= MOST_SPACES:
            raise HTTPException(409, f"There can be {MOST_SPACES} spaces at most")
        space = int(conn.execute("INSERT INTO spaces(name, color) VALUES (?, ?)", (name, body.color)).lastrowid or 0)
        key = _set_pin(conn, space, body.pin) if body.pin else ""
        if body.start == "all":
            give(conn, space, [r["id"] for r in conn.execute("SELECT id FROM tracks")])
        return {**_describe(conn, space)[0], "key": key}


def change(space: int, body: SpaceUpdate) -> dict:
    with get_conn() as conn:
        check_open(conn, space)
        if body.name is not None:
            conn.execute("UPDATE spaces SET name = ? WHERE id = ?", (_free_name(conn, body.name, space), space))
        if body.color is not None:
            conn.execute("UPDATE spaces SET color = ? WHERE id = ?", (body.color, space))
        key = _set_pin(conn, space, body.pin) if body.pin is not None else None
        made = _describe(conn, space)[0]
        return made if key is None else {**made, "key": key}


def remove(space: int) -> dict:
    """Remove a space with its likes, playlists and Up Next. Its songs stay on the laptop."""
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        check_open(conn, space)
        if conn.execute("SELECT COUNT(*) FROM spaces").fetchone()[0] < 2:
            raise HTTPException(409, "This is the only space, so it has to stay")
        conn.execute("DELETE FROM spaces WHERE id = ?", (space,))
    return {"deleted": space}


@router.post("/songs")
def change_songs(body: SpaceSongs) -> dict:
    """Add songs to the space, or take them out of it. The files, likes and playlists stay as they are."""
    with get_conn() as conn:
        space = current(conn)
        if body.add:
            give(conn, space, body.track_ids)
        else:
            conn.executemany(
                "UPDATE space_tracks SET in_space = 0 WHERE space_id = ? AND track_id = ?", [(space, i) for i in body.track_ids]
            )
        return _describe(conn, space)[0]


@router.post("/{space}/open")
def open_space(space: int, body: SpaceOpen) -> dict:
    """The key to a locked space, for its PIN."""
    with get_conn() as conn:
        row = conn.execute("SELECT pin_hash, pin_salt FROM spaces WHERE id = ?", (space,)).fetchone()
        if not row:
            raise HTTPException(404, "This space was removed", headers={"X-Dhwani-Space": "gone"})
        if not row["pin_hash"]:
            return {"key": ""}
        with _trying:  # one at a time, so that many at once can't pass the limit
            wrong, at = _tries.get(space, (0, 0.0))
            if wrong >= MOST_TRIES and time.monotonic() - at < PAUSE_SECONDS:
                raise HTTPException(429, "Too many wrong PINs. Try again in a minute")
            if not secrets.compare_digest(_hash_pin(body.pin, row["pin_salt"]), row["pin_hash"]):
                _tries[space] = ((wrong if wrong < MOST_TRIES else 0) + 1, time.monotonic())
                raise HTTPException(403, "That PIN is not right")
            _tries.pop(space, None)
        return {"key": _new_key(conn, space)}


def reset_pin(name: str) -> bool:
    with get_conn() as conn:
        found = [r["id"] for r in conn.execute("SELECT id, name FROM spaces") if r["name"].casefold() == " ".join(name.split()).casefold()]
        for space in found:
            _set_pin(conn, space, "")
    return bool(found)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "reset-pin":
        sys.exit('Usage: python spaces.py reset-pin "Name"')
    if not reset_pin(sys.argv[2]):
        sys.exit(f"There is no space called {sys.argv[2]}")
    print(f"{sys.argv[2]}'s space opens without a PIN now")
