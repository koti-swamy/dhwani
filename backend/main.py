import base64
import filecmp
import ipaddress
import json
import os
import random
import re
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Callable, Literal, Optional

import httpx
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, Field

import catalogue
import importer
import joint
import loudness
import phone
import remote
import review
import samesong
import search as library_search
import songfiles
import songlyrics
import spaces
import updates
import voice as voice_engine
import voice_resolver
from sounds import phonetic_key, sound_key
from indexer import (
    APP_DIR,
    CERTS_DIR,
    COVERS_DIR,
    GEN_COVERS_DIR,
    SCENES_DIR,
    SONGS_DIR,
    get_conn,
    give,
    index_library,
    init_db,
)

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.1:8b")
FRONTEND_DIST = APP_DIR / "frontend" / "dist"

app = FastAPI(title="Dhwani API", version=updates.VERSION)
# Optional: set DHWANI_PASSWORD to require a login (any username) for every /api request.
# No CORS headers are sent, so other websites cannot read or change the library.
APP_PASSWORD = os.environ.get("DHWANI_PASSWORD", "")


@app.middleware("http")
async def require_password(request: Request, call_next):
    spaces.remember(request.headers.get("x-dhwani-space", ""), request.headers.get("x-dhwani-space-key", ""))
    if APP_PASSWORD and request.url.path.startswith("/api/"):
        supplied = ""
        scheme, _, encoded = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() == "basic":
            try:
                supplied = base64.b64decode(encoded).decode("utf-8").partition(":")[2]
            except ValueError:
                pass
        if not secrets.compare_digest(supplied.encode(), APP_PASSWORD.encode()):
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="Dhwani", charset="UTF-8"'})
    return await call_next(request)


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    with get_conn() as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
    if cnt == 0:
        index_library()
    review.resume()
    importer.resume()
    loudness.start()


def row_to_track(r: Any, mine: Optional[dict[str, Any]] = None, space_ids: Optional[list[int]] = None) -> dict[str, Any]:
    """A song as the app shows it. `mine` is what one space knows about it, and `space_ids` are all spaces that have it."""
    mine = mine or {}
    tags = []
    try:
        tags = json.loads(r["tags"] or "[]")
    except Exception:
        pass
    cover_url = f"/api/covers/track/{r['cover_file']}" if r["cover_file"] else ""
    return {
        "id": r["id"],
        "yt_id": r["yt_id"],
        "title": r["title"],
        "artist": r["artist"],
        "singer": r["singer"],
        "music_director": r["music_director"],
        "cast": r["cast"],
        "movie": r["movie"],
        "release_date": r["release_date"],
        "language": r["language"],
        "category": r["category"],
        "mood": r["mood"],
        "tags": tags,
        "duration": round(float(r["duration"] or 0), 2),
        "bitrate": r["bitrate"],
        "file_size": r["file_size"],
        "cover_url": cover_url,
        "liked": bool(mine.get("liked")),
        "plays": mine.get("plays", 0),
        "last_played_at": mine.get("last_played_at"),
        "added_at": mine.get("added_at") or r["added_at"],
        "space_ids": space_ids or [],
        "gain_db": r["gain_db"],
        "lyrics_version": r["lyrics_version"],
        "trimmed": bool(r["trimmed"]),
        "stream_url": songlyrics.stream_url(r["id"], r["audio_version"]),
    }


def shown(conn: sqlite3.Connection) -> Callable[[Any], dict[str, Any]]:
    """Makes songs from rows, with the likes and plays of the space that asks."""
    mine, having = spaces.personal(conn, spaces.current(conn)), spaces.members(conn)
    return lambda r: row_to_track(r, mine.get(r["id"]), having.get(r["id"]))


@app.get("/api/health")
def health() -> dict:
    with get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) FROM tracks WHERE missing = 0").fetchone()[0]
        liked = conn.execute(
            "SELECT COUNT(*) FROM tracks t JOIN space_tracks m ON m.track_id = t.id WHERE m.space_id = ? AND m.liked = 1 AND t.missing = 0",
            (spaces.asked_for(conn) or spaces.first_space(conn),),
        ).fetchone()[0]
        # Goes up when a song gets lyrics: open pages compare it with their own songs
        lyrics = conn.execute("SELECT COALESCE(SUM(lyrics_version), 0) FROM tracks").fetchone()[0]
    return {"status": "ok", "app": "Dhwani", "tracks": total, "liked": liked, "lyrics": lyrics}


