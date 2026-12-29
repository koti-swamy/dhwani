import assert from "node:assert/strict";
import test from "node:test";
import { dropDeleted, findPlayable, missingSpace } from "../src/lib/offline.ts";

test("skips to the nearest saved song in either direction, wrapping round", () => {
  const ids = [10, 20, 30, 40];
  assert.equal(findPlayable(ids, 1, 1, new Set([20])), 1);
  assert.equal(findPlayable(ids, 1, 1, new Set([10, 40])), 3);
  assert.equal(findPlayable(ids, 1, -1, new Set([10, 40])), 0);
  assert.equal(findPlayable(ids, 2, 1, new Set([20])), 1);
  assert.equal(findPlayable(ids, 0, -1, new Set([30])), 2);
});

test("says so when nothing is saved", () => {
  assert.equal(findPlayable([1, 2], 0, 1, new Set()), -1);
  assert.equal(findPlayable([], 0, 1, new Set([1])), -1);
});

test("space check compares the missing songs with what is free", () => {
  const MB = 1024 * 1024;
  const songs = [{ file_size: 300 * MB }, { file_size: 300 * MB }];
  assert.equal(missingSpace(songs, 0, 1000), 0);
  assert.equal(missingSpace(songs, 500, 1000), 200 * MB);
  assert.equal(missingSpace(songs, 0, 0), 0); // unknown quota: try
});

test("saved copies of deleted songs are dropped, but never because the library looks empty", async () => {
  let saved = ["/api/stream/1", "/api/stream/2"];
  const cache = {
    keys: async () => saved.map((p) => ({ url: `https://laptop${p}` })),
    delete: async (req: { url: string }) => void (saved = saved.filter((p) => !req.url.endsWith(p))),
  };
  Object.assign(globalThis, { window: { caches: true }, caches: { open: async () => cache } });
  assert.equal(await dropDeleted([]), 0);
  assert.equal(await dropDeleted([{ stream_url: "/api/stream/2" }] as any), 1);
  assert.deepEqual(saved, ["/api/stream/2"]);
});
