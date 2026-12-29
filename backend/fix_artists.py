"""Replace "Various Artists" with the real composer or singer where the library already knows it.

  python fix_artists.py           # preview only
  python fix_artists.py --apply   # back up dhwani.db, then save

Uses the track's music director, then its singer. Artists that are already set are never changed.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import re
import sqlite3

from indexer import APP_DIR, DB_PATH, get_conn

PLACEHOLDERS = {"", "various artists", "unknown artist", "unknown", "traditional"}
CANONICAL = {
    "anirudh": "Anirudh Ravichander",
    "thaman": "Thaman S",
    "s.s thaman": "Thaman S",
    "s. thaman": "Thaman S",
    "s.thaman": "Thaman S",
    "a.r.rahman": "A.R. Rahman",
    "a. r. rahman": "A.R. Rahman",
    "a.r. rahman": "A.R. Rahman",
    "dsp": "Devi Sri Prasad",
    "yuvan": "Yuvan Shankar Raja",
    "mickey": "Mickey J. Meyer",
    "mickey j meyer": "Mickey J. Meyer",
    "mickey j. meyer": "Mickey J. Meyer",
    "m.m.keeravani": "M.M. Keeravani",
    "m.m. keeravani": "M.M. Keeravani",
    "m.m. keeravaani": "M.M. Keeravani",
    "keeravani": "M.M. Keeravani",
    "m. m. keeravani": "M.M. Keeravani",
    "m. m. keeravaani": "M.M. Keeravani",
    "m. m. kreem": "M.M. Keeravani",
    "g. v. prakash kumar": "G.V. Prakash Kumar",
    "gowrahari": "Gowra Hari",
    "mani sharmaa": "Mani Sharma",
    "leyon james": "Leon James",
    "hip hop thamizha": "Hiphop Tamizha",
    "saiabhyankkar": "Sai Abhyankkar",
    "vishal chandrasekhar": "Vishal Chandrashekhar",
}


def clean_name(value: str) -> str:
    name = re.sub(r"\s+", " ", (value or "").strip(" -@#."))
    if name.isupper() and " " in name:
        name = name.title()
    name = CANONICAL.get(name.lower(), name)
    # Channel handles, notes like "( Traditional )" and a bare "Rahman" are not reliable names
    unreliable = name.lower() in PLACEHOLDERS | {"rahman", "cnubeats"} or "(" in name or len(name) > 40
    return "" if unreliable else name


def plan() -> list[tuple[int, str, str, str]]:
    changes = []
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM tracks WHERE artist IN ('Various Artists', 'Unknown Artist', '')").fetchall()
    for r in rows:
        for source, name in (
            ("music director", clean_name(r["music_director"])),
            ("singer", clean_name(r["singer"])),
        ):
            if name:
                changes.append((r["id"], r["title"], name, source))
                break
    print(f"{len(rows)} songs have no artist; {len(changes)} can be filled in.")
    return changes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="save the changes (default: preview)")
    args = parser.parse_args()
    changes = plan()
    if not args.apply:
        for _, title, name, source in changes:
            print(ascii(f"{title[:60]} -> {name} ({source})"))
        return
    backup = APP_DIR / "backups" / f"dhwani-{datetime.now():%Y%m%d-%H%M%S}.db"
    backup.parent.mkdir(exist_ok=True)
    src, dst = sqlite3.connect(str(DB_PATH)), sqlite3.connect(str(backup))
    src.backup(dst)
    src.close()
    dst.close()
    with get_conn() as conn:
        conn.executemany("UPDATE tracks SET artist = ? WHERE id = ?", [(name, i) for i, _, name, _ in changes])
    print(f"Saved. Backup: {backup}")


if __name__ == "__main__":
    main()
