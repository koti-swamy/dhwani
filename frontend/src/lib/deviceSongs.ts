import type { Track } from "../types";
import { forgetEvents, moveEvents } from "./outbox.ts";
import { LIBRARY_CACHE_NAME } from "./api.ts";
import { LYRICS_CACHE_NAME, lyricsUrl, type Lyrics } from "./lyrics.ts";
import { DEVICE_PATH, clearAudioCache, openSongs } from "./offline.ts";
import { AppStore, inApp, isAlone, type GivenSong } from "./phoneApp.ts";
import { currentSpace, leaveSpace, spaceHeaders } from "./spaces.ts";

/** A song file added while the laptop was away. Its sound is among the saved songs, under `DEVICE_PATH`. */
export interface DeviceSong {
  /** Below 0, so that it is never taken for one of the laptop's */
  id: number;
  space: number | null;
  name: string;
  title: string;
  size: number;
  duration: number;
  at: number;
  /** The YouTube video it came from, if this phone downloaded it */
  video?: string;
  /** What is known about it */
  details?: GivenSong["details"];
  cover?: boolean;
  lyrics?: boolean;
  /** The name of the file on the laptop, once it was sent */
  sent?: string;
  /** The laptop has its sound and is adding it, with details and lyrics */
  adding?: boolean;
  problem?: string;
}
export interface WaitingLink {
  video: string;
  space: number | null;
  at: number;
}
/** What happened to something that waited */
export interface Sent {
  title: string;
  /** had: the laptop had it already; list: its link is on the laptop's download list */
  result: "sent" | "had" | "list" | "failed";
  note?: string;
  at: number;
}
interface Waiting {
  songs: DeviceSong[];
  links: WaitingLink[];
  sent: Sent[];
}

const KEY = "dhwani_waiting";
const LATEST = 20;

export function waiting(): Waiting {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || "{}");
    return { songs: saved.songs || [], links: saved.links || [], sent: saved.sent || [] };
  } catch {
    return { songs: [], links: [], sent: [] };
  }
}
const store = (change: (now: Waiting) => Partial<Waiting>) => {
  const now = waiting();
  localStorage.setItem(KEY, JSON.stringify({ ...now, ...change(now) }));
};
const report = (title: string, result: Sent["result"], note?: string) =>
  store(({ sent }) => ({ sent: [{ title, result, ...(note ? { note } : {}), at: Date.now() }, ...sent].slice(0, LATEST) }));
export const clearSent = () => store(() => ({ sent: [] }));

const songUrl = (id: number) => `${DEVICE_PATH}${-id}`;
const coverUrl = (id: number) => `/local/cover/${-id}`;
const TYPES: Record<string, string> = { mp3: "audio/mpeg", flac: "audio/flac", m4a: "audio/mp4", ogg: "audio/ogg", opus: "audio/ogg", wav: "audio/wav" };

