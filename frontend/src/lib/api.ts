export const LIBRARY_CACHE_NAME = "dhwani-library-v1";

/**
 * GET JSON from the laptop and remember the answer, so the library still opens
 * when the laptop is off. A dead address can hang for a long time, so give up early.
 */
export async function fetchLibraryJson(url: string, timeoutMs = 5000): Promise<{ data: any; fromCache: boolean }> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const resp = await fetch(url, { signal: controller.signal, cache: "no-store" });
    if (!resp.ok) throw new Error(`${url}: HTTP ${resp.status}`);
    const copy = resp.clone();
    const data = await resp.json();
    if ("caches" in window) {
      try {
        await (await caches.open(LIBRARY_CACHE_NAME)).put(url, copy);
      } catch {
        // storage full or blocked: online use is unaffected
      }
    }
    return { data, fromCache: false };
  } catch (err) {
    if ("caches" in window) {
      const saved = await (await caches.open(LIBRARY_CACHE_NAME)).match(url);
      if (saved) return { data: await saved.json(), fromCache: true };
    }
    throw err;
  } finally {
    window.clearTimeout(timer);
  }
}

/** Keep the saved library in step with changes the laptop has confirmed, without fetching it all again. */
export async function patchSavedTracks(changes: { id: number }[]): Promise<void> {
  if (!("caches" in window)) return;
  try {
    const cache = await caches.open(LIBRARY_CACHE_NAME);
    const data = await (await cache.match("/api/tracks"))?.json();
    if (!data?.tracks) return;
    const byId = new Map(changes.map((c) => [c.id, c]));
    data.tracks = data.tracks.map((t: { id: number }) => ({ ...t, ...byId.get(t.id) }));
    await cache.put("/api/tracks", new Response(JSON.stringify(data), { headers: { "Content-Type": "application/json" } }));
  } catch {
    // the next full load corrects it
  }
}

/** Send JSON and fail loudly on an error status. */
export async function sendJson(url: string, method: string, body?: unknown, timeoutMs?: number): Promise<any> {
  const resp = await fetch(url, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: timeoutMs ? AbortSignal.timeout(timeoutMs) : undefined,
  });
  if (!resp.ok) {
    const detail = (await resp.json().catch(() => null))?.detail;
    throw new Error(typeof detail === "string" ? detail : `${url}: HTTP ${resp.status}`);
  }
  return resp.json();
}
