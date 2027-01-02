import type { Track } from "../types";
import { patchSavedTracks, sendJson } from "./api.ts";
import { deviceName, randomId } from "./device.ts";
import { currentSpace } from "./spaces.ts";

/** A like or play, kept on this device until the laptop has it. */
export interface OutboxEvent {
  id: string;
  kind: "like" | "play";
  track_id: number;
  liked?: boolean;
  /** Milliseconds since 1970 */
  at: number;
  device: string;
  /** Whose like or play it is; missing if it is from before there were spaces */
  space?: number;
}

export type TrackCounts = Pick<Track, "id" | "liked" | "plays" | "last_played_at">;

const KEY = "dhwani_outbox";
const BATCH = 500;
let sending: Promise<TrackCounts[]> | null = null;

function allEvents(): OutboxEvent[] {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(saved) ? saved : [];
  } catch {
    return [];
  }
}

/** What waits for the space on screen */
export const pendingEvents = (): OutboxEvent[] => allEvents().filter((e) => (e.space ?? (e.track_id < 0 ? currentSpace() : null)) === currentSpace());

/** Events from before there were spaces belong to the first one. */
export function claimOldEvents(firstSpace: number): void {
  const events = allEvents();
  const old = (e: OutboxEvent) => e.space === undefined && e.track_id > 0;
  if (events.some(old)) store(events.map((e) => (old(e) ? { ...e, space: firstSpace } : e)));
}

/** Songs that only this device has (their ids are below 0) keep their events until the laptop has the song. */
const ready = () => allEvents().filter((e) => e.track_id > 0);
export const anyWaiting = (): boolean => ready().length > 0;

/** Another laptop is connected now: only what belongs to songs of this device stays. */
export const forgetEvents = (): void => store(allEvents().filter((e) => e.track_id < 0).map((e) => ({ ...e, space: undefined })));

/** A song got its id on the laptop, or was removed here (null). `space` is for events from before the laptop was known. */
export function moveEvents(from: number, to: number | null, space: number | null = null): void {
  const events = allEvents();
  if (events.some((e) => e.track_id === from))
    store(events.flatMap((e) => (e.track_id !== from ? [e] : to === null ? [] : [{ ...e, track_id: to, space: e.space ?? space ?? undefined }])));
}

const store = (events: OutboxEvent[]) => localStorage.setItem(KEY, JSON.stringify(events));

export function recordEvent(kind: "like" | "play", track_id: number, liked?: boolean): OutboxEvent {
  const event: OutboxEvent = { id: randomId(), kind, track_id, at: Date.now(), device: deviceName() };
  const space = currentSpace();
  if (space !== null) event.space = space;
  if (kind === "like") event.liked = Boolean(liked);
  // Only the last like of a song matters
  store([...allEvents().filter((e) => kind !== "like" || e.kind !== "like" || e.track_id !== track_id || e.space !== event.space), event]);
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

/** Send everything waiting, also for other spaces. Returns the changed songs of the space on screen.
 * Resending is safe: the laptop remembers event ids. Throws if it can't be reached. */
export function flushOutbox(): Promise<TrackCounts[]> {
  sending ??= (async () => {
    const changed = new Map<number, TrackCounts>();
    for (let all = ready(); all.length; all = ready()) {
      const space = all[0].space ?? null;
      const batch = all.filter((e) => (e.space ?? null) === space).slice(0, BATCH);
      const res: { tracks: TrackCounts[] } = await sendJson("/api/sync", "POST", { events: batch }, 10000, space);
      const sent = new Set(batch.map((e) => e.id));
      store(allEvents().filter((e) => !sent.has(e.id)));
      if (res.tracks.length) await patchSavedTracks(res.tracks, space);
      if (space === currentSpace()) for (const t of res.tracks) changed.set(t.id, t);
    }
    return [...changed.values()];
  })().finally(() => {
    sending = null;
  });
  return sending;
}
