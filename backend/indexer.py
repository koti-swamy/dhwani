import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

import songfiles
from settings import SONGS_DIR

APP_DIR = Path(os.environ.get("DHWANI_APP_DIR") or Path(__file__).resolve().parent.parent)
COVERS_DIR = SONGS_DIR / "covers"
MANIFEST_PATH = COVERS_DIR / "covers_manifest.json"
# Optional download list that supplies clean titles and cover ids for the local MP3s
YOUTUBE_JSON = Path(os.environ.get("DHWANI_METADATA_JSON") or Path.home() / "Downloads" / "youtube_urls.json")
ARCHIVE_PATH = SONGS_DIR / ".downloaded.txt"
DB_PATH = Path(os.environ.get("DHWANI_DB") or APP_DIR / "dhwani.db")
CERTS_DIR = APP_DIR / "certs"
SCENES_DIR = APP_DIR / "covers" / "scenes"
GEN_COVERS_DIR = APP_DIR / "covers" / "generated"

ALT_YT_IDS = {"-eQEFtrOpNw": "efey7PDqtAQ"}

library_lock = threading.RLock()  # held while song files and their rows are put in place together
MOST_NAMES = 20  # of files that can't be read, to tell the user

DEFAULT_CATEGORIES = ["Classic", "Beat", "Mass", "Melody", "Devotional", "BGM", "Party", "Retro"]
DEFAULT_MOODS = ["Journey", "Gym", "Party", "Drive", "Late Night", "Morning", "Romantic", "Focus"]


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def first_space(conn: sqlite3.Connection) -> int:
    """The space for whatever doesn't say whose it is."""
    return conn.execute("SELECT MIN(id) FROM spaces").fetchone()[0]


def give(conn: sqlite3.Connection, space: int, track_ids: Iterable[int]) -> int:
    """Add songs to a space. Returns how many it did not have."""
    return sum(
        conn.execute(
            """
            INSERT INTO space_tracks(space_id, track_id, added_at)
            SELECT s.id, t.id, CURRENT_TIMESTAMP FROM spaces s, tracks t WHERE s.id = ? AND t.id = ?
            ON CONFLICT(space_id, track_id) DO UPDATE SET in_space = 1, added_at = excluded.added_at WHERE in_space = 0
            """,
            (space, i),
        ).rowcount
        for i in track_ids
    )


def _keep_copy() -> None:
    """A copy of the library as it was before there were spaces."""
    copy = DB_PATH.with_name(f"{DB_PATH.name}.before-spaces")
    if not DB_PATH.is_file() or copy.exists():
        return
    conn = sqlite3.connect(str(DB_PATH))
    try:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'tracks'").fetchone() and conn.execute("PRAGMA user_version").fetchone()[0] < 3:
            unfinished = copy.with_name(f"{copy.name}.part")
            unfinished.unlink(missing_ok=True)
            conn.execute("VACUUM INTO ?", (str(unfinished),))
            unfinished.replace(copy)
    except (sqlite3.Error, OSError) as exc:  # such as a full disk. Nothing old is changed by what follows
        print(f"[library] No copy was made before adding spaces: {exc}", flush=True)
    finally:
        conn.close()