@app.get("/api/tracks")
def list_tracks(
    q: str = Query("", max_length=120),
    scope: str = Query("", max_length=32),
    category: str = "",
    mood: str = "",
    artist: str = "",
    language: str = "",
    liked: Optional[bool] = None,
) -> dict:
    with get_conn() as conn:
        space, as_track = spaces.current(conn), shown(conn)
    sql = "SELECT * FROM tracks WHERE missing = 0"
    params: list[Any] = []
    if category:
        sql += " AND category = ?"
        params.append(category)
    if mood:
        sql += " AND mood = ?"
        params.append(mood)
    if artist:
        sql += " AND artist = ?"
        params.append(artist)
    if language:
        sql += " AND language = ?"
        params.append(language)
    if liked is True:
        sql += " AND id IN (SELECT track_id FROM space_tracks WHERE space_id = ? AND liked = 1)"
        params.append(space)

    scope_key = (scope or "all").strip().lower()
    scope_cols = {
        "title": ("title",),
        "cast": ("cast",),
        "music_director": ("music_director", "artist"),  # older songs have their composer only in "artist"
        "movie": ("movie",),
        "singer": ("singer",),
        "language": ("language",),
    }.get(scope_key, ("title", "cast", "music_director", "movie", "singer", "artist", "category", "mood", "language"))

    query_text = q.strip()
    fuzzy_used = False
    if query_text:
        like = f"%{query_text}%"
        like_clause = " OR ".join(f'"{c}" LIKE ?' for c in scope_cols)
        sql_with_q = f"{sql} AND ({like_clause}) ORDER BY title COLLATE NOCASE ASC"
        with get_conn() as conn:
            rows = conn.execute(sql_with_q, [*params, *([like] * len(scope_cols))]).fetchall()
        tracks = [as_track(r) for r in rows]

        # Typo / phonetic fallback using rapidfuzz + jellyfish Metaphone
        if not tracks:
            import difflib
            try:
                from rapidfuzz import fuzz as rf_fuzz
            except Exception:
                rf_fuzz = None
            try:
                import jellyfish
            except Exception:
                jellyfish = None

            q_phon = phonetic_key(query_text)
            q_meta = jellyfish.metaphone(query_text) if jellyfish else ""
            q_tokens = [t for t in q_phon.split() if len(t) >= 2]
            with get_conn() as conn:
                all_rows = conn.execute(sql, params).fetchall()
            scored: list[tuple[float, dict[str, Any]]] = []
            for r in all_rows:
                td = as_track(r)
                best = 0.0
                for col in scope_cols:
                    val = str(td.get(col, "") or "").strip()
                    if not val:
                        continue
                    v_phon = phonetic_key(val)
                    if q_phon and q_phon in v_phon:
                        best = max(best, 0.92)
                        continue
                    if rf_fuzz is not None:
                        rf_score = max(
                            rf_fuzz.partial_ratio(query_text.lower(), val.lower()),
                            rf_fuzz.WRatio(query_text.lower(), val.lower()) * 0.95,
                        ) / 100.0
                        best = max(best, rf_score)
                    v_tokens = [t for t in v_phon.split() if len(t) >= 2]
                    if q_tokens and v_tokens:
                        tok_scores = []
                        for qt in q_tokens:
                            bt = 0.0
                            qt_m = jellyfish.metaphone(qt) if jellyfish else ""
                            for vt in v_tokens:
                                if qt in vt or (len(vt) >= 4 and vt in qt):
                                    bt = max(bt, 0.88)
                                elif qt_m and jellyfish and jellyfish.metaphone(vt) == qt_m:
                                    bt = max(bt, 0.87)
                                else:
                                    sim = (rf_fuzz.ratio(qt, vt) / 100.0) if rf_fuzz is not None else difflib.SequenceMatcher(None, qt, vt).ratio()
                                    if sim >= 0.72:
                                        bt = max(bt, sim * 0.92)
                            tok_scores.append(bt)
                        if all(s > 0 for s in tok_scores):
                            best = max(best, sum(tok_scores) / len(tok_scores))
                    elif q_meta and jellyfish and jellyfish.metaphone(val) == q_meta:
                        best = max(best, 0.85)
                if best >= 0.72:
                    scored.append((best, td))
            scored.sort(key=lambda x: (-x[0], x[1]["title"].lower()))
            tracks = [td for _, td in scored]
            fuzzy_used = bool(tracks)
        return {"tracks": tracks, "count": len(tracks), "fuzzy": fuzzy_used, "scope": scope_key}

    sql += " ORDER BY title COLLATE NOCASE ASC"
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return {"tracks": [as_track(r) for r in rows], "count": len(rows), "fuzzy": False, "scope": scope_key}


@app.get("/api/tracks/{track_id}")
def get_track(track_id: int) -> dict:
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM tracks WHERE id=?", (track_id,)).fetchone()
        if not r:
            raise HTTPException(404, "Track not found")
        return shown(conn)(r)


@app.post("/api/tracks/{track_id}/like")
def toggle_like(track_id: int) -> dict:
    with get_conn() as conn:
        space = spaces.current(conn)
        if not conn.execute("SELECT 1 FROM tracks WHERE id=?", (track_id,)).fetchone():
            raise HTTPException(404, "Track not found")
        new_val = not spaces.personal(conn, space).get(track_id, {}).get("liked")
        conn.execute("UPDATE space_tracks SET liked_at = NULL WHERE space_id = ? AND track_id = ?", (space, track_id))  # this is the newest
        spaces.like(conn, space, track_id, new_val, now_text())
    return {"id": track_id, "liked": bool(new_val)}


@app.post("/api/tracks/{track_id}/play")
def record_play(track_id: int, device_id: str = "laptop") -> dict:
    with get_conn() as conn:
        space = spaces.current(conn)
        if not conn.execute("SELECT 1 FROM tracks WHERE id=?", (track_id,)).fetchone():
            raise HTTPException(404, "Track not found")
        spaces.play(conn, space, track_id, now_text(), device_id)
        return {"id": track_id, "plays": spaces.personal(conn, space)[track_id]["plays"]}


def now_text() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class SyncEvent(BaseModel):
    id: str = Field(min_length=8, max_length=64)
    kind: Literal["like", "play"]
    track_id: int
    liked: bool = False
    at: int = Field(ge=0)  # milliseconds since 1970
    device: str = "laptop"


class SyncRequest(BaseModel):
    events: list[SyncEvent] = Field(max_length=1000)


