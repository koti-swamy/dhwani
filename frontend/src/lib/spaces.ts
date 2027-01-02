import type { Track } from "../types";

/** A person's own songs, likes, playlists and Up Next. The laptop keeps them; this device remembers which one it shows. */
export interface Space {
  id: number;
  name: string;
  color: string;
  /** Opens with a PIN */
  locked: boolean;
  songs: number;
}
export type Scope = "space" | "all";

const ID = "dhwani_space";
const KEY = "dhwani_space_key";
const PINS = "dhwani_space_pins";
const SCOPE = "dhwani_scope";

export const SPACE_COLORS = ["#78c6a3", "#56b4c8", "#85b7eb", "#afa9ec", "#ed93b1", "#f0997b", "#efb04f", "#b5c95a"];

const read = (name: string): string | null => {
  try {
    return localStorage.getItem(name);
  } catch {
    return null; // blocked storage, or a test without one
  }
};

// Read once: another tab may show another space
let current: number | null = Number(read(ID)) || null;
let key = read(KEY) || "";

/** Null until the laptop said which spaces there are */
export const currentSpace = (): number | null => current;
export const spaceChosen = (): boolean => read(ID) !== null;

/** Show this space until the page is closed, without remembering it. */
export function showSpace(id: number): void {
  current = id;
  key = "";
}

/** Remember the space for this device. The page has to be loaded again, so that nothing of the old space is left in it. */
export function chooseSpace(id: number, newKey = ""): void {
  if (id !== current) localStorage.removeItem(SCOPE); // a person starts with their own songs
  localStorage.setItem(ID, String(id));
  if (newKey) localStorage.setItem(KEY, newKey);
  else localStorage.removeItem(KEY);
}

/** After the PIN of the space on screen was changed here */
export function changeKey(newKey: string): void {
  key = newKey;
  if (newKey) localStorage.setItem(KEY, newKey);
  else localStorage.removeItem(KEY);
}

export function leaveSpace(): void {
  localStorage.removeItem(ID);
  localStorage.removeItem(KEY);
}

/** Tells the laptop whose likes, playlists and Up Next are meant. */
export function spaceHeaders(space: number | null = current): Record<string, string> {
  if (space === null) return {};
  return { "X-Dhwani-Space": String(space), ...(space === current && key ? { "X-Dhwani-Space-Key": key } : {}) };
}

/** Where a saved answer that differs between spaces is kept. */
export const spaceUrl = (url: string, space: number | null = current): string => (space === null ? url : `${url}?space=${space}`);

/** Whether a song is one of the space's. True for a library saved before there were spaces. */
export const inSpace = (track: Pick<Track, "space_ids">, space: number | null = current): boolean =>
  space === null || !track.space_ids || track.space_ids.includes(space);

export const savedScope = (): Scope => (read(SCOPE) === "all" ? "all" : "space");
export const saveScope = (scope: Scope): void => localStorage.setItem(SCOPE, scope);

/** "Amma", "Amma, Nanna and Ravi" */
export function spaceNames(spaces: Pick<Space, "name">[]): string {
  const names = spaces.map((s) => s.name);
  const last = names.pop();
  return names.length ? `${names.join(", ")} and ${last}` : last || "";
}

export interface Group {
  name: string;
  count: number;
}

/** The groups on the Realms page, biggest first. */
export function countGroups(tracks: Track[], field: "category" | "mood" | "artist" | "language"): Group[] {
  const counts = new Map<string, number>();
  for (const t of tracks) counts.set(t[field], (counts.get(t[field]) || 0) + 1);
  return [...counts].map(([name, count]) => ({ name, count })).sort((a, b) => b.count - a.count || a.name.localeCompare(b.name));
}

// --- Opening a locked space while the laptop is off -----------------------------
// Its key is kept here, encrypted with the PIN: only the right PIN gives it back.

const toText = (bytes: Uint8Array) => btoa(String.fromCharCode(...bytes));
const toBytes = (text: string) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));

async function pinKey(pin: string, salt: Uint8Array): Promise<CryptoKey> {
  const raw = await crypto.subtle.importKey("raw", new TextEncoder().encode(pin), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", hash: "SHA-256", salt: salt as BufferSource, iterations: 300_000 }, raw, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]
  );
}

const savedPins = (): Record<string, { salt: string; iv: string; data: string }> => {
  try {
    return JSON.parse(read(PINS) || "{}") || {};
  } catch {
    return {};
  }
};

export async function rememberPin(space: number, pin: string, spaceKey: string): Promise<void> {
  const pins = savedPins();
  delete pins[space];
  if (pin && spaceKey && globalThis.crypto?.subtle) {
    const salt = crypto.getRandomValues(new Uint8Array(16));
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const data = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, await pinKey(pin, salt), new TextEncoder().encode(spaceKey));
    pins[space] = { salt: toText(salt), iv: toText(iv), data: toText(new Uint8Array(data)) };
  }
  localStorage.setItem(PINS, JSON.stringify(pins));
}

/** The key of a space for its PIN, without the laptop. Null if the PIN is wrong, undefined if it was never opened here. */
export async function keyForPin(space: number, pin: string): Promise<string | null | undefined> {
  const saved = savedPins()[space];
  if (!saved || !globalThis.crypto?.subtle) return undefined;
  try {
    const opened = await crypto.subtle.decrypt({ name: "AES-GCM", iv: toBytes(saved.iv) }, await pinKey(pin, toBytes(saved.salt)), toBytes(saved.data));
    return new TextDecoder().decode(opened);
  } catch {
    return null;
  }
}
