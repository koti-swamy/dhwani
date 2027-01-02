import type { Track } from "../types";
import { LYRICS_CACHE_NAME, removeLyrics, saveLyrics } from "./lyrics.ts";
import { AppStore, appInfo, inApp, refreshInfo } from "./phoneApp.ts";

export const AUDIO_CACHE_NAME = "dhwani-audio-v1";
// Shared with the service worker rule in vite.config.ts, which serves covers offline
const COVER_CACHE_NAME = "dhwani-covers";

/** Songs added on this device while the laptop was away. Only this device has them, so nothing here may remove them */
export const DEVICE_PATH = "/local/stream/";

/** Where songs are saved: by the browser, or in the Android app as its own files */
export const openSongs = async (): Promise<Pick<Cache, "keys" | "match" | "put" | "delete">> =>
  inApp ? (new AppStore("songs") as unknown as Cache) : caches.open(AUDIO_CACHE_NAME);

const songPath = (url: string) => url.split("?")[0];
/** The address a saved copy was stored under, with its version */
const savedUrl = (req: Request) => new URL(req.url).pathname + new URL(req.url).search;

/** True if any version of the song is saved. An older one still plays when the laptop is away. */
export function hasCopy(saved: Set<string>, streamUrl: string): boolean {
  return saved.has(streamUrl) || [...saved].some((url) => songPath(url) === songPath(streamUrl));
}

export async function getCachedUrls(): Promise<Set<string>> {
  if (!("caches" in window)) return new Set();
  try {
    const cache = await openSongs();
    const keys = await cache.keys();
    return new Set(keys.map(savedUrl).filter((p) => p.startsWith("/api/stream/") || p.startsWith(DEVICE_PATH)));
  } catch {
    return new Set();
  }
}

/** `stop` cancels the download early, for example when the laptop has gone. */
export async function cacheTrack(track: Track, stop = new AbortController()): Promise<boolean> {
  if (!("caches" in window)) return false;
  const timer = window.setTimeout(() => stop.abort(), 120000); // a lost connection can hang for minutes
  try {
    const cache = await openSongs();
    const resp = await fetch(track.stream_url, { signal: stop.signal });
    if (!resp.ok) return false;
    await cache.put(track.stream_url, resp);
    for (const old of await cache.keys(track.stream_url, { ignoreSearch: true })) {
      if (savedUrl(old) !== track.stream_url) await cache.delete(old);
    }
    await saveLyrics(track);
    if (track.cover_url) {
      try {
        const cResp = await fetch(track.cover_url, { signal: stop.signal });
        if (cResp.ok) await (await caches.open(COVER_CACHE_NAME)).put(track.cover_url, cResp);
      } catch {
        // ignore cover cache failure
      }
    }
    return true;
  } catch {
    return false;
  } finally {
    window.clearTimeout(timer);
  }
}

export async function removeCachedTrack(track: Track): Promise<void> {
  if (!("caches" in window)) return;
  try {
    const cache = await openSongs();
    await cache.delete(track.stream_url, { ignoreSearch: true });
    await removeLyrics(track.id);
  } catch {
    // ignore
  }
}

/** Drop saved copies of songs that were deleted from the library. `tracks` must come fresh from the laptop. */
export async function dropDeleted(tracks: Track[]): Promise<number> {
  if (!tracks.length || !("caches" in window)) return 0;
  try {
    const cache = await openSongs();
    const keep = new Set(tracks.map((t) => songPath(t.stream_url)));
    const gone = (await cache.keys()).map((req) => ({ req, path: new URL(req.url).pathname })).filter(({ path }) => !keep.has(path) && !path.startsWith(DEVICE_PATH));
    await Promise.all(gone.map(({ req }) => cache.delete(req)));
    return gone.length;
  } catch {
    return 0;
  }
}

/** Fetch saved songs again if their MP3 was changed, and lyrics that are new. Returns how many songs were fetched. */
export async function updateSaved(tracks: Track[]): Promise<number> {
  const saved = await getCachedUrls();
  let fetched = 0;
  for (const track of tracks) {
    if (saved.has(track.stream_url)) await saveLyrics(track);
    else if (hasCopy(saved, track.stream_url) && (await cacheTrack(track))) fetched++;
  }
  return fetched;
}

