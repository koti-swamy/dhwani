"""Optional one-time Ollama auto-tagger to refine Artist, Category, and Mood in SQLite."""
import json
import sys
import httpx
from indexer import get_conn, init_db

OLLAMA_URL = "http://127.0.0.1:11434"
MODEL = sys.argv[1] if len(sys.argv) > 1 else "llama3.2:3b"
BATCH_SIZE = 20

VALID_CATEGORIES = ["Classic", "Beat", "Mass", "Melody", "Devotional", "BGM", "Party", "Retro"]
VALID_MOODS = ["Journey", "Gym", "Party", "Drive", "Late Night", "Morning", "Romantic", "Focus"]


def main() -> None:
    init_db()
    with get_conn() as conn:
        rows = conn.execute("SELECT id, title, movie, artist, language, category, mood FROM tracks ORDER BY id").fetchall()
    print(f"Auto-tagging {len(rows)} tracks via Ollama ({MODEL})...")

    updated = 0
    for i in range(0, len(rows), BATCH_SIZE):
        batch = rows[i : i + BATCH_SIZE]
        listing = "\n".join(f"{r['id']}|{r['title']}|movie={r['movie']}|artist={r['artist']}|lang={r['language']}" for r in batch)
        prompt = (
            f"Classify each song with artist/composer (keep if known), category (one of {VALID_CATEGORIES}), "
            f"and mood (one of {VALID_MOODS}). Return STRICT JSON: "
            '{"items":[{"id":1,"artist":"...","category":"...","mood":"..."}]}.\n\n'
            f"Songs:\n{listing}"
        )
        try:
            resp = httpx.post(
                f"{OLLAMA_URL}/api/generate",
                json={"model": MODEL, "prompt": prompt, "stream": False, "format": "json", "options": {"temperature": 0.1}},
                timeout=90.0,
            )
            data = json.loads(resp.json().get("response", "{}"))
            items = data.get("items", [])
            with get_conn() as conn:
                for it in items:
                    tid = int(it.get("id", -1))
                    cat = it.get("category", "")
                    mood = it.get("mood", "")
                    artist = str(it.get("artist", "")).strip()
                    if cat not in VALID_CATEGORIES:
                        cat = None
                    if mood not in VALID_MOODS:
                        mood = None
                    r = conn.execute("SELECT artist, category, mood, language FROM tracks WHERE id=?", (tid,)).fetchone()
                    if not r:
                        continue
                    new_artist = artist if artist and artist.lower() != "unknown" else r["artist"]
                    new_cat = cat or r["category"]
                    new_mood = mood or r["mood"]
                    tags = json.dumps(list(dict.fromkeys([new_cat, new_mood, r["language"]])))
                    conn.execute(
                        "UPDATE tracks SET artist=?, category=?, mood=?, tags=? WHERE id=?",
                        (new_artist, new_cat, new_mood, tags, tid),
                    )
                    updated += 1
                conn.commit()
            print(f"Batch {i // BATCH_SIZE + 1}/{(len(rows) + BATCH_SIZE - 1) // BATCH_SIZE} OK (updated={updated})")
        except Exception as exc:
            print(f"Batch {i // BATCH_SIZE + 1} skipped: {exc}")
    print(f"DONE auto-tagging: {updated}/{len(rows)} tracks updated.")


if __name__ == "__main__":
    main()