/** The id of a single YouTube video, or "". The laptop checks it again. */
export function videoId(text: string): string {
  try {
    const url = new URL(/^https?:\/\//i.test(text.trim()) ? text.trim() : `https://${text.trim()}`);
    const host = url.hostname.replace(/^(www|m|music)\./, "");
    const [first, second] = url.pathname.split("/").filter(Boolean);
    const id = host === "youtu.be" ? first : host !== "youtube.com" ? "" : first === "watch" ? url.searchParams.get("v") : ["shorts", "embed", "live"].includes(first) ? second : "";
    return /^[\w-]{11}$/.test(id || "") ? id! : "";
  } catch {
    return "";
  }
}

/** False if it waits already. */
export function keepLink(video: string): boolean {
  const space = currentSpace();
  if (waiting().links.some((l) => l.video === video && l.space === space)) return false;
  store(({ links }) => ({ links: [...links, { video, space, at: Date.now() }] }));
  return true;
}
export const dropLink = (link: WaitingLink) => store(({ links }) => ({ links: links.filter((l) => l.video !== link.video || l.space !== link.space) }));

/** How long a song is, in seconds; 0 if this device can't tell. */
function lengthOf(file: Blob): Promise<number> {
  if (typeof Audio === "undefined") return Promise.resolve(0);
  return new Promise((resolve) => {
    const audio = new Audio();
    const url = URL.createObjectURL(file);
    const done = (seconds: number) => {
      clearTimeout(timer);
      URL.revokeObjectURL(url);
      resolve(Number.isFinite(seconds) ? seconds : 0);
    };
    const timer = setTimeout(() => done(0), 8000);
    audio.onloadedmetadata = () => done(audio.duration);
    audio.onerror = () => done(0);
    audio.preload = "metadata";
    audio.src = url;
  });
}

export interface About {
  video?: string;
  details?: GivenSong["details"];
  cover?: Blob | null;
  lyrics?: Lyrics | null;
}

/** Keep a song file here. False if it is here already. Throws if there is no room. */
export async function keepSong(file: File, about: About = {}): Promise<boolean> {
  if (!("caches" in window)) throw new Error("Songs can only be kept here when Dhwani is open at its HTTPS address");
  const space = currentSpace();
  const here = (s: DeviceSong) => (about.video && s.video === about.video) || (s.name === file.name && s.size === file.size);
  if (waiting().songs.some((s) => here(s) && s.space === space)) return false;
  const id = Math.min(-Date.now(), ...waiting().songs.map((s) => s.id - 1));
  const type = file.type || TYPES[file.name.split(".").pop()!.toLowerCase()] || "audio/mpeg";
  const cache = await openSongs();
  try {
    await cache.put(songUrl(id), new Response(file, { headers: { "Content-Type": type } }));
  } catch {
    throw new Error("There is not enough free space on this device");
  }
  const title = file.name.replace(/\.[^.]+$/, "").replace(/_/g, " ").trim() || file.name;
  const duration = await lengthOf(file);
  let cover = false;
  if (inApp && about.cover) {
    await new AppStore("covers").put(coverUrl(id), new Response(about.cover)).then(() => (cover = true), () => {});
  }
  if (about.lyrics) {
    const lyrics: Lyrics = { ...about.lyrics, track_id: id, stream_url: songUrl(id), editable: false };
    await (await caches.open(LYRICS_CACHE_NAME)).put(lyricsUrl({ id, lyrics_version: 1 }), new Response(JSON.stringify(lyrics)));
  }
  const song: DeviceSong = {
    id, space, name: file.name, title: about.details?.title || title, size: file.size, duration, at: Date.now(),
    ...(about.video ? { video: about.video } : {}), ...(about.details ? { details: about.details } : {}),
    ...(cover ? { cover } : {}), ...(about.lyrics ? { lyrics: true } : {}),
  };
  store(({ songs }) => ({ songs: [...songs, song] }));
  return true;
}

export async function dropSong(id: number): Promise<void> {
  store(({ songs }) => ({ songs: songs.filter((s) => s.id !== id) }));
  moveEvents(id, null);
  await removeFiles(id);
}
async function removeFiles(id: number): Promise<void> {
  await (await openSongs()).delete(songUrl(id));
  if (inApp) await new AppStore("covers").delete(coverUrl(id));
  await (await caches.open(LYRICS_CACHE_NAME)).delete(`/api/lyrics/${id}`, { ignoreSearch: true });
}

/** Another laptop took the place of the one before: its songs and spaces are not this one's. Songs only this phone has stay. */
export async function forgetLaptop(): Promise<void> {
  await clearAudioCache(waiting().songs.filter((s) => s.lyrics).map((s) => s.id));
  await caches.delete(LIBRARY_CACHE_NAME);
  await caches.delete("dhwani-covers");
  leaveSpace();
  for (const name of ["dhwani_space_pins", "dhwani_scope", "dhwani_keep_all"]) localStorage.removeItem(name);
  forgetEvents();
  store(({ songs, links }) => ({
    songs: songs.map((s) => ({ ...s, space: null, sent: undefined, adding: undefined, problem: undefined })), links: links.map((l) => ({ ...l, space: null })), sent: [],
  }));
}

/** The songs as the rest of the app knows songs. */
export const deviceTracks = (): Track[] =>
  waiting().songs.map((s) => ({
    id: s.id, yt_id: s.video || "", title: s.title, artist: isAlone() ? "On this phone" : "Waits for your laptop", singer: "", music_director: "", cast: "", movie: "", release_date: "",
    language: "Not known yet", category: "Added on this device", mood: "New", tags: [], duration: s.duration, bitrate: 0, file_size: s.size, cover_url: s.cover ? coverUrl(s.id) : "",
    liked: false, plays: 0, last_played_at: null, added_at: new Date(s.at).toISOString().slice(0, 19).replace("T", " "), gain_db: null,
    lyrics_version: s.lyrics ? 1 : 0, trimmed: false, ...Object.fromEntries(Object.entries(s.details || {}).filter(([, v]) => v !== "")), ...(s.space === null ? {} : { space_ids: [s.space] }), stream_url: songUrl(s.id),
  }));

/** The laptop can't take anything now: everything left stays for the next time. */
class Later extends Error {}

/** Undefined `data`: the laptop refused it, and `problem` says why. */
async function ask(url: string, space: number | null, init: { body: BodyInit; type: string; method?: string }, patience: number): Promise<{ status: number; data?: any; problem: string }> {
  let resp: Response;
  try {
    resp = await fetch(url, {
      method: init.method || "POST", body: init.body, headers: { ...spaceHeaders(space), "Content-Type": init.type }, signal: AbortSignal.timeout(patience),
    });
  } catch {
    throw new Later("The laptop can't be reached");
  }
  const data = await resp.json().catch(() => null);
  if (resp.ok) return { status: resp.status, data, problem: "" };
  const problem = typeof data?.detail === "string" ? data.detail : `HTTP ${resp.status}`;
  // Not at home, signed out, or the laptop has a problem of its own, such as a full disk
  if ([401, 403, 408, 429].includes(resp.status) || resp.status >= 500) throw new Later(problem);
  return { status: resp.status, problem };
}
const askJson = (url: string, space: number | null, body: unknown, patience = 30000) =>
  ask(url, space, { body: JSON.stringify(body), type: "application/json" }, patience);

const hex = (bytes: ArrayBuffer) => [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, "0")).join("");

