// Dhwani as an Android app: the same pages, shown by the app in android/. It answers under /local/, and passes /api/ on to the laptop.
import type { Track } from "../types";

interface Bridge {
  postMessage(text: string): void;
  onmessage: ((event: { data: string }) => void) | null;
}
const bridge = (globalThis.window as unknown as { DhwaniApp?: Bridge } | undefined)?.DhwaniApp;
export const inApp = Boolean(bridge);

export interface AppInfo {
  version: string;
  /** Address of the laptop that the app is connected to, or "" */
  laptop: string;
  /** It is another laptop than before */
  other: boolean;
  /** Bytes */
  used: number;
  free: number;
}
let info: AppInfo = { version: "", laptop: "", other: false, used: 0, free: 0 };
export const appInfo = (): AppInfo => info;
/** The app was never connected to a laptop: everything is on this phone */
export const isAlone = (): boolean => inApp && !info.laptop;

export type FromApp = { do: string; at?: number; url?: string; from?: string; text?: string };
const listeners = new Set<(message: FromApp) => void>();
/** What nobody was there to hear yet, such as a link that opened the app */
let unheard: FromApp[] = [];

export function onAppMessage(listener: (message: FromApp) => void): () => void {
  listeners.add(listener);
  const waiting = unheard;
  unheard = [];
  waiting.forEach(listener);
  return () => void listeners.delete(listener);
}
const say = (what: string, more: object = {}) => bridge?.postMessage(JSON.stringify({ say: what, ...more }));
export const keepScreenOn = (on: boolean) => say("awake", { on });
export const openNetworkSettings = () => say("hotspot");

export async function askApp(path: string, method = "GET", body?: BodyInit, signal?: AbortSignal): Promise<Response> {
  const resp = await fetch(`/local/${path}`, { method, body, signal });
  if (!resp.ok) throw new Error((await resp.json().catch(() => null))?.detail || "The app could not do this");
  return resp;
}

export async function refreshInfo(): Promise<AppInfo> {
  info = await (await askApp("status")).json();
  return info;
}

/** Android's web view has no lock screen controls of its own, so this hands them to the app. */
function controlsForApp(): void {
  const handlers = new Map<string, (details: { action: string; seekTime?: number }) => void>();
  let now = { state: "none", title: "", artist: "", album: "", art: "", duration: 0, at: 0 };
  let timer = 0;
  const change = (part: Partial<typeof now>) => {
    now = { ...now, ...part };
    window.clearTimeout(timer);
    timer = window.setTimeout(() => say("now", now), 50); // several changes come together
  };
  const session = {
    set metadata(m: { title: string; artist: string; album: string; artwork: { src: string }[] } | null) {
      change({ title: m?.title || "", artist: m?.artist || "", album: m?.album || "", art: m?.artwork[0]?.src || "" });
    },
    set playbackState(state: string) {
      change({ state });
    },
    setActionHandler: (action: string, handler: ((details: { action: string }) => void) | null) => void (handler ? handlers.set(action, handler) : handlers.delete(action)),
    setPositionState: (p?: { duration?: number; position?: number }) => change({ duration: p?.duration || 0, at: p?.position || 0 }),
  };
  Object.defineProperty(navigator, "mediaSession", { value: session, configurable: true });
  (window as any).MediaMetadata = class {
    constructor(about: object) {
      Object.assign(this, about);
    }
  };
  const names: Record<string, string> = { play: "play", pause: "pause", next: "nexttrack", previous: "previoustrack", seek: "seekto" };
  onAppMessage((m) => {
    const action = names[m.do];
    if (action) handlers.get(action)?.({ action, seekTime: m.at });
  });
}

/** Before anything else is shown. `forget` clears what belongs to a laptop that another one took the place of. */
export async function startApp(forget: () => Promise<void>): Promise<void> {
  if (!bridge) return;
  controlsForApp();
  bridge.onmessage = ({ data }) => {
    const message: FromApp = JSON.parse(data);
    if (["link", "take"].includes(message.do) && listeners.size < 2) unheard.push(message);
    else listeners.forEach((l) => l(message));
  };
  await refreshInfo().catch(() => {});
  if (info.other) {
    await forget();
    await askApp("forgotten", "POST");
  }
  say("hello");
}

