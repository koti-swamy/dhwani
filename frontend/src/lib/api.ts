import { inApp } from "./phoneApp.ts";
import { spaceHeaders, spaceUrl } from "./spaces.ts";

export const LIBRARY_CACHE_NAME = "dhwani-library-v1";
/** Answers that are not the same for every space */
/** The Android app also works before it knows a laptop */
const NOTHING_YET: Record<string, object> = {
  "/api/tracks": { tracks: [] },
  "/api/browse": { categories: [], moods: [], artists: [], languages: [], all_categories: [], all_moods: [], total_bytes: 0 },
  "/api/queue": { track_ids: [] },
  "/api/playlists": { playlists: [] },
  "/api/spaces": { spaces: [] },
};
const PERSONAL = ["/api/tracks", "/api/queue", "/api/playlists"];
/** Sent to the window when the laptop won't open the space on screen: it was removed, or it needs its PIN */
export const SPACE_PROBLEM = "dhwani-space-problem";

export class SpaceProblem extends Error {}

/** Null, or why the space can't be used. The page hears about it too. */
function spaceProblem(resp: Response, message = ""): SpaceProblem | null {
  const kind = resp.ok ? null : resp.headers.get("X-Dhwani-Space");
  if (!kind) return null;
  window.dispatchEvent?.(new CustomEvent(SPACE_PROBLEM, { detail: kind }));
  return new SpaceProblem(message || `This space is ${kind}`);
}

/**
 * GET JSON from the laptop and remember the answer, so the library still opens
 * when the laptop is off. A dead address can hang for a long time, so give up early.
 */
export async function fetchLibraryJson(url: string, timeoutMs = 5000): Promise<{ data: any; fromCache: boolean }> {
  const controller = new AbortController();
  const saveAs = PERSONAL.includes(url) ? spaceUrl(url) : url;
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const resp = await fetch(url, { signal: controller.signal, cache: "no-store", headers: spaceHeaders() });
    const problem = spaceProblem(resp);
    if (problem) throw problem;
    if (!resp.ok) throw new Error(`${url}: HTTP ${resp.status}`);
    const copy = resp.clone();
    const data = await resp.json();
    if ("caches" in window) {
      try {
        await (await caches.open(LIBRARY_CACHE_NAME)).put(saveAs, copy);
      } catch {
        // storage full or blocked: online use is unaffected
      }
    }
    return { data, fromCache: false };
  } catch (err) {
    if (!(err instanceof SpaceProblem) && "caches" in window) {
      const saved = await (await caches.open(LIBRARY_CACHE_NAME)).match(saveAs);
      if (saved) return { data: await saved.json(), fromCache: true };
    }
    if (inApp && !(err instanceof SpaceProblem) && NOTHING_YET[url]) return { data: NOTHING_YET[url], fromCache: true };
    throw err;
  } finally {
    window.clearTimeout(timer);
  }
}

/** Keep the saved library in step with changes the laptop has confirmed, without fetching it all again. */
export async function patchSavedTracks(changes: { id: number }[], space?: number | null): Promise<void> {
  const saved = spaceUrl("/api/tracks", space);
  if (!("caches" in window)) return;
  try {
    const cache = await caches.open(LIBRARY_CACHE_NAME);
    const data = await (await cache.match(saved))?.json();
    if (!data?.tracks) return;
    const byId = new Map(changes.map((c) => [c.id, c]));
    data.tracks = data.tracks.map((t: { id: number }) => ({ ...t, ...byId.get(t.id) }));
    await cache.put(saved, new Response(JSON.stringify(data), { headers: { "Content-Type": "application/json" } }));
  } catch {
    // the next full load corrects it
  }
}

/** Send JSON and fail loudly on an error status. `space`: on behalf of another space than the one on screen. */
export async function sendJson(url: string, method: string, body?: unknown, timeoutMs?: number, space?: number | null): Promise<any> {
  const resp = await fetch(url, {
    method,
    headers: { ...spaceHeaders(space), ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: timeoutMs ? AbortSignal.timeout(timeoutMs) : undefined,
  });
  if (!resp.ok) {
    const detail = (await resp.json().catch(() => null))?.detail;
    const message = typeof detail === "string" ? detail : `${url}: HTTP ${resp.status}`;
    throw spaceProblem(resp, message) ?? new Error(message);
  }
  return resp.json();
}
