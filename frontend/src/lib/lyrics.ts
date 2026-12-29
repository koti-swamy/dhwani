import type { Track } from "../types";

export const LYRICS_CACHE_NAME = "dhwani-lyrics-v1";
/** Seconds a line is shown as current before its time */
const SHOWN_EARLY = 0.15;
/** Seconds; the slowest pace assumed when only the start of a line is known */
const SLOWEST_LETTER = 0.16;

export type WordTime = [number, number];

export interface Lyrics {
  track_id: number;
  /** The copy of the song these times belong to */
  stream_url: string;
  lines: [number, string][];
  /** For each line: from when to when each of its words (split at spaces) is sung. Null or missing: not known */
  words?: (WordTime[] | null)[] | null;
  /** Written from the singing by the laptop, so expect mistakes */
  auto?: boolean;
  /** Numbers of the lines that were written from the singing, in lyrics that people wrote */
  written?: number[];
  /** Can be corrected by hand */
  editable?: boolean;
}

export const lyricsUrl = (track: Pick<Track, "id" | "lyrics_version">) => `/api/lyrics/${track.id}?v=${track.lyrics_version}`;

/** Whether songs got new lyrics since `tracks` were loaded. `total` is the laptop's sum of all lyrics versions. */
export const hasNewLyrics = (tracks: Pick<Track, "lyrics_version">[], total?: number): boolean =>
  total !== undefined && total !== tracks.reduce((sum, t) => sum + (t.lyrics_version || 0), 0);

/** Where the lyrics are from, if they are not all written by people */
export function lyricsNote(found: Lyrics | null | undefined): string {
  if (!found?.editable) return "";
  if (found.auto) return "Auto-generated, may have mistakes";
  return found.written?.length ? "Lines in italics are auto-generated, may have mistakes" : "Corrected by you";
}

/** Position of the line being sung, or -1 before the first one. */
export function lineAt(lines: [number, string][], time: number): number {
  let at = -1;
  while (at + 1 < lines.length && lines[at + 1][0] <= time + SHOWN_EARLY) at++;
  return at;
}

export const splitWords = (text: string): string[] => text.split(/\s+/).filter(Boolean);

/** When each word of a line is sung. Without real times, the words share the line's time by their length. */
export function wordTimes(lines: [number, string][], words: Lyrics["words"], line: number): WordTime[] {
  const [at, text] = lines[line];
  const parts = splitWords(text);
  const known = words?.[line];
  if (known && known.length === parts.length) return known;
  const letters = parts.reduce((sum, part) => sum + part.length, 0);
  const next = lines.slice(line + 1).find(([when]) => when > at)?.[0] ?? Infinity;
  // Before a long pause the singing ends well before the next line
  const step = Math.min(next - SHOWN_EARLY - at, letters * SLOWEST_LETTER) / Math.max(1, letters);
  let done = 0;
  return parts.map((part) => {
    const from = at + done * step;
    done += part.length;
    return [from, at + done * step];
  });
}

/** How much of a word has been sung, from 0 to 1 */
export const fillAt = ([from, to]: WordTime, time: number): number =>
  time >= to ? 1 : time <= from ? 0 : (time - from) / (to - from);

/** Lyrics that fit the copy being played: from the laptop, or saved on this device. */
export async function loadLyrics(track: Track, playing: string): Promise<Lyrics | null> {
  const fits = (found: Lyrics | null) => (found?.stream_url === playing ? found : null);
  const saved = async (anyVersion: boolean) => {
    try {
      const cache = await caches.open(LYRICS_CACHE_NAME);
      const hit = await cache.match(lyricsUrl(track), { ignoreSearch: anyVersion });
      return fits(hit ? await hit.json() : null);
    } catch {
      return null;
    }
  };
  const local = await saved(false);
  if (local) return local;
  try {
    const resp = track.lyrics_version ? await fetch(lyricsUrl(track), { signal: AbortSignal.timeout(8000) }) : null;
    const found = resp?.ok ? fits(await resp.json()) : null;
    if (found) return found;
  } catch {
    // away from the laptop
  }
  return saved(true);
}

/** Keep a song's lyrics next to its saved copy. A failure never matters to the song itself. */
export async function saveLyrics(track: Track): Promise<void> {
  if (!track.lyrics_version) return;
  try {
    const cache = await caches.open(LYRICS_CACHE_NAME);
    const url = lyricsUrl(track);
    if (await cache.match(url)) return;
    const resp = await fetch(url, { signal: AbortSignal.timeout(8000) });
    if (!resp.ok) return;
    await cache.put(url, resp);
    for (const old of await cache.keys(url, { ignoreSearch: true })) if (!old.url.endsWith(url)) await cache.delete(old);
  } catch {
    // tried again the next time the library loads
  }
}

export async function removeLyrics(trackId: number): Promise<void> {
  try {
    await (await caches.open(LYRICS_CACHE_NAME)).delete(`/api/lyrics/${trackId}`, { ignoreSearch: true });
  } catch {
    // ignore
  }
}
