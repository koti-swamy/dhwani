/**
 * Where the playing song is, in seconds. Kept outside React state so that the few times a second it
 * moves only redraw what shows it, not the whole screen: a busy phone can break up the music.
 */
let seconds = 0;
let clock: (() => number) | null = null;
const listeners = new Set<() => void>();

export const getPosition = (): number => seconds;

/** The player's own time, which moves on smoothly. For animations; everything else follows getPosition(). */
export const getExactPosition = (): number => clock?.() ?? seconds;

export function setClock(read: (() => number) | null): void {
  clock = read;
}

export function setPosition(value: number): void {
  if (value === seconds) return;
  seconds = value;
  listeners.forEach((listener) => listener());
}

export function onPosition(listener: () => void): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}