/** The laptop has the song: its id takes the place of the one here. Stopping halfway is safe, this is then done again. */
async function settle(song: DeviceSong, track: { id: number; stream_url: string }, had: boolean, sameFile: boolean): Promise<void> {
  const cache = await openSongs();
  const sound = await cache.match(songUrl(song.id));
  if (sameFile && sound) await cache.put(track.stream_url, sound);
  else {
    // Another copy of the recording: save the laptop's, which its lyrics fit
    const copy = await fetch(track.stream_url, { signal: AbortSignal.timeout(120000) }).catch(() => null);
    if (!copy?.ok) throw new Later("The laptop can't be reached"); // never without a copy here
    await cache.put(track.stream_url, copy);
  }
  moveEvents(song.id, track.id, song.space);
  store(({ songs }) => ({ songs: songs.filter((s) => s.id !== song.id) }));
  report(song.title, had ? "had" : "sent");
  await removeFiles(song.id);
}

export interface Synced {
  /** The ids that songs from here have now */
  ids: Map<number, number>;
  /** Anything changed on the laptop or here */
  changed: boolean;
  /** Why something still waits; empty if nothing does */
  problem: string;
}

let running: Promise<Synced> | null = null;
let pauseUntil = 0;
/** Songs the laptop refused since this page was opened: trying them again now would change nothing */
const refused = new Set<number>();

/** Hand everything that waits to the laptop, one at a time. `playing` is left for the next time: its sound is in use. */
export function sendSongs(playing: number | null, onStep: () => void = () => {}): Promise<Synced> {
  const { songs, links } = waiting();
  if (!running && (Date.now() < pauseUntil || (!links.length && songs.every((s) => s.id === playing || refused.has(s.id)))))
    return Promise.resolve({ ids: new Map(), changed: false, problem: "" });
  running ??= send(playing, onStep).finally(() => {
    running = null;
  });
  return running;
}

