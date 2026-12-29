import type { Track } from "../types";

type Credits = Pick<Track, "artist" | "singer" | "music_director">;

const NOBODY = new Set(["", "various artists", "unknown artist", "unknown"]);
const named = (name: string) => (NOBODY.has((name || "").trim().toLowerCase()) ? "" : name.trim());

export const singerOf = (t: Credits) => named(t.singer);

/** Older songs have their composer only in `artist`, which can also hold the singer. */
export const composerOf = (t: Credits) => named(t.music_director) || (t.artist === t.singer ? "" : named(t.artist));

/** "Composer · Singer", without repeating a name. */
export function creditsOf(t: Credits): string {
  const singer = singerOf(t);
  return singer && singer !== t.artist && singer !== t.music_director ? `${t.artist} · ${singer}` : t.artist;
}
