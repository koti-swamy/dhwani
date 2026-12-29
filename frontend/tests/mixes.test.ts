import assert from "node:assert/strict";
import test from "node:test";
import { buildMixes } from "../src/lib/mixes.ts";
import { evenFactor } from "../src/lib/volume.ts";

const NOW = Date.parse("2026-06-30T00:00:00Z");
const song = (id: number, x: object = {}) =>
  ({ id, plays: 0, liked: false, last_played_at: null, added_at: "2026-01-01 10:00:00", ...x }) as any;
const ids = (tracks: any[], key: string) => buildMixes(tracks, NOW).find((m) => m.key === key)?.tracks.map((t) => t.id);

test("nothing played and nothing added since the start: no mixes", () => {
  assert.deepEqual(buildMixes([song(1), song(2), song(3), song(4)], NOW), []);
  assert.deepEqual(buildMixes([], NOW), []);
});

test("recent, most played and forgotten", () => {
  const tracks = [
    song(1, { plays: 1, last_played_at: "2026-06-29 10:00:00" }),
    song(2, { plays: 9, last_played_at: "2026-06-28 10:00:00" }),
    song(3, { plays: 5, last_played_at: "2026-03-01 10:00:00" }),
    song(4, { plays: 3, last_played_at: "2026-03-02 10:00:00" }),
    song(5, { plays: 1, liked: true, last_played_at: "2026-03-02 10:00:00" }),
    song(6, { plays: 2, last_played_at: "2026-02-02 10:00:00" }),
  ];
  assert.deepEqual(ids(tracks, "recent"), [1, 2, 4, 5, 3, 6]);
  assert.deepEqual(ids(tracks, "most"), [2, 3, 4, 6]);
  assert.deepEqual(ids(tracks, "forgotten"), [5, 3, 4]);
});

test("new songs leave out the ones the library started with", () => {
  const later = [2, 3, 4].map((d) => song(10 + d, { added_at: `2026-02-0${d} 10:00:00` }));
  assert.deepEqual(ids([song(1), song(2, { added_at: "2026-01-01 23:00:00" }), song(3, { added_at: null }), ...later], "new"), [14, 13, 12]);
});

test("a mix has at most 30 songs", () => {
  const many = Array.from({ length: 50 }, (_, i) => song(i + 1, { plays: 50 - i, last_played_at: "2026-06-01 10:00:00" }));
  assert.equal(ids(many, "most")!.length, 30);
});

test("even volume only turns songs down", () => {
  assert.equal(evenFactor(null), 1);
  assert.equal(evenFactor(3), 1);
  assert.ok(Math.abs(evenFactor(-6) - 0.501) < 0.001);
});