/** `keepLyrics`: of these songs, which only this device has */
export async function clearAudioCache(keepLyrics: number[] = []): Promise<void> {
  if (!("caches" in window)) return;
  const cache = await openSongs();
  for (const req of await cache.keys()) if (!new URL(req.url).pathname.startsWith(DEVICE_PATH)) await cache.delete(req);
  const lyrics = await caches.open(LYRICS_CACHE_NAME);
  const kept = new Set(keepLyrics.map((id) => `/api/lyrics/${id}`));
  for (const req of (await lyrics.keys?.()) ?? []) if (!kept.has(new URL(req.url).pathname)) await lyrics.delete(req);
}

/** `copy` is the version that will play. Away from the laptop an older saved version is better than silence. */
export async function getPlaybackUrl(track: Track, away = false): Promise<{ url: string; fromCache: boolean; copy: string }> {
  if ("caches" in window) {
    try {
      const cache = await openSongs();
      const [key] = await cache.keys(track.stream_url, { ignoreSearch: away });
      const matched = key && (await cache.match(key));
      if (matched) {
        const blob = await matched.blob();
        return { url: URL.createObjectURL(blob), fromCache: true, copy: savedUrl(key) };
      }
    } catch {
      // fall back to streaming
    }
  }
  return { url: track.stream_url, fromCache: false, copy: track.stream_url };
}

export interface PreparedSong {
  track: Track;
  url: string;
  fromCache: boolean;
  copy: string;
}

/**
 * The whole song in memory, so it can start at once without the network. A phone with its screen off
 * suspends the page if there is silence between two songs. The caller must revoke `url`.
 */
export async function prepareSong(track: Track, away: boolean, signal: AbortSignal): Promise<PreparedSong | null> {
  const found = await getPlaybackUrl(track, away);
  if (found.fromCache) return { track, ...found };
  if (away) return null;
  const stop = new AbortController();
  const abort = () => stop.abort();
  if (signal.aborted) return null;
  signal.addEventListener("abort", abort);
  const timer = setTimeout(abort, 60000); // sleeping Wi-Fi can leave a download hanging
  try {
    const resp = await fetch(track.stream_url, { signal: stop.signal });
    if (!resp.ok) return null;
    return { track, url: URL.createObjectURL(await resp.blob()), fromCache: false, copy: track.stream_url };
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
    signal.removeEventListener("abort", abort);
  }
}

/** Null if the laptop doesn't answer. Any answer counts, even an error page: it means the laptop is there. */
export async function askLaptop(timeoutMs = 4000): Promise<{ lyrics?: number } | null> {
  try {
    const resp = await fetch("/api/health", { cache: "no-store", signal: AbortSignal.timeout(timeoutMs) });
    return (resp.ok && (await resp.json().catch(() => null))) || {};
  } catch {
    return null;
  }
}

/** Ask the browser not to clear saved songs when space runs low. It may refuse. */
export async function protectStorage(): Promise<boolean> {
  if (inApp) return true;
  try {
    return (await navigator.storage?.persist?.()) ?? false;
  } catch {
    return false;
  }
}

export async function isStorageProtected(): Promise<boolean> {
  if (inApp) return true;
  try {
    return (await navigator.storage?.persisted?.()) ?? false;
  } catch {
    return false;
  }
}

/** First playable position from `from`, moving by `step` and wrapping round; -1 if there is none. */
export function findPlayable(ids: number[], from: number, step: 1 | -1, playable: Set<number>): number {
  for (let i = 0; i < ids.length; i++) {
    const at = (((from + step * i) % ids.length) + ids.length) % ids.length;
    if (playable.has(ids[at])) return at;
  }
  return -1;
}

/** Bytes still missing, or 0 if the songs fit. Leaves some room for covers and the browser itself. */
export function missingSpace(songs: { file_size: number }[], usageMB: number, quotaMB: number): number {
  if (!quotaMB) return 0; // the browser won't say
  const needed = songs.reduce((n, s) => n + (s.file_size || 0), 0);
  const free = (quotaMB - usageMB - 100) * 1024 * 1024;
  return Math.max(0, needed - free);
}

export async function estimateStorage(): Promise<{ usageMB: number; quotaMB: number }> {
  if (inApp) {
    await refreshInfo().catch(() => {});
    const MB = 1024 * 1024;
    const { used, free } = appInfo();
    return { usageMB: Math.round((used / MB) * 10) / 10, quotaMB: Math.round((used + free) / MB) };
  }
  if (navigator.storage?.estimate) {
    try {
      const { usage = 0, quota = 0 } = await navigator.storage.estimate();
      return {
        usageMB: Math.round((usage / (1024 * 1024)) * 10) / 10,
        quotaMB: Math.round(quota / (1024 * 1024)),
      };
    } catch {
      // ignore
    }
  }
  return { usageMB: 0, quotaMB: 0 };
}
