import assert from "node:assert/strict";
import test from "node:test";
import { fillAt, hasNewLyrics, lineAt, loadLyrics, lyricsNote, wordTimes } from "../src/lib/lyrics.ts";
import { cacheTrack, dropDeleted, getCachedUrls, getPlaybackUrl, hasCopy, removeCachedTrack, updateSaved } from "../src/lib/offline.ts";

const HOST = "https://laptop";
const stores = new Map<string, Map<string, Response>>();
const path = (r: any) => (typeof r === "string" ? r : r.url).replace(HOST, "");
function open(name: string) {
  if (!stores.has(name)) stores.set(name, new Map());
  const store = stores.get(name)!;
  const find = (r: any, o?: any) => [...store.keys()].filter((k) => (o?.ignoreSearch ? k.split("?")[0] === path(r).split("?")[0] : k === path(r)));
  return {
    keys: async (r?: any, o?: any) => (r ? find(r, o) : [...store.keys()]).map((k) => ({ url: HOST + k })),
    match: async (r: any, o?: any) => store.get(find(r, o)[0])?.clone(),
    put: async (r: any, resp: Response) => void store.set(path(r), resp),
    delete: async (r: any, o?: any) => find(r, o).map((k) => store.delete(k)).length > 0,
  };
}
let online = true;
let answers: Record<string, () => Response> = {};
Object.assign(globalThis, {
  window: { caches: true, setTimeout, clearTimeout },
  caches: { open: async (n: string) => open(n) },
  fetch: async (url: string) => {
    if (!online) throw new TypeError("offline");
    return answers[url]?.() ?? new Response("", { status: 410 });
  },
});
const song = (stream_url: string, lyrics_version: number) => ({ id: 5, stream_url, lyrics_version }) as any;
const lyrics = (stream_url: string, text: string) => () => Response.json({ track_id: 5, stream_url, lines: [[1, text]] });

test("finds the line being sung", () => {
  const lines: [number, string][] = [[10, "a"], [12, "b"], [20, "c"]];
  assert.deepEqual([0, 9.9, 11, 12, 19, 99].map((t) => lineAt(lines, t)), [-1, 0, 0, 1, 1, 2]);
  assert.equal(lineAt([], 5), -1);
});

test("words use the times they were heard at, if there are any for the line", () => {
  const lines: [number, string][] = [[10, "ab  cd"], [12, "ef"]];
  assert.deepEqual(wordTimes(lines, [[[10.2, 11], [11, 11.4]], null], 0), [[10.2, 11], [11, 11.4]]);
  // Times that don't fit the words are not used, nor are those of another line
  for (const words of [undefined, null, [], [null], [[[10, 11] as [number, number]]]]) {
    const [first, second] = wordTimes(lines, words, 0);
    assert.equal(first[0], 10);
    assert.equal(first[1], second[0]);
    assert.ok(second[1] > second[0] && second[1] <= 11.85);
  }
});

test("without word times, a line is filled at a singing pace and not through a long pause", () => {
  const lines: [number, string][] = [[10, "aaaa bb"], [11, "cc"], [60, "dd"]];
  assert.ok(Math.abs(wordTimes(lines, null, 0)[1][1] - 10.85) < 1e-6);
  assert.ok(wordTimes(lines, null, 1)[0][1] < 12);
  assert.ok(wordTimes(lines, null, 2)[0][1] < 61); // the last line
  assert.deepEqual(wordTimes([[5, ""]], null, 0), []);
});

test("a word fills up while it is sung", () => {
  assert.deepEqual([9, 10, 11, 12, 13].map((t) => fillAt([10, 12], t)), [0, 0, 0.5, 1, 1]);
  assert.deepEqual([9, 10].map((t) => fillAt([10, 10], t)), [0, 1]);
});

test("a changed song keeps its old copy and lyrics until the new ones are saved", async () => {
  const cut = song("/api/stream/5", 1);
  const uncut = song("/api/stream/5?v=1", 2);
  answers = { "/api/stream/5": () => new Response("cut"), "/api/lyrics/5?v=1": lyrics("/api/stream/5", "cut") };
  assert.equal(await cacheTrack(cut), true);
  online = false;
  assert.deepEqual((await loadLyrics(cut, "/api/stream/5"))?.lines, [[1, "cut"]]);
  // The list already shows the new version, but only the old one is on this device
  assert.equal(await updateSaved([uncut]), 0);
  assert.equal(await dropDeleted([uncut]), 0);
  assert.equal(hasCopy(await getCachedUrls(), uncut.stream_url), true);
  const old = await getPlaybackUrl(uncut, true);
  assert.deepEqual([old.fromCache, old.copy], [true, "/api/stream/5"]);
  assert.deepEqual((await loadLyrics(uncut, old.copy))?.lines, [[1, "cut"]]);

  online = true;
  answers = { "/api/stream/5?v=1": () => new Response("uncut"), "/api/lyrics/5?v=2": lyrics("/api/stream/5?v=1", "uncut") };
  assert.equal((await getPlaybackUrl(uncut)).fromCache, false); // at home the new one is streamed
  assert.equal(await updateSaved([uncut]), 1);
  assert.deepEqual([...(await getCachedUrls())], ["/api/stream/5?v=1"]);
  assert.deepEqual([...stores.get("dhwani-lyrics-v1")!.keys()], ["/api/lyrics/5?v=2"]);
  assert.equal(await updateSaved([uncut]), 0);
  await removeCachedTrack(uncut);
  assert.equal(stores.get("dhwani-lyrics-v1")!.size, 0);
});

test("lyrics for another version of the song are not shown", async () => {
  answers = { "/api/lyrics/5?v=3": lyrics("/api/stream/5?v=2", "new") };
  assert.equal(await loadLyrics(song("/api/stream/5", 3), "/api/stream/5"), null);
  assert.equal(await loadLyrics(song("/api/stream/5", 0), "/api/stream/5"), null);
});

test("notices lyrics that arrived after the songs were loaded", () => {
  const tracks = [{ lyrics_version: 2 }, { lyrics_version: 0 }, {}];
  assert.equal(hasNewLyrics(tracks, 2), false);
  assert.equal(hasNewLyrics(tracks, 3), true);
  assert.equal(hasNewLyrics(tracks, undefined), false); // an older server, or an error page
});

test("says which lyrics may have mistakes", () => {
  const lyrics = { track_id: 1, stream_url: "/a", lines: [[1, "a"], [2, "b"]] as [number, string][] };
  assert.equal(lyricsNote({ ...lyrics, written: [] }), "");
  assert.match(lyricsNote({ ...lyrics, editable: true, auto: true }), /^Auto-generated/);
  assert.match(lyricsNote({ ...lyrics, editable: true, written: [1] }), /italics/);
  assert.equal(lyricsNote({ ...lyrics, editable: true, written: [] }), "Corrected by you");
});
