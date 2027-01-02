import { findPlayable } from "./offline.ts";

export interface QueuePosition {
  ids: number[];
  index: number;
}

/** Move or add a song so it sits at `at(ids, currentIndex)`. The current song never moves. */
function place(q: QueuePosition, id: number, at: (length: number, index: number) => number): QueuePosition {
  const current = q.ids[q.index];
  if (id === current) return q;
  const ids = q.ids.filter((x) => x !== id);
  const index = Math.max(0, ids.indexOf(current));
  ids.splice(at(ids.length, index), 0, id);
  return { ids, index };
}

export const playNext = (q: QueuePosition, id: number) => place(q, id, (length, index) => Math.min(length, index + 1));

export const addToQueue = (q: QueuePosition, id: number) => place(q, id, (length) => length);

/**
 * Where going to position `to` ends up. Past the end a new cycle starts. With `playable`, other songs are skipped.
 * Null if nothing can play.
 */
export function stepQueue(q: QueuePosition, to: number, newCycle: (ids: number[]) => number[], playable?: Set<number>): QueuePosition | null {
  if (!q.ids.length) return null;
  const ids = to >= q.ids.length ? newCycle(q.ids) : q.ids;
  const index = to >= q.ids.length ? 0 : Math.max(0, to);
  if (!playable) return { ids, index };
  const saved = findPlayable(ids, index, to < q.index ? -1 : 1, playable);
  return saved < 0 ? null : { ids, index: saved };
}

/** Removing the current song moves on to the one after it. The last song left stays. */
export function removeFromQueue(q: QueuePosition, id: number): QueuePosition {
  const at = q.ids.indexOf(id);
  if (at < 0 || q.ids.length < 2) return q;
  const ids = q.ids.filter((x) => x !== id);
  const index = at < q.index ? q.index - 1 : q.index;
  return { ids, index: index % ids.length };
}

/** Puts a song in the place of another one. The songs between them move up or down by one. */
export function moveTo(ids: number[], id: number, targetId: number): number[] {
  const to = ids.indexOf(targetId);
  if (to < 0 || id === targetId || !ids.includes(id)) return ids;
  const moved = ids.filter((x) => x !== id);
  moved.splice(to, 0, id);
  return moved;
}

/** The same for the queue: the current song never moves, and nothing lands before it. */
export function moveInQueue(q: QueuePosition, id: number, targetId: number): QueuePosition {
  const current = q.ids[q.index];
  const target = q.ids.indexOf(targetId);
  if (id === current || id === targetId || target < 0 || !q.ids.includes(id)) return q;
  if (target <= q.index) return playNext(q, id);
  const ids = moveTo(q.ids, id, targetId);
  return { ids, index: ids.indexOf(current) };
}