def _add_spaces(conn: sqlite3.Connection) -> None:
    """Everything from before there were spaces belongs to the first one."""
    if first_space(conn) is None:
        conn.execute("INSERT INTO spaces(name) VALUES ('My space')")
    space = first_space(conn)
    conn.execute(
        """
        INSERT OR IGNORE INTO space_tracks(space_id, track_id, added_at, liked, liked_at, plays, last_played_at)
        SELECT ?, id, added_at, liked, liked_at, plays, last_played_at FROM tracks
        """,
        (space,),
    )
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'queue_state'").fetchone():
        conn.execute(
            "INSERT OR IGNORE INTO space_queue(space_id, track_ids, current_index, label) SELECT ?, track_ids, current_index, label FROM queue_state",
            (space,),
        )
    for table in ("playlists", "play_history"):
        conn.execute(f"UPDATE {table} SET space_id = ? WHERE space_id IS NULL", (space,))


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    _keep_copy()
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS tracks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                yt_id TEXT UNIQUE,
                title TEXT NOT NULL,
                filename TEXT UNIQUE NOT NULL,
                artist TEXT NOT NULL DEFAULT 'Unknown Artist',
                singer TEXT NOT NULL DEFAULT '',
                music_director TEXT NOT NULL DEFAULT '',
                cast TEXT NOT NULL DEFAULT '',
                movie TEXT NOT NULL DEFAULT '',
                release_date TEXT NOT NULL DEFAULT '',
                language TEXT NOT NULL DEFAULT 'Telugu',
                category TEXT NOT NULL DEFAULT 'Melody',
                mood TEXT NOT NULL DEFAULT 'Drive',
                tags TEXT NOT NULL DEFAULT '[]',
                duration REAL NOT NULL DEFAULT 0,
                bitrate INTEGER NOT NULL DEFAULT 0,
                file_size INTEGER NOT NULL DEFAULT 0,
                cover_file TEXT NOT NULL DEFAULT '',
                youtube_url TEXT NOT NULL DEFAULT '',
                liked INTEGER NOT NULL DEFAULT 0, -- this, plays, last_played_at and liked_at: before there were spaces
                plays INTEGER NOT NULL DEFAULT 0,
                last_played_at TEXT,
                added_at TEXT,
                liked_at TEXT,
                gain_db REAL, -- volume change that evens this song out; NULL until measured
                lyrics_version INTEGER NOT NULL DEFAULT 0, -- 0: no lyrics to show
                audio_version INTEGER NOT NULL DEFAULT 0, -- goes up when the MP3 is replaced
                trimmed INTEGER NOT NULL DEFAULT 0, -- the uncut MP3 is in the .originals folder
                missing INTEGER NOT NULL DEFAULT 0 -- its file wasn't there at the last scan; not shown until it is back
            );

            CREATE TABLE IF NOT EXISTS playlists (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                cover_url TEXT NOT NULL DEFAULT '',
                ai_prompt TEXT NOT NULL DEFAULT '',
                track_ids TEXT NOT NULL DEFAULT '[]',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            -- One for each person at home. See spaces.py
            CREATE TABLE IF NOT EXISTS spaces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                color TEXT NOT NULL DEFAULT '#78c6a3',
                pin_hash TEXT NOT NULL DEFAULT '', -- '': no PIN
                pin_salt TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            -- Devices that opened a locked space with its PIN
            CREATE TABLE IF NOT EXISTS space_keys (
                key_hash TEXT PRIMARY KEY,
                space_id INTEGER NOT NULL REFERENCES spaces(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            -- What a space knows about a song. It can be liked or played without being one of the space's songs
            CREATE TABLE IF NOT EXISTS space_tracks (
                space_id INTEGER NOT NULL REFERENCES spaces(id) ON DELETE CASCADE,
                track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
                in_space INTEGER NOT NULL DEFAULT 1,
                added_at TEXT,
                liked INTEGER NOT NULL DEFAULT 0,
                liked_at TEXT,
                plays INTEGER NOT NULL DEFAULT 0,
                last_played_at TEXT,
                PRIMARY KEY (space_id, track_id)
            ) WITHOUT ROWID;
            CREATE INDEX IF NOT EXISTS idx_space_tracks_track ON space_tracks(track_id);

            CREATE TABLE IF NOT EXISTS space_queue (
                space_id INTEGER PRIMARY KEY REFERENCES spaces(id) ON DELETE CASCADE,
                track_ids TEXT NOT NULL DEFAULT '[]',
                current_index INTEGER NOT NULL DEFAULT 0,
                label TEXT NOT NULL DEFAULT 'All Songs',
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            -- Who asked for a video that isn't downloaded yet, and who sent a file that isn't scanned yet
            CREATE TABLE IF NOT EXISTS import_spaces (
                video_id TEXT NOT NULL,
                space_id INTEGER NOT NULL REFERENCES spaces(id) ON DELETE CASCADE,
                PRIMARY KEY (video_id, space_id)
            );
            CREATE TABLE IF NOT EXISTS upload_spaces (
                filename TEXT NOT NULL,
                space_id INTEGER NOT NULL REFERENCES spaces(id) ON DELETE CASCADE,
                PRIMARY KEY (filename, space_id)
            );

            -- How songs sound, to notice one that is sent again. Made when needed
            CREATE TABLE IF NOT EXISTS fingerprints (
                track_id INTEGER PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
                file_size INTEGER NOT NULL,
                data BLOB NOT NULL
            );

            CREATE TABLE IF NOT EXISTS custom_tags (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL, -- category | mood
                name TEXT NOT NULL,
                UNIQUE(kind, name)
            );

            CREATE TABLE IF NOT EXISTS play_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                track_id INTEGER NOT NULL,
                device_id TEXT NOT NULL DEFAULT 'laptop',
                played_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (track_id) REFERENCES tracks(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_history_recent ON play_history(played_at DESC);

            -- "Did you mean...?" answers the user confirmed
            CREATE TABLE IF NOT EXISTS voice_learned (
                heard_key TEXT PRIMARY KEY,
                heard TEXT NOT NULL,
                meant TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            -- Likes and plays already received from a device, so sending them again changes nothing
            CREATE TABLE IF NOT EXISTS sync_events (
                id TEXT PRIMARY KEY,
                received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            -- Songs added from YouTube links; kept so a long CSV survives a restart
            CREATE TABLE IF NOT EXISTS imports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                video_id TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL DEFAULT '',
                details TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'waiting'
                    CHECK (status IN ('waiting', 'downloading', 'done', 'failed')),
                error TEXT NOT NULL DEFAULT '',
                track_id INTEGER REFERENCES tracks(id) ON DELETE SET NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                step TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT ''
            );

            -- What YouTube and Apple say about songs in the library: 'open' waits for the user to choose
            CREATE TABLE IF NOT EXISTS reviews (
                track_id INTEGER PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
                state TEXT NOT NULL CHECK (state IN ('open', 'same', 'done')),
                found TEXT NOT NULL DEFAULT '{}',
                checked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            -- Lyrics of songs added from links. Times are in seconds: "lines" fit the MP3 as it is now,
            -- "lines_uncut" fit the uncut one; "cuts" are the parts taken out of it.
            -- "words" says when each word of each line is sung; empty if that is not known
            -- "writer" is 'joint' once joint.py has listened to a song that LRCLIB has no timed lyrics for
            CREATE TABLE IF NOT EXISTS lyrics (
                track_id INTEGER PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
                state TEXT NOT NULL,
                record_id INTEGER,
                raw TEXT NOT NULL DEFAULT '',
                lines TEXT NOT NULL DEFAULT '[]',
                lines_uncut TEXT NOT NULL DEFAULT '[]',
                cuts TEXT NOT NULL DEFAULT '[]',
                words TEXT NOT NULL DEFAULT '',
                words_tries INTEGER NOT NULL DEFAULT 0,
                message TEXT NOT NULL DEFAULT '',
                tries INTEGER NOT NULL DEFAULT 0,
                next_try TEXT,
                writer TEXT NOT NULL DEFAULT '',
                writer_tries INTEGER NOT NULL DEFAULT 0,
                written TEXT NOT NULL DEFAULT '[]',
                asked INTEGER NOT NULL DEFAULT 0, -- by "Fetch details and lyrics": 1 waiting, 2 looked for, 3 could not be checked
                keep_audio INTEGER NOT NULL DEFAULT 0 -- 1: never cut this song to its lyrics
            );
            """
        )
        for cat in DEFAULT_CATEGORIES:
            conn.execute("INSERT OR IGNORE INTO custom_tags(kind, name) VALUES('category', ?)", (cat,))
        for m in DEFAULT_MOODS:
            conn.execute("INSERT OR IGNORE INTO custom_tags(kind, name) VALUES('mood', ?)", (m,))
        # Add new enrichment columns if they don't exist (migration for existing DBs)
        existing_cols = {r["name"] for r in conn.execute("PRAGMA table_info(tracks)").fetchall()}
        for col_def in [
            ("singer", "TEXT NOT NULL DEFAULT ''"),
            ("music_director", "TEXT NOT NULL DEFAULT ''"),
            ("cast", "TEXT NOT NULL DEFAULT ''"),
            ("release_date", "TEXT NOT NULL DEFAULT ''"),
            ("added_at", "TEXT"),
            ("liked_at", "TEXT"),
            ("gain_db", "REAL"),
            ("lyrics_version", "INTEGER NOT NULL DEFAULT 0"),
            ("audio_version", "INTEGER NOT NULL DEFAULT 0"),
            ("trimmed", "INTEGER NOT NULL DEFAULT 0"),
            ("missing", "INTEGER NOT NULL DEFAULT 0"),
            ("fill_details", "INTEGER NOT NULL DEFAULT 0"),  # by "Fetch details and lyrics": see review.py
            ("lyrics_left", "INTEGER NOT NULL DEFAULT 0"),  # 1: "Stop fetching" came before its lyrics were looked for
        ]:
            col_name = col_def[0]
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE tracks ADD COLUMN {col_name} {col_def[1]}")
        lyrics_cols = {r["name"] for r in conn.execute("PRAGMA table_info(lyrics)").fetchall()}
        for col_name, col_type in (
            ("words", "TEXT NOT NULL DEFAULT ''"), ("words_tries", "INTEGER NOT NULL DEFAULT 0"),
            ("writer", "TEXT NOT NULL DEFAULT ''"), ("writer_tries", "INTEGER NOT NULL DEFAULT 0"),
            ("written", "TEXT NOT NULL DEFAULT '[]'"),  # numbers of the lines that LRCLIB doesn't have, written from the singing
            ("asked", "INTEGER NOT NULL DEFAULT 0"), ("keep_audio", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if col_name not in lyrics_cols:
                conn.execute(f"ALTER TABLE lyrics ADD COLUMN {col_name} {col_type}")
        for table in ("playlists", "play_history"):
            if "space_id" not in {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN space_id INTEGER REFERENCES spaces(id) ON DELETE CASCADE")
        # LRCLIB has nothing for these songs: write their lyrics from the singing
        conn.execute("UPDATE lyrics SET next_try = datetime('now') WHERE state = 'none' AND next_try > datetime('now')")
        import_cols = {r["name"] for r in conn.execute("PRAGMA table_info(imports)").fetchall()}
        for col_name in ("step", "note", "checked", "no_lyrics"):
            if col_name not in import_cols:
                conn.execute(f"ALTER TABLE imports ADD COLUMN {col_name} TEXT NOT NULL DEFAULT ''")
        if conn.execute("PRAGMA user_version").fetchone()[0] < 1:
            if "spotify_url" in existing_cols:
                conn.execute("ALTER TABLE tracks DROP COLUMN spotify_url")
            rows = conn.execute("SELECT id, title, movie FROM tracks").fetchall()
            confirmed = {parse_movie(r["title"]) for r in rows}  # e.g. "DC", named in another song's title
            for r in rows:
                movie = r["movie"] if r["movie"] in confirmed else clean_movie(r["title"], r["movie"])
                if movie != r["movie"]:
                    conn.execute("UPDATE tracks SET movie = ? WHERE id = ?", (movie, r["id"]))
            conn.execute("PRAGMA user_version = 1")
        if conn.execute("PRAGMA user_version").fetchone()[0] < 2:
            # Word times made before this version of the app could send them: have devices fetch these lyrics again
            conn.execute("UPDATE tracks SET lyrics_version = lyrics_version + 1 WHERE id IN (SELECT track_id FROM lyrics WHERE words != '')")
            conn.execute("PRAGMA user_version = 2")
        for r in conn.execute("SELECT id, filename FROM tracks WHERE added_at IS NULL").fetchall():
            conn.execute("UPDATE tracks SET added_at = ? WHERE id = ?", (file_date(SONGS_DIR / r["filename"]), r["id"]))
        if conn.execute("PRAGMA user_version").fetchone()[0] < 3:
            _add_spaces(conn)
            conn.execute("PRAGMA user_version = 3")
        conn.commit()


def file_date(path: Path) -> Optional[str]:
    """When the file was last written, in the same UTC format as CURRENT_TIMESTAMP."""
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    except OSError:
        return None


def extract_yt_id(url: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})", url or "")
    yid = m.group(1) if m else ""
    return ALT_YT_IDS.get(yid, yid)


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def parse_movie(title: str) -> str:
    """Film named in a title such as: Boom Boom - From "Dude (Telugu)"."""
    m = re.search(r'From\s+["“]([^"”]+)["”]', title or "", re.IGNORECASE)
    movie = m.group(1) if m else ""
    return re.sub(r"\s*[(\[](?:telugu|tamil|hindi|kannada|malayalam)[)\]]\s*$", "", movie, flags=re.IGNORECASE).strip(" -|")


def clean_movie(title: str, movie: str) -> str:
    """Repair film names that were cut off ("Dude (Telugu") or are a stray letter ("L")."""
    movie = (movie or "").strip()
    broken = len(movie) <= 2 or movie.count("(") != movie.count(")")
    return parse_movie(title) if broken else movie


def guess_artist(title: str, filename: str) -> str:
    blob = f"{title} {filename}".lower()
    blob = re.sub(r"balasubra[hm]+anyam", "spb", blob)  # has "rahman" in it, but is not A.R. Rahman
    known = [
        ("anirudh", "Anirudh Ravichander"),
        ("sanju rathod", "Sanju Rathod"),
        ("devi sri prasad", "Devi Sri Prasad"),
        ("dsp", "Devi Sri Prasad"),
        ("thaman", "Thaman S"),
        ("mani sharma", "Mani Sharma"),
        ("rahman", "A.R. Rahman"),
        ("keeravani", "M.M. Keeravani"),
        ("ilaiyaraaja", "Ilaiyaraaja"),
        ("yuvan", "Yuvan Shankar Raja"),
        ("gopi sunder", "Gopi Sunder"),
        ("vivek sagar", "Vivek Sagar"),
        ("hesam", "Hesham Abdul Wahab"),
        ("mickey", "Mickey J. Meyer"),
        ("santosh narayanan", "Santhosh Narayanan"),
        ("santhosh narayanan", "Santhosh Narayanan"),
        ("shreya ghoshal", "Shreya Ghoshal"),
        ("sid sriram", "Sid Sriram"),
        ("arijit", "Arijit Singh"),
        ("spb", "S.P. Balasubrahmanyam"),
        ("mallikarjun", "Mallikarjun"),
        ("harris jayaraj", "Harris Jayaraj"),
        ("arjun reddy", "Radhan"),
        ("sana", "Santhosh Narayanan"),
        ("jakes bejoy", "Jakes Bejoy"),
    ]
    for key, artist in known:
        # Short names must be whole words: "sana" is also inside "Harivarasanam"
        if re.search(rf"(?<![a-z]){key}(?![a-z])", blob) if len(key) <= 4 else key in blob:
            return artist
    # Check pipe-separated YouTube title segments for movie/composer cues
    return "Various Artists"


def guess_language(title: str, filename: str) -> str:
    blob = f"{title} {filename}".lower()
    if any(k in blob for k in ("marathi", "gulabi sadi", "bangles", "shaky", "sundari")):
        return "Marathi"
    if any(k in blob for k in ("tamil", "leo)", "thug life", "coolie", "vettaiyan", "jailer", "petta", "master", "doctor", "vikram", "brother", "nilavuku")):
        if "telugu" not in blob:
            return "Tamil"
    if any(k in blob for k in ("hindi", "stree 2", "shershaah", "azaad", "loveyapa", "animal", "street dancer", "tum hi ho", "jab tak", "bhool bhulaiyaa", "garmi")):
        return "Hindi"
    if any(k in blob for k in ("ashtakam", "stotram", "stotra", "chalisa", "aigiri nandini", "krishnaya", "achutam", "harivarasanam")):
        return "Sanskrit"
    if any(k in blob for k in ("telugu", "devara", "pushpa", "hanuman", "saripodhaa", "og)", "kalki", "rrr", "jersey", "mirai", "thandel")):
        return "Telugu"
    return "Telugu"


def guess_category_and_mood(title: str, filename: str, language: str) -> tuple[str, str]:
    blob = f"{title} {filename}".lower()
    if any(k in blob for k in ("ashtakam", "stotra", "chalisa", "aigiri nandini", "krishnaya", "harivarasanam", "govind", "rama rama", "hanuman", "shankara", "shivaya", "bhajana", "ayyappa", "anjaney", "achutam", "mukundha", "achyuthananda", "swami", "sada siva", "ramachandraya", "garuda")):
        return "Devotional", "Morning"
    if any(k in blob for k in ("theme", "bgm", "background score", "instrumental", "intro", "drill", "medley", "entry", "reveal", "battle", "wrath", "trance")):
        return "BGM", "Gym"
    if any(k in blob for k in ("badass", "firestorm", "fear song", "pushpa pushpa", "hunter", "raayan", "agressive", "danger", "kokki", "ragile", "roar", "ayudha", "dharma", "simham", "all hail", "guns and roses", "streets of fire", "raaka", "keka", "bum baa", "gabbar")):
        return "Mass", "Gym"
    if any(k in blob for k in ("bangles", "gulabi sadi", "shaky", "sooseki", "garmi", "muqabla", "aaj ki raat", "boom boom", "hook step", "dheema", "dhop", "disco", "remix", "party", "dance", "jalsa", "chiKitu".lower(), "monica", "spark", "jimpak", "kolaveri")):
        return "Beat", "Party"
    if any(k in blob for k in ("chirugali", "humma", "premante", "ye mera jaha", "malliraava", "ennadu", "ninnu chuse", "adhento", "sirivennela", "kanulanu", "em sandeham", "bommanu", "mellaga", "sitamma", "rabbaru", "sundari neeve", "aaskasam", "oosulade", "cheli")):
        return "Classic", "Late Night"
    if any(k in blob for k in ("globetrotter", "journey", "travel", "chuttamalle", "nuvvunte", "neeli megham", "hoyna", "koyila", "raataan", "ninnila", "gaali vaaluga", "baitikochi", "chali gaali", "oka maru", "priya mithunam", "oo", "hilesso")):
        return "Melody", "Journey"
    return "Melody", "Drive"


def build_archive_order() -> list[str]:
    if not ARCHIVE_PATH.exists():
        return []
    ids = []
    for line in ARCHIVE_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and parts[0] == "youtube":
            ids.append(parts[1])
    return ids


def match_mp3_for_entry(entry: dict, mp3_files: list[Path], used: set[str]) -> Optional[Path]:
    title = entry.get("title", "")
    nt = norm(title)
    if not nt:
        return None
    # Exact/substring normalized match (prefer unused)
    best = None
    best_score = 0
    for f in mp3_files:
        if f.name in used:
            continue
        nf = norm(f.stem)
        if nt in nf:
            score = 100 + len(nt)
        else:
            # Word overlap heuristic
            words = [w for w in re.split(r"[^a-z0-9]+", title.lower()) if len(w) >= 3 and w not in {"from", "the", "telugu", "tamil", "hindi", "song", "version", "original", "motion", "picture", "soundtrack"}]
            if not words:
                continue
            hits = sum(1 for w in words if w in nf)
            score = int(80 * hits / len(words)) if hits > 0 else 0
        if score > best_score:
            best_score = score
            best = f
    if best and best_score >= 50:
        return best
    return None


def _match_metadata(files: dict[str, Path]) -> dict[str, dict]:
    """Entries of the optional download list, by the song file each one belongs to."""
    if not YOUTUBE_JSON.exists():
        return {}
    entries, seen = [], set()
    for e in json.loads(YOUTUBE_JSON.read_text(encoding="utf-8")):
        yid = extract_yt_id(e.get("youtube_url", ""))
        if yid and yid not in seen:
            seen.add(yid)
            entries.append({**e, "yt_id": yid})
    names = {path: rel for rel, path in files.items() if path.suffix.lower() == ".mp3"}
    used: set[str] = set()
    matched = {}
    for entry in entries:
        path = match_mp3_for_entry(entry, [p for p in names if p.parent == SONGS_DIR], used)
        if path:
            used.add(path.name)
            matched[names[path]] = entry
    return matched


def _describe(rel: str, path: Path, song: songfiles.Song, entry: dict, covers: dict[str, str]) -> dict:
    """The library's details for a new song: from the download list, then the file's own tags, then its name."""
    title = entry.get("title") or song.title or songfiles.title_from_name(path)
    if not entry and "｜" in title:
        title = title.split("｜")[0].strip()
    album = song.album
    movie = parse_movie(title) or album
    video = re.search(r"\[([\w-]{11})\]$", path.stem)
    yt_id = entry.get("yt_id") or ""
    if not yt_id and video and (COVERS_DIR / f"{video[1]}.jpg").exists():
        yt_id = video[1]  # a song that was added by link, and brought back by hand
    if entry:
        language = guess_language(title, path.name)
    else:
        language = song.language or songfiles.written_language(title, path.name, album) or ("Telugu" if yt_id else "Unknown")
    category, mood = guess_category_and_mood(title, path.name, language)
    cover = covers.get(yt_id, "")
    if not cover and yt_id and (COVERS_DIR / f"{yt_id}.jpg").exists():
        cover = f"{yt_id}.jpg"
    return {
        "yt_id": yt_id, "title": title, "filename": rel, "movie": movie, "language": language, "category": category, "mood": mood,
        "artist": song.composer or song.performer or guess_artist(title, path.name), "singer": song.performer,
        "music_director": song.composer, "release_date": song.date, "tags": json.dumps(list(dict.fromkeys([category, mood, language]))),
        "duration": song.duration, "bitrate": song.bitrate, "file_size": song.size, "added_at": file_date(path),
        "cover_file": cover or songfiles.save_cover(song.cover, COVERS_DIR),
        "youtube_url": entry.get("youtube_url", "") or (f"https://www.youtube.com/watch?v={yt_id}" if yt_id else ""),
    }


def _own_id(rel: str, taken: set[str]) -> str:
    """An id for a song that isn't from a link. It must never look like a video's id, which has 11 characters."""
    n = 0
    while True:
        found = f"local_{hashlib.sha256(f'{rel}|{n}'.encode()).hexdigest()[:20]}"
        if found not in taken:
            return found
        n += 1


def _move_original(old: str, new: str) -> None:
    """Keep the uncut copy of a trimmed song beside it when the song was moved."""
    before, after = SONGS_DIR / ".originals" / old, SONGS_DIR / ".originals" / new
    if before.is_file() and not after.exists():
        after.parent.mkdir(parents=True, exist_ok=True)
        before.rename(after)


def index_library(space: Optional[int] = None) -> dict:
    """Bring the library in line with the songs folder. What the user changed (details, likes, playlists) is never touched.

    New songs go to the space that sent them, or else to `space`, or else to the first one.

    A song whose file is gone is only hidden: it comes back with its likes when the file does."""
    init_db()
    files = songfiles.find(SONGS_DIR)
    result: dict = {"added": 0, "updated": 0, "moved": 0, "removed": 0, "returned": 0, "unreadable": [], "unreadable_count": 0,
                    "matched_metadata": 0, "problem": ""}
    with get_conn() as conn:
        rows = conn.execute("SELECT id, filename, file_size, duration, cover_file, missing FROM tracks").fetchall()
    if not files and rows:
        result["problem"] = f"No songs were found in {SONGS_DIR}, so nothing was changed. Is the drive connected?"
        return {"total": sum(not r["missing"] for r in rows), **result}

    on_disk = {os.path.normcase(rel): rel for rel in files}  # Windows doesn't care about capitals
    known = {os.path.normcase(r["filename"]) for r in rows}
    gone = [r for r in rows if os.path.normcase(r["filename"]) not in on_disk]
    if any(not r["missing"] for r in gone):
        time.sleep(1)  # a song that is being trimmed has no file for a moment
        gone = [r for r in gone if not (SONGS_DIR / r["filename"]).is_file()]
    gone_ids = {r["id"] for r in gone}

    matched = _match_metadata(files)
    result["matched_metadata"] = len(matched)
    covers = {}
    if MANIFEST_PATH.exists():
        covers = {i["yt_id"]: i.get("cover_file", "") for i in json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
                  if i.get("status") == "ok" and i.get("yt_id")}

    changed, moved, new, taken_over = [], [], [], set()
    for r in rows:
        if r["id"] in gone_ids or os.path.normcase(r["filename"]) not in on_disk:
            continue
        path = files[on_disk[os.path.normcase(r["filename"])]]
        try:
            same = path.stat().st_size == r["file_size"] and r["duration"] > 0 and r["cover_file"]
        except OSError:
            continue
        song = None if same else songfiles.read(path)
        if song:
            cover = r["cover_file"] or covers.get(matched.get(r["filename"], {}).get("yt_id", ""), "")
            cover = cover or songfiles.save_cover(song.cover, COVERS_DIR)
            changed.append({"duration": song.duration, "bitrate": song.bitrate, "size": song.size, "cover": cover, "id": r["id"]})
    for key, rel in on_disk.items():
        if key in known:
            continue
        song = songfiles.read(files[rel])
        if song is None:
            result["unreadable_count"] += 1
            result["unreadable"] = [*result["unreadable"], rel][:MOST_NAMES]
            continue
        same_song = [r for r in gone if r["id"] not in taken_over and r["file_size"] == song.size and abs(r["duration"] - song.duration) < 0.1]
        named = [r for r in same_song if Path(r["filename"]).name.lower() == Path(rel).name.lower()]
        before = named[0] if named else same_song[0] if len(same_song) == 1 else None
        if before:
            taken_over.add(before["id"])
            moved.append((before, rel))
        else:
            new.append(_describe(rel, files[rel], song, matched.get(rel, {}), covers))

    with library_lock, get_conn() as conn:
        names = {os.path.normcase(r["filename"]) for r in conn.execute("SELECT filename FROM tracks")}
        taken = {r["yt_id"] for r in conn.execute("SELECT yt_id FROM tracks")}
        conn.executemany(
            """
            UPDATE tracks SET audio_version = audio_version + (file_size > 0 AND file_size != :size),  -- another file: devices fetch it again
                   gain_db = CASE WHEN file_size IN (0, :size) THEN gain_db END,
                   duration = :duration, bitrate = :bitrate, file_size = :size, cover_file = :cover WHERE id = :id
            """, changed)
        for r, rel in moved:
            if os.path.normcase(rel) not in names:
                _move_original(r["filename"], rel)
                result["moved"] += conn.execute("UPDATE tracks SET filename=?, missing=0 WHERE id=?", (rel, r["id"])).rowcount
        for r in gone:
            if r["id"] not in taken_over:
                result["removed"] += conn.execute("UPDATE tracks SET missing=1 WHERE id=? AND missing=0", (r["id"],)).rowcount
        for r in rows:
            if r["missing"] and r["id"] not in gone_ids:
                result["returned"] += conn.execute("UPDATE tracks SET missing=0 WHERE id=?", (r["id"],)).rowcount
                # Listening to it failed while it was away: let that be tried again
                conn.execute("UPDATE lyrics SET words_tries=0, writer_tries=0 WHERE track_id=?", (r["id"],))
        for details in new:
            if os.path.normcase(details["filename"]) in names or not files[details["filename"]].is_file():
                continue  # added by link, or deleted, since the folder was read
            if not details["yt_id"] or details["yt_id"] in taken:
                details["yt_id"] = _own_id(details["filename"], taken)
            taken.add(details["yt_id"])
            added = conn.execute(f"INSERT INTO tracks({', '.join(details)}) VALUES ({', '.join('?' * len(details))})", tuple(details.values()))
            senders = [r["space_id"] for r in conn.execute("SELECT space_id FROM upload_spaces WHERE filename = ?", (details["filename"],))]
            for owner in senders or [space or first_space(conn)]:
                give(conn, owner, [int(added.lastrowid or 0)])
            result["added"] += 1
        result["updated"] = len(changed)

        # Files sent for songs that the library already had
        for r in conn.execute("SELECT u.space_id, t.id FROM upload_spaces u JOIN tracks t ON t.filename = u.filename").fetchall():
            give(conn, r["space_id"], [r["id"]])
        conn.execute("DELETE FROM upload_spaces WHERE filename IN (SELECT filename FROM tracks)")

        conn.commit()
        total = conn.execute("SELECT COUNT(*) FROM tracks WHERE missing = 0").fetchone()[0]
    return {"total": total, **result}


if __name__ == "__main__":
    res = index_library()
    print("INDEX_RESULT:", json.dumps(res))
