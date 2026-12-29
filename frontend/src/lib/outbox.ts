import type { Track } from "../types";
import { patchSavedTracks, sendJson } from "./api.ts";
import { deviceName, randomId } from "./device.ts";

/** A like or play, kept on this device until the laptop has it. */
export interface OutboxEvent {
  id: string;
  kind: "like" | "play";
  track_id: number;
  liked?: boolean;
  /** Milliseconds since 1970 */
  at: number;
  device: string;
}

export type TrackCounts = Pick<Track, "id" | "liked" | "plays" | "last_played_at">;

const KEY = "dhwani_outbox";
const BATCH = 500;
let sending: Promise<TrackCounts[]> | null = null;

export function pendingEvents(): OutboxEvent[] {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(saved) ? saved : [];
  } catch {
    return [];
  }
}

const store = (events: OutboxEvent[]) => localStorage.setItem(KEY, JSON.stringify(events));

export function recordEvent(kind: "like" | "play", track_id: number, liked?: boolean): OutboxEvent {
  const event: OutboxEvent = { id: randomId(), kind, track_id, at: Date.now(), device: deviceName() };
  if (kind === "like") event.liked = Boolean(liked);
  // Only the last like of a song matters
  store([...pendingEvents().filter((e) => kind !== "like" || e.kind !== "like" || e.track_id !== track_id), event]);
  return event;
}

/** The library as it will look once the laptop has these events. */
export function applyEvents(tracks: Track[], events: OutboxEvent[]): Track[] {
  if (!events.length) return tracks;
  const byTrack = new Map<number, OutboxEvent[]>();
  for (const e of events) byTrack.set(e.track_id, [...(byTrack.get(e.track_id) ?? []), e]);
  return tracks.map((t) => {
    const mine = byTrack.get(t.id);
    if (!mine) return t;
    const next = { ...t };
    for (const e of mine) {
      if (e.kind === "like") next.liked = Boolean(e.liked);
      else {
        const at = new Date(e.at).toISOString().slice(0, 19).replace("T", " "); // same format as the laptop's
        next.plays += 1;
        if (!next.last_played_at || next.last_played_at < at) next.last_played_at = at;
      }
    }
    return next;
  });
}

/** Send everything waiting. Resending is safe: the laptop remembers event ids. Throws if it can't be reached. */
export function flushOutbox(): Promise<TrackCounts[]> {
  sending ??= (async () => {
    const changed = new Map<number, TrackCounts>();
    for (let batch = pendingEvents().slice(0, BATCH); batch.length; batch = pendingEvents().slice(0, BATCH)) {
      const res: { tracks: TrackCounts[] } = await sendJson("/api/sync", "POST", { events: batch }, 10000);
      const sent = new Set(batch.map((e) => e.id));
      store(pendingEvents().filter((e) => !sent.has(e.id)));
      for (const t of res.tracks) changed.set(t.id, t);
    }
    const tracks = [...changed.values()];
    if (tracks.length) await patchSavedTracks(tracks);
    return tracks;
  })().finally(() => {
    sending = null;
  });
  return sending;
}