async function send(playing: number | null, onStep: () => void): Promise<Synced> {
  const ids = new Map<number, number>();
  const change = (song: DeviceSong, part: Partial<DeviceSong>) =>
    store(({ songs }) => ({ songs: songs.map((s) => (s.id === song.id ? { ...s, ...part } : s)) }));
  let changed = false;
  let problem = "";
  const stepped = () => {
    changed = true;
    onStep();
  };
  try {
    for (const link of waiting().links) {
      const space = link.space ?? currentSpace();
      const url = `https://www.youtube.com/watch?v=${link.video}`;
      const answer = await askJson("/api/imports", space, { url, details: {}, lyrics: true });
      const result = answer.status === 409 || answer.data?.status === "added" ? "had" : answer.data ? "list" : "failed";
      dropLink(link);
      report(url, result, answer.problem && result === "failed" ? answer.problem : undefined);
      stepped();
    }
    let scan = false;
    for (const song of waiting().songs.map((s) => ({ ...s, space: s.space ?? currentSpace() }))) {
      if (song.id === playing || refused.has(song.id)) continue;
      if (song.sent) {
        scan = true;
        continue;
      }
      if (song.adding) {
        const answer = (await askJson("/api/songs/find", song.space, { video: song.video })).data;
        if (answer?.track) {
          await settle(song, answer.track, false, false);
          ids.set(song.id, answer.track.id);
          stepped();
        } else if (answer?.problem) {
          change(song, { adding: undefined, problem: `The laptop could not add it: ${answer.problem}` });
          refused.add(song.id);
          stepped();
        }
        continue;
      }
      const sound = await (await openSongs()).match(songUrl(song.id));
      if (!sound) {
        await dropSong(song.id);
        report(song.title, "failed", "This device cleared its file");
        stepped();
        continue;
      }
      const file = await sound.blob();
      const sha256 = globalThis.crypto?.subtle ? hex(await crypto.subtle.digest("SHA-256", await file.arrayBuffer())) : "";
      const known = (await askJson("/api/songs/find", song.space, { size: file.size, sha256, video: song.video || "" })).data?.track;
      if (known) {
        await settle(song, known, true, known.file_size === file.size);
        ids.set(song.id, known.id);
        stepped();
        continue;
      }
      const answer = await ask(`/api/songs?name=${encodeURIComponent(song.name)}&find_same=true${song.video ? `&video=${song.video}` : ""}`, song.space, { body: file, type: "application/octet-stream" }, 600000);
      if (answer.data?.same) {
        await settle(song, answer.data.same, true, false);
        ids.set(song.id, answer.data.same.id);
      } else if (answer.data?.video) {
        change(song, { adding: true, problem: undefined });
      } else if (answer.data) {
        change(song, { sent: answer.data.name, problem: undefined });
        scan = true;
      } else {
        change(song, { problem: answer.problem });
        refused.add(song.id);
      }
      stepped();
    }
    if (scan) {
      const scanned = await askJson("/api/reindex", currentSpace(), {}, 300000);
      if (!scanned.data) throw new Later(scanned.problem); // another scan is running
      for (const song of waiting().songs.filter((s) => s.sent && s.id !== playing)) {
        const track = (await askJson("/api/songs/find", song.space, { name: song.sent })).data?.track;
        if (track) {
          if (song.details) {
            const { gain_db: _, ...details } = song.details; // from the phone it came from
            await ask(`/api/tracks/${track.id}/tags`, song.space, { body: JSON.stringify(details), type: "application/json", method: "PATCH" }, 30000);
          }
          await settle(song, track, false, true);
          ids.set(song.id, track.id);
        } else {
          change(song, { sent: undefined, problem: "The laptop didn't add it. It is sent again later" });
          refused.add(song.id);
        }
        stepped();
      }
    }
  } catch (err) {
    if (!(err instanceof Later)) console.warn("[Dhwani] sending songs", err);
    problem = err instanceof Error ? err.message : "Something went wrong";
    pauseUntil = Date.now() + 60000;
  }
  const left = waiting();
  return { ids, changed, problem: left.songs.length + left.links.length ? problem : "" };
}

/** Up Next with the new ids. A song that is in it twice now stays only once. */
export function renameQueue(queue: { ids: number[]; index: number }, ids: Map<number, number>): { ids: number[]; index: number } {
  const now = queue.ids.map((id) => ids.get(id) ?? id);
  const current = now[queue.index];
  const once = [...new Set(now)];
  return { ids: once, index: Math.max(0, once.indexOf(current)) };
}