@app.post("/api/sync")
def sync(body: SyncRequest) -> dict:
    """Likes and plays from a device, possibly made hours ago. Each event id counts once.

    They are taken for a locked space too: the device may have left it since. It then hears nothing back about that space."""
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    touched: set[int] = set()
    with get_conn() as conn:
        space = spaces.for_sync(conn)
        if space is None:
            return {"tracks": []}  # the space was removed: its likes are not wanted any more
        for e in body.events:
            if not conn.execute("INSERT OR IGNORE INTO sync_events(id) VALUES (?)", (e.id,)).rowcount:
                touched.add(e.track_id)  # sent before, but the answer may have been lost
                continue
            if not conn.execute("SELECT 1 FROM tracks WHERE id=?", (e.track_id,)).fetchone():
                continue  # deleted meanwhile
            at = datetime.fromtimestamp(min(e.at, now_ms) / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            if e.kind == "like":
                spaces.like(conn, space, e.track_id, e.liked, at)
            else:
                spaces.play(conn, space, e.track_id, at, e.device)
            touched.add(e.track_id)
        conn.commit()
        try:
            spaces.check_open(conn, space)
        except HTTPException:
            return {"tracks": []}
        mine = spaces.personal(conn, space)
        there = {r["id"] for r in conn.execute("SELECT id FROM tracks")}
    return {"tracks": [
        {"id": i, "liked": bool(m.get("liked")), "plays": m.get("plays", 0), "last_played_at": m.get("last_played_at")}
        for i in touched & there for m in [mine.get(i, {})]
    ]}


class TrackTagsUpdate(BaseModel):
    title: Optional[str] = None
    movie: Optional[str] = None
    category: Optional[str] = None
    mood: Optional[str] = None
    artist: Optional[str] = None
    music_director: Optional[str] = None
    singer: Optional[str] = None
    language: Optional[str] = None
    tags: Optional[list[str]] = None


@app.patch("/api/tracks/{track_id}/tags")
def update_track_tags(track_id: int, body: TrackTagsUpdate) -> dict:
    with get_conn() as conn:
        as_track = shown(conn)
        r = conn.execute("SELECT * FROM tracks WHERE id=?", (track_id,)).fetchone()
        if not r:
            raise HTTPException(404, "Track not found")
        cat = body.category if body.category is not None else r["category"]
        mood = body.mood if body.mood is not None else r["mood"]
        composer = body.music_director.strip() if body.music_director is not None else r["music_director"]
        singer = body.singer.strip() if body.singer is not None else r["singer"]
        if body.artist is not None:
            artist = body.artist
        elif composer != r["music_director"] or (singer != r["singer"] and r["artist"] in (r["singer"], "Various Artists", "")):
            artist = composer or singer or "Various Artists"  # the one name shown under a song
        else:
            artist = r["artist"]
        lang = body.language if body.language is not None else r["language"]
        tags = body.tags if body.tags is not None else json.loads(r["tags"] or "[]")
        title = (body.title if body.title is not None else r["title"]).strip() or r["title"]
        movie = body.movie.strip() if body.movie is not None else r["movie"]
        conn.execute(
            "UPDATE tracks SET title=?, movie=?, category=?, mood=?, artist=?, music_director=?, singer=?, language=?, tags=? WHERE id=?",
            (title, movie, cat, mood, artist, composer, singer, lang, json.dumps(list(dict.fromkeys(tags))), track_id),
        )
        if cat:
            conn.execute("INSERT OR IGNORE INTO custom_tags(kind, name) VALUES('category', ?)", (cat,))
        if mood:
            conn.execute("INSERT OR IGNORE INTO custom_tags(kind, name) VALUES('mood', ?)", (mood,))
        conn.commit()
        updated = conn.execute("SELECT * FROM tracks WHERE id=?", (track_id,)).fetchone()
    return as_track(updated)


@app.get("/api/browse")
def browse_groups() -> dict:
    with get_conn() as conn:
        cats = conn.execute(
            "SELECT category AS name, COUNT(*) AS count FROM tracks WHERE missing = 0 GROUP BY category ORDER BY count DESC, name ASC"
        ).fetchall()
        moods = conn.execute(
            "SELECT mood AS name, COUNT(*) AS count FROM tracks WHERE missing = 0 GROUP BY mood ORDER BY count DESC, name ASC"
        ).fetchall()
        artists = conn.execute(
            "SELECT artist AS name, COUNT(*) AS count FROM tracks WHERE missing = 0 GROUP BY artist ORDER BY count DESC, name ASC"
        ).fetchall()
        langs = conn.execute(
            "SELECT language AS name, COUNT(*) AS count FROM tracks WHERE missing = 0 GROUP BY language ORDER BY count DESC, name ASC"
        ).fetchall()
        custom_cats = [r["name"] for r in conn.execute("SELECT name FROM custom_tags WHERE kind='category' ORDER BY name").fetchall()]
        custom_moods = [r["name"] for r in conn.execute("SELECT name FROM custom_tags WHERE kind='mood' ORDER BY name").fetchall()]
        total_size = conn.execute("SELECT COALESCE(SUM(file_size), 0) FROM tracks WHERE missing = 0").fetchone()[0]
    return {
        "categories": [dict(r) for r in cats],
        "moods": [dict(r) for r in moods],
        "artists": [dict(r) for r in artists],
        "languages": [dict(r) for r in langs],
        "all_categories": custom_cats,
        "all_moods": custom_moods,
        "total_bytes": total_size,
    }


class CustomTagCreate(BaseModel):
    kind: str  # category | mood
    name: str


@app.post("/api/tags")
def create_tag(body: CustomTagCreate) -> dict:
    kind = body.kind.lower().strip()
    name = body.name.strip()
    if kind not in ("category", "mood") or not name:
        raise HTTPException(400, "Invalid kind or name")
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO custom_tags(kind, name) VALUES(?, ?)", (kind, name))
        conn.commit()
    return {"kind": kind, "name": name}


@app.get("/api/queue")
def get_queue() -> dict:
    with get_conn() as conn:
        row = conn.execute("SELECT track_ids, current_index, label FROM space_queue WHERE space_id = ?", (spaces.current(conn),)).fetchone()
        hidden = {r["id"] for r in conn.execute("SELECT id FROM tracks WHERE missing = 1")}
    if not row:
        return {"track_ids": [], "current_index": 0, "label": "All Songs"}
    ids, index = json.loads(row["track_ids"] or "[]"), row["current_index"]
    shown = [i for i in ids if i not in hidden]
    index -= sum(i in hidden for i in ids[:index])
    return {
        "track_ids": shown,
        "current_index": max(0, min(index, len(shown) - 1)),
        "label": row["label"],
    }


class QueueUpdate(BaseModel):
    track_ids: list[int]
    current_index: int = 0
    label: str = "Queue"


@app.put("/api/queue")
def save_queue(body: QueueUpdate) -> dict:
    # Enforce unique IDs while preserving order
    seen = set()
    uniq = []
    for tid in body.track_ids:
        if tid not in seen:
            seen.add(tid)
            uniq.append(tid)
    idx = max(0, min(body.current_index, max(0, len(uniq) - 1)))
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO space_queue(space_id, track_ids, current_index, label, updated_at) VALUES(?, ?, ?, ?, CURRENT_TIMESTAMP)",
            (spaces.current(conn), json.dumps(uniq), idx, body.label),
        )
        conn.commit()
    return {"track_ids": uniq, "current_index": idx, "label": body.label}