/** The songs saved on this phone, as the app's own files. It is used like the browser's `Cache`, which Android may clear. */
export class AppStore {
  private name: "songs" | "covers";
  constructor(name: "songs" | "covers") {
    this.name = name;
  }
  private path = (address: string) => `saved/${this.name}?u=${encodeURIComponent(address)}`;
  private address = (key: string | { url: string }) => {
    const url = new URL(typeof key === "string" ? key : key.url, location.origin);
    return url.pathname + url.search;
  };

  async keys(key?: string, options?: { ignoreSearch?: boolean }): Promise<Request[]> {
    const all: string[] = await (await askApp(`saved/${this.name}`)).json();
    const wanted = key && this.address(key);
    const same = (a: string) => !wanted || a === wanted || (options?.ignoreSearch && a.split("?")[0] === wanted.split("?")[0]);
    return all.filter(same).map((a) => ({ url: location.origin + a }) as Request);
  }
  async match(key: string | { url: string }): Promise<Response | undefined> {
    const resp = await fetch(`/local/${this.path(this.address(key))}`);
    return resp.ok ? resp : undefined;
  }
  async put(key: string, sound: Response): Promise<void> {
    await askApp(this.path(this.address(key)), "PUT", await sound.blob());
  }
  async delete(key: string | { url: string }, options?: { ignoreSearch?: boolean }): Promise<boolean> {
    const found = options?.ignoreSearch ? await this.keys(this.address(key), options) : [key];
    for (const one of found) await askApp(this.path(this.address(one)), "DELETE");
    return found.length > 0;
  }
}

/** Fetched by the phone itself from YouTube */
export interface Downloaded {
  video: string;
  title: string;
  artist: string;
  album: string;
  seconds: number;
  ending: string;
  file: Blob;
  cover: Blob | null;
}

export const searchYouTube = async (term: string) => (await (await askApp(`search?q=${encodeURIComponent(term)}`)).json()).results;

export async function downloadVideo(video: string, onPercent: (percent: number) => void = () => {}): Promise<Downloaded> {
  const timer = window.setInterval(() => void askApp("progress").then((r) => r.json()).then(onPercent).catch(() => {}), 700);
  try {
    const about = await (await askApp(`download?id=${video}`, "POST")).json();
    const cover = await askApp("downloaded-cover").then((r) => r.blob()).catch(() => null);
    return { ...about, file: await (await askApp("downloaded")).blob(), cover };
  } finally {
    window.clearInterval(timer);
  }
}

const numbers = (version: string) => version.split(".").map(Number);
/** Whether the laptop brings a newer app than this one. */
export function isNewer(theirs: string | null | undefined, ours: string): boolean {
  if (!theirs || !ours) return false;
  const [a, b] = [numbers(theirs), numbers(ours)];
  const at = a.findIndex((n, i) => n !== (b[i] ?? 0));
  return at >= 0 && a[at] > (b[at] ?? 0);
}

/** A song as it is given to another phone, and as it arrives there */
export interface GivenSong {
  name: string;
  size: number;
  type: string;
  cover: boolean;
  video: string;
  duration: number;
  details: Partial<Pick<Track, "title" | "artist" | "singer" | "music_director" | "movie" | "language" | "category" | "mood" | "gain_db">>;
  lyrics?: object | null;
}
export async function listFrom(from: string): Promise<{ from: string; songs: GivenSong[] }> {
  return (await askApp(`take?from=${encodeURIComponent(from)}&path=list.json`)).json();
}
export const takeFrom = async (from: string, what: "song" | "cover", n: number): Promise<Blob> =>
  (await askApp(`take?from=${encodeURIComponent(from)}&path=${what}/${n}`)).blob();