@app.get("/api/playlists")
def list_playlists() -> dict:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM playlists WHERE space_id = ? ORDER BY id DESC", (spaces.current(conn),)).fetchall()
    return {
        "playlists": [
            {
                "id": r["id"],
                "name": r["name"],
                "description": r["description"],
                "cover_url": r["cover_url"],
                "ai_prompt": r["ai_prompt"],
                "track_ids": json.loads(r["track_ids"] or "[]"),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    }


class PlaylistCreate(BaseModel):
    name: str
    description: str = ""
    cover_url: str = ""
    ai_prompt: str = ""
    track_ids: list[int] = []


class PlaylistUpdate(BaseModel):
    name: Optional[str] = None
    track_ids: Optional[list[int]] = None


@app.post("/api/playlists")
def create_playlist(body: PlaylistCreate) -> dict:
    body.name = body.name.strip()
    if not body.name:
        raise HTTPException(400, "Playlist name required")
    body.track_ids = list(dict.fromkeys(body.track_ids))
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO playlists(name, description, cover_url, ai_prompt, track_ids, space_id) VALUES(?, ?, ?, ?, ?, ?)",
            (body.name, body.description, body.cover_url, body.ai_prompt, json.dumps(body.track_ids), spaces.current(conn)),
        )
        conn.commit()
        pid = cur.lastrowid
    return {"id": pid, **body.model_dump()}


@app.patch("/api/playlists/{playlist_id}")
def update_playlist(playlist_id: int, body: PlaylistUpdate) -> dict:
    with get_conn() as conn:
        row = conn.execute("SELECT name, track_ids FROM playlists WHERE id=? AND space_id=?", (playlist_id, spaces.current(conn))).fetchone()
        if not row:
            raise HTTPException(404, "Playlist not found")
        name = (body.name if body.name is not None else row["name"]).strip()
        if not name:
            raise HTTPException(400, "Playlist name required")
        ids = json.loads(row["track_ids"] or "[]") if body.track_ids is None else list(dict.fromkeys(body.track_ids))
        conn.execute("UPDATE playlists SET name=?, track_ids=? WHERE id=?", (name, json.dumps(ids), playlist_id))
        conn.commit()
    return {"id": playlist_id, "name": name, "track_ids": ids}


@app.delete("/api/playlists/{playlist_id}")
def delete_playlist(playlist_id: int) -> dict:
    with get_conn() as conn:
        conn.execute("DELETE FROM playlists WHERE id=? AND space_id=?", (playlist_id, spaces.current(conn)))
        conn.commit()
    return {"deleted": playlist_id}


@app.get("/api/covers/track/{filename}")
def serve_track_cover(filename: str):
    safe = Path(filename).name
    p = COVERS_DIR / safe
    if not p.exists():
        raise HTTPException(404, "Cover not found")
    kind = {".png": "image/png", ".webp": "image/webp"}.get(p.suffix.lower(), "image/jpeg")
    return FileResponse(str(p), media_type=kind, headers={"Cache-Control": "public, max-age=31536000"})


@app.get("/api/covers/scene/{filename}")
def serve_scene_cover(filename: str):
    safe = Path(filename).name
    p = SCENES_DIR / safe
    if not p.exists():
        raise HTTPException(404, "Scene cover not found")
    return FileResponse(str(p), media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/covers/generated/{filename}")
def serve_generated_cover(filename: str):
    safe = Path(filename).name
    p = GEN_COVERS_DIR / safe
    if not p.exists():
        raise HTTPException(404, "Generated cover not found")
    return FileResponse(str(p), media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/stream/{track_id}")
def stream_track(track_id: int, request: Request, v: int = 0):
    with get_conn() as conn:
        r = conn.execute("SELECT filename, audio_version FROM tracks WHERE id=?", (track_id,)).fetchone()
    if not r:
        raise HTTPException(404, "Track not found")
    if v != r["audio_version"]:
        raise HTTPException(410, "This song was changed. Refresh the song list.")
    path = SONGS_DIR / r["filename"]
    if not path.exists():
        raise HTTPException(404, "MP3 file missing on disk")

    kind = songfiles.TYPES.get(path.suffix.lower(), "audio/mpeg")
    file_size = path.stat().st_size
    range_header = request.headers.get("range")
    chunk_size = 256 * 1024

    def iter_file(start: int, end: int):
        with open(path, "rb") as f:
            f.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                data = f.read(min(chunk_size, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    if range_header:
        m = re.match(r"bytes=(\d*)-(\d*)", range_header)
        if m:
            start = int(m.group(1)) if m.group(1) else 0
            end = int(m.group(2)) if m.group(2) else file_size - 1
            end = min(end, file_size - 1)
            if start >= file_size:
                return Response(status_code=416, headers={"Content-Range": f"bytes */{file_size}"})
            headers = {
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(end - start + 1),
            }
            return StreamingResponse(iter_file(start, end), status_code=206, media_type=kind, headers=headers)

    headers = {"Accept-Ranges": "bytes", "Content-Length": str(file_size)}
    return StreamingResponse(iter_file(0, file_size - 1), status_code=200, media_type=kind, headers=headers)


def pick_scene_cover(prompt: str) -> tuple[str, str, str]:
    p = prompt.lower()
    if any(k in p for k in ("devotional", "temple", "god", "bhakti", "rama", "shiva", "morning", "spiritual", "peace")):
        return "devotional", "/api/covers/scene/devotional.jpg", "Serene morning devotionals & evergreen classics"
    if any(k in p for k in ("gym", "workout", "mass", "energy", "run", "power", "heavy", "beast", "bgm")):
        return "gym", "/api/covers/scene/gym.jpg", "High-energy beats & punchy mass tracks"
    if any(k in p for k in ("night", "chill", "rain", "sleep", "slow", "relax", "sad", "calm", "late")):
        return "chill", "/api/covers/scene/chill.jpg", "Calm late-night melodies & smooth vibes"
    return "journey", "/api/covers/scene/journey.jpg", "Scenic road-trip flow from mellow starts to breezy melodies"


def keyword_filter_tracks(prompt: str, tracks: list[dict], limit: int = 20) -> list[int]:
    p = prompt.lower()
    scored = []
    for t in tracks:
        score = 0
        blob = f"{t['title']} {t['artist']} {t['music_director']} {t['singer']} {t['movie']} {t['category']} {t['mood']} {t['language']}".lower()
        for tok in re.findall(r"[a-z0-9]+", p):
            if len(tok) >= 3 and tok not in {"play", "song", "songs", "some", "give", "make", "mix", "list", "for", "with", "the", "and"}:
                if tok in blob:
                    score += 3
        if any(k in p for k in ("journey", "drive", "travel", "road")) and t["mood"] in ("Journey", "Drive"):
            score += 4
        if any(k in p for k in ("gym", "workout", "mass", "heavy")) and (t["mood"] == "Gym" or t["category"] in ("Mass", "BGM")):
            score += 4
        if any(k in p for k in ("party", "dance", "beat")) and (t["mood"] == "Party" or t["category"] == "Beat"):
            score += 4
        if any(k in p for k in ("night", "chill", "rain", "calm", "slow")) and (t["mood"] == "Late Night" or t["category"] in ("Classic", "Melody")):
            score += 4
        if any(k in p for k in ("morning", "devotional", "temple", "bhakti", "god", "rama")) and (t["category"] == "Devotional" or t["mood"] == "Morning"):
            score += 4
        if any(k in p for k in ("classic", "old", "retro")) and t["category"] == "Classic":
            score += 4
        if any(k in p for k in ("melody", "love", "romantic")) and t["category"] == "Melody":
            score += 3
        if score > 0:
            scored.append((score, random.random(), t["id"]))
    if not scored:
        ids = [t["id"] for t in tracks]
        random.shuffle(ids)
        return ids[:limit]
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [x[2] for x in scored[:limit]]


class AIPlaylistRequest(BaseModel):
    prompt: str
    limit: int = 18
    model: str = ""
    scope: spaces.Scope = "all"
    generate_cover: bool = True


@app.post("/api/ai/playlist")
async def ai_playlist(body: AIPlaylistRequest) -> dict:
    prompt = body.prompt.strip()
    if not prompt:
        raise HTTPException(400, "Prompt required")

    with get_conn() as conn:
        tracks = [*map(shown(conn), spaces.songs(conn, body.scope))]

    valid_ids = {t["id"] for t in tracks}
    scene_key, cover_url, fallback_note = pick_scene_cover(prompt)
    selected_ids: list[int] = []
    engine = "keyword-fallback"
    title = scene_key.title() + " Mix"
    note = fallback_note

    # Try local Ollama first
    model_name = body.model.strip() or OLLAMA_MODEL
    # Pre-filter top 45 candidate tracks via fast SQLite scoring so Ollama stays small & fast
    candidate_ids = keyword_filter_tracks(prompt, tracks, limit=45)
    t_map = {t["id"]: t for t in tracks}
    candidates = [t_map[i] for i in candidate_ids if i in t_map]
    compact_catalog = "\n".join(
        f"{t['id']}|{t['title']}|{t['artist']}|{t['category']}|{t['mood']}"
        for t in candidates
    )
    target_n = min(max(body.limit, 5), 25)
    sys_prompt = (
        f"You are Dhwani AI DJ. From the {len(candidates)} candidate songs below, pick the best {target_n} distinct IDs matching the user's request, "
        "ordered smoothly. Return ONLY valid JSON: "
        '{"title":"short creative mix title","note":"1 short sentence intro","ids":[id1,id2,...]}.'
    )
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(
                f"{OLLAMA_URL}/api/generate",
                json={
                    "model": model_name,
                    "prompt": f"{sys_prompt}\n\nRequest: {prompt}\n\nCandidates (id|title|artist|category|mood):\n{compact_catalog}",
                    "stream": False,
                    "format": "json",
                    "options": {"temperature": 0.3, "num_ctx": 2048, "num_predict": 220},
                },
            )
        if resp.status_code == 200:
            raw = resp.json().get("response", "{}")
            parsed = json.loads(raw)
            cand_ids = [int(i) for i in parsed.get("ids", []) if isinstance(i, (int, str)) and str(i).isdigit() and int(i) in valid_ids]
            seen = set()
            selected_ids = [i for i in cand_ids if not (i in seen or seen.add(i))]
            if selected_ids:
                title = str(parsed.get("title") or title)[:60]
                note = str(parsed.get("note") or note)[:180]
                engine = f"ollama:{model_name}"
    except Exception:
        pass

    if not selected_ids:
        selected_ids = keyword_filter_tracks(prompt, tracks, limit=body.limit)

    return {
        "title": title,
        "note": note,
        "prompt": prompt,
        "scene": scene_key,
        "cover_url": cover_url,
        "engine": engine,
        "track_ids": selected_ids,
        "count": len(selected_ids),
    }


@app.get("/api/ollama/models")
async def ollama_models() -> dict:
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            r = await client.get(f"{OLLAMA_URL}/api/tags")
        if r.status_code == 200:
            models = [m["name"] for m in r.json().get("models", [])]
            return {"online": True, "models": models}
    except Exception:
        pass
    return {"online": False, "models": []}


# --- Voice/text request -> local library search ---------------------------------


def tidy_request(text: str) -> str:
    """Single spaces and at most 300 characters: a very long text, or one full of spaces, would take seconds to search."""
    return " ".join(text[:3000].split())[:300]


RequestText = Annotated[str, AfterValidator(tidy_request)]


class RAGQueryRequest(BaseModel):
    query: RequestText
    limit: int = 20
    scope: spaces.Scope = "all"  # "space": only the songs of the space that asks


@app.post("/api/rag/query")
def rag_query(body: RAGQueryRequest) -> dict:
    """Find local songs for a spoken or typed request."""
    q = body.query.strip()
    if not q:
        raise HTTPException(400, "Query required")
    limit = max(1, min(body.limit, 50))
    with get_conn() as conn:
        as_track = shown(conn)
    answer = find_songs(q, limit, body.scope, as_track)
    answer["elsewhere"] = 0
    if body.scope == "space" and not answer["count"]:
        answer["elsewhere"] = find_songs(q, limit, "all", as_track)["count"]
        if answer["elsewhere"]:
            answer["suggestions"] = []  # they have what was asked for, so don't guess another name
    return answer


def find_songs(q: str, limit: int, scope: spaces.Scope, as_track: Callable[[Any], dict[str, Any]]) -> dict[str, Any]:
    names = voice_resolver.Library.load(scope)
    library = [as_track(r) for r in names.tracks]
    found = library_search.search_library(q, library, limit)
    suggestions: list[str] = []
    extras = missing = ""
    # A loose spelling match may be a different name, so check it by sound as well
    match = library_search.match_entity(found["parsed"]["text"], library)
    loose = max(match.values(), default=0.0) < voice_resolver.WORD_MATCH
    if voice_resolver.FILM_RE.search(q) or loose or not found["tracks"] or found["entity_missing"]:
        # Not spelled like anything here: try what it sounds like
        read = voice_resolver.interpret(q, names)
        missing = read["missing"]
        if missing:
            found = {**found, "tracks": []}  # never play a different film
        suggestions = read["suggestions"]
        if suggestions:
            found = {**found, "tracks": []}  # unsure: ask, as voice does
        extras = read["extras"]
        if not missing and not suggestions and read["corrected"].lower() != q.lower():
            found = library_search.search_library(read["corrected"], library, limit)

    parsed = found["parsed"]
    hits = found["tracks"]
    parts = [parsed["text"], *parsed["vibes"], *parsed["languages"], parsed["year_label"]]
    label = " ".join(p for p in parts if p).title().replace("0S", "0s")
    label = re.sub(r"^Play\s+|\s+Songs$", "", label)  # "Play Devara Songs Mix" -> "Devara Mix"
    label = re.sub(r"\b([B-DF-HJ-NP-TV-Z])\1+\b", lambda m: m[0].upper(), label, flags=re.IGNORECASE)  # "Rrr" -> "RRR"
    note = ""
    if hits and found["relaxed"]:
        note = f"No exact {' and '.join(found['relaxed'])} match, so here is everything for {parsed['text']}."
    elif hits and found["padded"]:
        note = f"Closest matches first, then more from {parsed['text']}."
    elif hits and found["older"]:
        note = f"No songs are dated {label}, so here are your classics."
    elif missing:
        note = f"{missing} isn't in your library."
    elif not hits:
        note = f"Nothing in your library matches {label or q}."
    return {
        "intent": parsed,
        "query": q,
        "title": f"{label} Mix" if label else "Local Mix",
        "note": note,
        "tracks": hits,
        "track_ids": [t["id"] for t in hits],
        "count": len(hits),
        "suggestions": suggestions if not hits else [],
        "extras": extras,
        "missing": missing,
        "heard": parsed["text"],
        "engine": "local",
    }


# --- Local offline voice (faster-whisper) ---------------------------------
@app.get("/api/voice/status")
def voice_status() -> dict:
    return voice_engine.status()


@app.post("/api/voice/transcribe")
async def voice_transcribe(
    audio: UploadFile = File(...),
    language: str = Form(""),
    model: str = Form(""),
    wake_only: bool = Form(False),
    scope: spaces.Scope = Form("all"),
) -> dict:
    data = await audio.read(12 * 1024 * 1024 + 1)
    if not data:
        raise HTTPException(400, "Empty audio chunk")
    if len(data) > 12 * 1024 * 1024:
        raise HTTPException(413, "Audio chunk too large")
    suffix = Path(audio.filename or "voice.webm").suffix.lower()
    try:
        return await run_in_threadpool(
            voice_engine.transcribe_first,
            data,
            suffix=suffix,
            language=language,
            model_name=model,
            wake_only=wake_only,
            scope=scope,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"Local transcription failed: {exc}") from exc


class VoiceResolveRequest(BaseModel):
    text: RequestText
    scope: spaces.Scope = "all"


@app.post("/api/voice/resolve")
def voice_resolve(body: VoiceResolveRequest) -> dict:
    """Match heard text against the names in the local library."""
    return voice_resolver.resolve_transcript(body.text, body.scope)


class VoiceLearnRequest(BaseModel):
    heard: RequestText
    meant: RequestText


@app.post("/api/voice/learn")
def voice_learn(body: VoiceLearnRequest) -> dict:
    """Remember a confirmed "Did you mean...?" answer."""
    try:
        return {"heard": body.heard, "meant": voice_resolver.learn(body.heard, body.meant)}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/voice/learned")
def voice_learned() -> dict:
    with get_conn() as conn:
        rows = conn.execute("SELECT heard, meant FROM voice_learned ORDER BY created_at DESC").fetchall()
    return {"learned": [dict(r) for r in rows]}


@app.delete("/api/voice/learned")
def forget_voice_learned(heard: str) -> dict:
    with get_conn() as conn:
        count = conn.execute("DELETE FROM voice_learned WHERE heard_key = ?", (sound_key(heard),)).rowcount
    return {"forgotten": count}


# --- Add songs from YouTube links (laptop, or devices on the home network) ------


def is_home_address(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host == "localhost"
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_loopback or ip.is_link_local or any(ip in net for net in HOME_NETWORKS if net.version == ip.version)


HOME_NETWORKS = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")]


def home_only(request: Request) -> None:
    """Adding songs writes to this laptop's disk: allow the laptop and its Wi-Fi, never the internet.

    The Host and Origin checks stop a website open on a home device from doing it behind your back.
    """
    client = request.client.host if request.client else ""
    origin = request.headers.get("origin")
    same_site = origin is None or origin.partition("://")[2] == request.headers.get("host")
    if not (is_home_address(client) and is_home_address(request.url.hostname or "") and same_site):
        raise HTTPException(403, "This only works on your home Wi-Fi, using the laptop's own address.")


app.include_router(remote.router, dependencies=[Depends(home_only)])
app.include_router(spaces.router)


@app.post("/api/spaces", dependencies=[Depends(home_only)])
def create_space(body: spaces.SpaceCreate) -> dict:
    return spaces.create(body)


@app.patch("/api/spaces/{space}", dependencies=[Depends(home_only)])
def change_space(space: int, body: spaces.SpaceUpdate) -> dict:
    return spaces.change(space, body)


@app.delete("/api/spaces/{space}", dependencies=[Depends(home_only)])
def delete_space(space: int) -> dict:
    return spaces.remove(space)


_scanning = threading.Lock()


@app.post("/api/reindex", dependencies=[Depends(home_only)])
def reindex() -> dict:
    """Look through the songs folder for new, moved and removed songs. New ones go to the space that asks."""
    with get_conn() as conn:
        space = spaces.current(conn)
    if not _scanning.acquire(blocking=False):
        raise HTTPException(409, "A scan is already running")
    try:
        return index_library(space)
    finally:
        _scanning.release()


MOST_SONG_BYTES = 1024 * 1024 * 1024
_placing = threading.Lock()


def _place_song(staged: Path, name: str) -> str:
    """Move an uploaded file into the songs folder. Returns its name there, which is another one if a different song has it."""
    with _placing:
        path, size = SONGS_DIR / name, staged.stat().st_size
        for n in range(2, 1000):
            if not path.exists():
                staged.replace(path)
                return path.name
            if path.stat().st_size == size and filecmp.cmp(path, staged, shallow=False):
                return path.name  # the same song again
            path = SONGS_DIR / f"{Path(name).stem} ({n}){Path(name).suffix}"
    raise HTTPException(409, "There are too many songs with this name")


@app.post("/api/songs", dependencies=[Depends(home_only)])
async def upload_song(request: Request, name: Annotated[str, Query(max_length=500)], find_same: bool = False,
                      video: Annotated[Optional[str], Query(pattern=r"^[A-Za-z0-9_-]{11}$")] = None) -> dict:
    """Save one song file, sent as the request's body, in the songs folder. A scan then adds it to the library.

    With `find_same`, a recording that the library has is not kept twice: the space gets the one that is there.
    The sound of a YouTube `video` that the phone downloaded goes through the same steps as a link, without downloading it again."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", re.split(r"[/\\]", name)[-1]).strip(" .")
    stem = Path(name).stem.strip(" .")[:150]
    suffix = next((known for known in songfiles.TYPES if known == Path(name).suffix.lower()), None)
    if not stem or not suffix:
        raise HTTPException(415, "Only MP3, FLAC, M4A, OGG, Opus and WAV files work")
    with get_conn() as conn:
        space = spaces.for_songs(conn)
    staged = SONGS_DIR / ".incoming" / f"upload-{secrets.token_hex(8)}{suffix}"
    size = 0
    try:
        staged.parent.mkdir(parents=True, exist_ok=True)
        with staged.open("wb") as file:
            async for part in request.stream():
                size += len(part)
                if size > MOST_SONG_BYTES:
                    raise HTTPException(413, "This file is larger than 1 GB")
                await run_in_threadpool(file.write, part)
        song = await run_in_threadpool(songfiles.read, staged)
        if song is None:
            raise HTTPException(422, "This file is damaged or not a song")
        if find_same:
            same = await run_in_threadpool(samesong.by_sound, staged, song.duration)
            if same:
                return {"name": "", "same": _give_song(same, space)}
        if video:
            await run_in_threadpool(importer.take_file, video, staged, space)
            importer.start_worker()
            return {"name": "", "video": video}
        placed = await run_in_threadpool(_place_song, staged, stem + suffix)
        with get_conn() as conn:
            conn.execute("INSERT OR IGNORE INTO upload_spaces(filename, space_id) SELECT ?, id FROM spaces WHERE id = ?", (placed, space))
        return {"name": placed}
    except OSError as exc:
        print(f"[upload] {name}: {exc}", flush=True)
        raise HTTPException(507, "The song could not be saved. Is the disk full, or the music folder read-only?")
    finally:
        staged.unlink(missing_ok=True)


def _give_song(track_id: int, space: int) -> Optional[dict]:
    with get_conn() as conn:
        give(conn, space, [track_id])
        row = conn.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone()
        return row_to_track(row) if row else None  # without likes: the space may be locked


class SongFile(BaseModel):
    """A song on a phone: what its file is, the video it came from, or the name that the laptop gave it when it was sent."""
    size: int = 0
    sha256: str = Field("", pattern=r"^([0-9a-fA-F]{64})?$")
    name: str = Field("", max_length=500)
    video: str = Field("", pattern=r"^([A-Za-z0-9_-]{11})?$")


@app.post("/api/songs/find", dependencies=[Depends(home_only)])
def find_song(body: SongFile) -> dict:
    """The song of the library with this file, or null. It joins the space that asks. `problem`: its video could not be added."""
    problem = ""
    with get_conn() as conn:
        space = spaces.for_songs(conn)
        if body.name:
            row = conn.execute("SELECT id FROM tracks WHERE filename = ? AND missing = 0", (body.name,)).fetchone()
            found = row["id"] if row else None
        else:
            have = importer.existing_track(conn, body.video) if body.video else None
            found = have["id"] if have else samesong.by_file(conn, body.size, body.sha256) if body.sha256 else None
            if body.video and not found:
                row = conn.execute("SELECT status, error FROM imports WHERE video_id = ?", (body.video,)).fetchone()
                problem = "" if row and row["status"] != "failed" else row["error"] if row else "It is not on the laptop's list"
    return {"track": _give_song(found, space) if found else None, "problem": problem}


DELETED_DIR = SONGS_DIR / ".deleted"


def set_aside(path: Path) -> Optional[Path]:
    """Move a song to the .deleted folder. Returns where it went, or None if the file was already gone."""
    if not path.exists():
        return None
    DELETED_DIR.mkdir(parents=True, exist_ok=True)
    target = DELETED_DIR / path.name
    for n in range(2, 1000):
        if not target.exists():
            break
        target = DELETED_DIR / f"{path.stem} ({n}){path.suffix}"
    for attempt in range(10):
        try:
            path.rename(target)
            return target
        except PermissionError:  # Windows keeps a file locked while it is being streamed
            if attempt == 9:
                raise HTTPException(409, "This song is in use. Stop it on your other devices and try again.")
            time.sleep(0.3)
    return None


@app.delete("/api/tracks/{track_id}", dependencies=[Depends(home_only)])
def delete_track(track_id: int) -> dict:
    """Take a song out of the library. The MP3 is kept in the .deleted folder."""
    with get_conn() as conn:
        r = conn.execute("SELECT filename FROM tracks WHERE id=?", (track_id,)).fetchone()
    if not r:
        raise HTTPException(404, "Track not found")
    path = SONGS_DIR / r["filename"]
    moved = set_aside(path)
    try:
        with get_conn() as conn:
            spaces.forget_song(conn, track_id)
            conn.execute("DELETE FROM tracks WHERE id=?", (track_id,))  # its play history goes with it
            conn.commit()
    except Exception:
        if moved:
            moved.rename(path)
        raise
    set_aside(songlyrics.ORIGINALS_DIR / r["filename"])
    return {"deleted": track_id}


@app.get("/api/fetch", dependencies=[Depends(home_only)])
def fetch_progress() -> dict:
    details, lyrics = review.fetch_progress(), songlyrics.missing_progress()
    return {**details, "missing": lyrics["missing"], "lyrics": lyrics["waiting"] + songlyrics.left(), "found": lyrics["found"], "failed": lyrics["failed"],
            "running": details["fetching"] or lyrics["waiting"] > 0}


@app.post("/api/fetch", dependencies=[Depends(home_only)])
def fetch_missing() -> dict:
    """Fill in empty details, then look for lyrics of the songs that have none, in the background. Nothing is replaced.

    If an earlier fetch was stopped, only the songs it had not checked yet are looked up."""
    more = review.fetch_progress()["details"] + songlyrics.left() > 0
    review.ask_missing(more)
    review.start(check=False)  # first: each song's lyrics wait for its details, which may tell its real title
    if songlyrics.ask_missing(more):
        importer.start_worker()
    return fetch_progress()


@app.post("/api/fetch/stop", dependencies=[Depends(home_only)])
def fetch_stop() -> dict:
    review.stop()
    songlyrics.stop_missing()
    joint.stop()
    return fetch_progress()


@app.get("/api/lyrics/{track_id}")
def track_lyrics(track_id: int) -> dict:
    found = songlyrics.get(track_id)
    if not found:
        raise HTTPException(404, "No lyrics for this song")
    return found


@app.post("/api/lyrics/{track_id}", dependencies=[Depends(home_only)])
def get_lyrics(track_id: int) -> dict:
    """Look for the lyrics of one song that has none, in the background."""
    asked = songlyrics.ask_one(track_id)
    if asked is None:
        raise HTTPException(409, "This song already has lyrics")
    importer.start_worker()
    return {"status": "queued" if asked else "working"}


class LyricsEdit(BaseModel):
    lines: list[tuple[Annotated[float, Field(ge=0, le=36000)], Annotated[str, Field(max_length=300)]]] = Field(max_length=1000)


@app.put("/api/lyrics/{track_id}", dependencies=[Depends(home_only)])
def edit_lyrics(track_id: int, body: LyricsEdit) -> dict:
    """Correct lyrics that were written from the singing."""
    lines = [(at, text.strip()) for at, text in body.lines if text.strip()]
    if not songlyrics.edit(track_id, lines):
        raise HTTPException(404, "Only lyrics written by Dhwani can be corrected")
    importer.start_worker()  # the words of the new lines need times
    return get_track(track_id)


@app.post("/api/tracks/{track_id}/undo-trim", dependencies=[Depends(home_only)])
def undo_trim(track_id: int) -> dict:
    """Bring back the MP3 as it was downloaded."""
    try:
        if not songlyrics.undo_trim(track_id):
            raise HTTPException(404, "There is no uncut version of this song")
    except songlyrics.SongInUse as exc:
        raise HTTPException(409, str(exc)) from exc
    importer.start_worker()  # its words need times that fit the uncut song
    return get_track(track_id)


class ImportPreview(BaseModel):
    url: str


class ImportOne(BaseModel):
    url: str
    details: dict[str, str] = {}
    lyrics: bool = True  # False: only the song and its details


class ImportCsv(BaseModel):
    csv: str = Field(max_length=1_000_000)
    lyrics: bool = True  # False: only the songs and their details


@app.post("/api/tracks/{track_id}/compare", dependencies=[Depends(home_only)])
def compare_track(track_id: int) -> dict:
    """What YouTube and Apple say about one song. Changes nothing."""
    with get_conn() as conn:
        track = conn.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone()
    if not track:
        raise HTTPException(404, "Track not found")
    try:
        return review.compare(track)
    except catalogue.CatalogueUnavailable as exc:
        raise HTTPException(503, "Apple's catalogue is busy or can't be reached. Try again in a minute") from exc


@app.get("/api/reviews", dependencies=[Depends(home_only)])
def review_progress() -> dict:
    return review.progress()


class ReviewStart(BaseModel):
    again: bool = False


@app.post("/api/reviews/start", dependencies=[Depends(home_only)])
def review_start(body: ReviewStart) -> dict:
    review.start(body.again)
    return review.progress()


@app.post("/api/reviews/stop", dependencies=[Depends(home_only)])
def review_stop() -> dict:
    review.stop()
    return review.progress()


class ReviewKeep(BaseModel):
    ids: list[int] = Field(max_length=1000)


@app.post("/api/reviews/keep", dependencies=[Depends(home_only)])
def review_keep(body: ReviewKeep) -> dict:
    """Leave several songs as they are."""
    review.close(*body.ids)
    return review.progress()


@app.post("/api/reviews/{track_id}", dependencies=[Depends(home_only)])
def review_answer(track_id: int, body: TrackTagsUpdate) -> dict:
    """Save what the user picked; with nothing picked the song stays as it is."""
    changed = update_track_tags(track_id, body) if body.model_fields_set else get_track(track_id)
    review.close(track_id)
    if body.title and songlyrics.look_under_new_title(track_id):
        importer.start_worker()
    return changed


@app.get("/api/imports", dependencies=[Depends(home_only)])
def import_progress() -> dict:
    return importer.progress()


@app.get("/api/imports/search", dependencies=[Depends(home_only)])
def import_search(q: Annotated[str, Query(min_length=1, max_length=200)]) -> dict:
    try:
        with get_conn() as conn:
            space = spaces.current(conn)
        return {"results": importer.search(q.strip() or "songs", space)}
    except importer.ImportProblem as exc:
        raise HTTPException(502, str(exc)) from exc


@app.post("/api/imports/preview", dependencies=[Depends(home_only)])
def import_preview(body: ImportPreview) -> dict:
    try:
        with get_conn() as conn:
            space = spaces.current(conn)
        return importer.preview(body.url, space)
    except importer.ImportProblem as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/imports", dependencies=[Depends(home_only)])
def import_one(body: ImportOne) -> dict:
    vid = importer.video_id(body.url)
    if not vid:
        raise HTTPException(400, "That is not a link to a single YouTube video")
    with get_conn() as conn:
        space = spaces.for_songs(conn)
    result = importer.enqueue(vid, body.details, reviewed=bool(body.details), lyrics=body.lyrics, space=space)
    if result == "duplicate":
        raise HTTPException(409, "That song is already in your library")
    importer.start_worker()
    return {"status": result}


# JSON rather than a file form: browsers block other websites from sending JSON here.
@app.post("/api/imports/csv", dependencies=[Depends(home_only)])
def import_csv(body: ImportCsv) -> dict:
    try:
        with get_conn() as conn:
            space = spaces.current(conn)
        return importer.enqueue_csv(body.csv, body.lyrics, space)
    except importer.ImportProblem as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/imports/retry", dependencies=[Depends(home_only)])
def import_retry() -> dict:
    return {"retrying": importer.retry_failed()}


@app.delete("/api/imports/{status}", dependencies=[Depends(home_only)])
def import_clear(status: str) -> dict:
    if status not in ("waiting", "finished"):
        raise HTTPException(404, "Not found")
    return {"removed": importer.clear(status)}


@app.get("/dhwani-ca.crt")
def ca_certificate():
    """Public root certificate that phones/tablets install to trust the HTTPS address."""
    path = CERTS_DIR / "rootCA.pem"
    if not path.is_file():
        raise HTTPException(404, "Certificate not found")
    return FileResponse(str(path), media_type="application/x-x509-ca-cert", filename="dhwani-ca.crt")


@app.get("/api/update", dependencies=[Depends(home_only)])
def update_status() -> dict:
    return updates.status()


@app.get("/api/phone", dependencies=[Depends(home_only)])
def phone_addresses() -> dict:
    return {"addresses": phone.addresses()}


@app.get("/api/app", dependencies=[Depends(home_only)])
def android_app() -> dict:
    """Which Dhwani for Android this computer has. It always comes with the same release, so it has the same version."""
    return {"version": updates.VERSION if phone.APK.is_file() else None}


@app.get("/dhwani.apk", dependencies=[Depends(home_only)])
def android_file():
    if not phone.APK.is_file():
        raise HTTPException(404, "This Dhwani comes without the Android app")
    return FileResponse(str(phone.APK), media_type="application/vnd.android.package-archive", filename=f"Dhwani-{updates.VERSION}.apk")


@app.get("/phone", dependencies=[Depends(home_only)])
def phone_page():
    """The steps for a phone or tablet, opened there with the QR code."""
    found = phone.addresses()
    if not found:
        raise HTTPException(404, "Phones are not set up yet. Run Dhwani's setup again and answer yes to the phone question.")
    return HTMLResponse(phone.page(found["app"]))


# Serve built React PWA (SPA fallback)
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
    icons_dir = FRONTEND_DIST / "icons"
    if icons_dir.exists():
        app.mount("/icons", StaticFiles(directory=str(icons_dir)), name="icons")

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404, "Not found")
        root = FRONTEND_DIST.resolve()
        try:
            candidate = (root / full_path).resolve()
            servable = candidate.is_relative_to(root) and candidate.is_file()
        except (OSError, ValueError):
            servable = False
        return FileResponse(str(candidate if servable else root / "index.html"))
