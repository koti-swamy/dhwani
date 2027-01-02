import assert from "node:assert/strict";
import test, { beforeEach } from "node:test";

const saved = new Map<string, string>([["dhwani_space", "2"], ["dhwani_space_key", "k2"]]);
const files = new Map<string, Response>();
const at = (req: string | { url: string }) => new URL(typeof req === "string" ? req : req.url, "https://laptop").pathname;
const others = new Map<string, Map<string, Response>>();
/** Like the browser's caches: each name has its own files */
const cacheOf = (files: Map<string, Response>) => ({
  put: async (url: string, r: Response) => void files.set(at(url), r),
  match: async (url: string) => files.get(at(url))?.clone(),
  delete: async (url: string) => files.delete(at(url)),
  keys: async () => [...files.keys()].map((p) => ({ url: `https://laptop${p}` })),
});
const openCache = async (name: string) => {
  if (name === "dhwani-audio-v1") return cacheOf(files);
  if (!others.has(name)) others.set(name, new Map());
  return cacheOf(others.get(name)!);
};
Object.assign(globalThis, {
  window: { setTimeout, clearTimeout, caches: true },
  caches: { open: openCache, delete: async (name: string) => others.delete(name) },
  localStorage: {
    getItem: (k: string) => saved.get(k) ?? null,
    setItem: (k: string, v: string) => void saved.set(k, v),
    removeItem: (k: string) => void saved.delete(k),
  },
});
const { deviceTracks, dropSong, forgetLaptop, keepLink, keepSong, renameQueue, sendSongs, videoId, waiting } = await import("../src/lib/deviceSongs.ts");
const { anyWaiting, pendingEvents, recordEvent } = await import("../src/lib/outbox.ts");
const { isNewer } = await import("../src/lib/phoneApp.ts");
const { isHere, savedCopy } = await import("../src/lib/sharing.ts");
const { clearAudioCache, dropDeleted } = await import("../src/lib/offline.ts");

/** A laptop that knows some files by their content, and adds what it is sent at a scan. */
function laptop(known: Record<string, number> = {}, sounds: Record<string, number> = {}) {
  const calls: string[] = [];
  const placed: Record<string, number> = {};
  const track = (id?: number) => (id ? { id, stream_url: `/api/stream/${id}` } : null);
  const shas = new Map<string, string>();
  let next = 100;
  const self = { calls, failOn: "", refuse: "", spaces: new Set<string>(), changed: [] as string[], videos: {} as Record<string, object> };
  globalThis.fetch = (async (url: string, init: any = {}) => {
    const path = url.split("?")[0];
    calls.push(path);
    if (init.headers) self.spaces.add(init.headers["X-Dhwani-Space"]);
    if (self.failOn === path) throw new TypeError("gone");
    if (path === "/api/imports") return new Response('{"status":"queued"}', { status: JSON.parse(init.body).url.includes("had") ? 409 : 200 });
    if (path === "/api/songs/find") {
      const body = JSON.parse(init.body);
      if (body.video && self.videos[body.video] !== undefined) return Response.json(self.videos[body.video]);
      if (body.name) return Response.json({ track: track(placed[body.name]) });
      for (const text of Object.keys(known)) {
        const sum = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
        shas.set([...new Uint8Array(sum)].map((b) => b.toString(16).padStart(2, "0")).join(""), text);
      }
      return Response.json({ track: known[shas.get(body.sha256) ?? ""] ? { ...track(known[shas.get(body.sha256)!]), file_size: body.size } : null });
    }
    if (path === "/api/songs") {
      const name = new URLSearchParams(url.split("?")[1]).get("name")!;
      if (self.refuse === name) return Response.json({ detail: "This file is damaged or not a song" }, { status: 422 });
      const video = new URLSearchParams(url.split("?")[1]).get("video");
      if (video) {
        self.videos[video] = { track: null, problem: "" };
        return Response.json({ name: "", video });
      }
      const same = sounds[await (init.body as Blob).text()];
      if (same) return Response.json({ name: "", same: track(same) });
      placed[name] = 0;
      return Response.json({ name });
    }
    if (path === "/api/reindex") {
      for (const name of Object.keys(placed)) placed[name] ||= next++;
      return Response.json({ added: 1 });
    }
    if (path.endsWith("/tags")) {
      self.changed.push(`${init.method} ${path} ${init.body}`);
      return Response.json({});
    }
    if (path.startsWith("/api/stream/")) return new Response("the laptop's copy");
    throw new Error(url);
  }) as any;
  return self;
}
const song = (text: string, name = `${text}.mp3`) => new File([text], name, { type: "audio/mpeg" });

beforeEach(() => {
  saved.delete("dhwani_waiting");
  saved.delete("dhwani_outbox");
  files.clear();
  others.clear();
});

test("a song added away from the laptop plays at once, in the space it was added to", async () => {
  assert.equal(await keepSong(song("one", "My_song.mp3")), true);
  assert.equal(await keepSong(song("one", "My_song.mp3")), false);
  await keepSong(song("two"));
  const [a, b] = deviceTracks();
  assert.ok(a.id < 0 && b.id < 0 && a.id !== b.id);
  assert.deepEqual([a.title, a.space_ids, await files.get(a.stream_url)!.clone().text()], ["My song", [2], "one"]);
});

test("nothing removes songs the laptop doesn't have", async () => {
  await keepSong(song("one"));
  files.set("/api/stream/5", new Response("x"));
  assert.equal(await dropDeleted([{ stream_url: "/api/stream/6" }] as any), 1);
  files.set("/api/stream/6", new Response("x"));
  await clearAudioCache();
  assert.deepEqual([...files.keys()], [deviceTracks()[0].stream_url]);
});

test("songs get the laptop's ids, with their likes, and those it has are not sent", async () => {
  for (const text of ["new", "same file", "same sound"]) await keepSong(song(text));
  const [fresh, file, sound] = deviceTracks();
  recordEvent("like", fresh.id, true);
  recordEvent("play", sound.id);
  assert.equal(anyWaiting(), false); // the laptop can't know these ids
  const there = laptop({ "same file": 7 }, { "same sound": 8 });
  const { ids, changed, problem } = await sendSongs(null);
  assert.deepEqual([[...ids], changed, problem], [[[file.id, 7], [sound.id, 8], [fresh.id, 100]], true, ""]);
  assert.equal(there.calls.filter((c) => c === "/api/songs").length, 2);
  assert.deepEqual([...there.spaces], ["2"]);
  assert.deepEqual(pendingEvents().map((e) => [e.kind, e.track_id]), [["like", 100], ["play", 8]]);
  assert.deepEqual(waiting().songs, []);
  assert.deepEqual(waiting().sent.map((s) => s.result).sort(), ["had", "had", "sent"]);
  const kept = Object.fromEntries(await Promise.all([...files].map(async ([k, r]) => [k, await r.clone().text()])));
  assert.deepEqual(kept, { "/api/stream/7": "same file", "/api/stream/8": "the laptop's copy", "/api/stream/100": "new" });
  const before = there.calls.length;
  await sendSongs(null);
  assert.equal(there.calls.length, before); // nothing waits
});

test("a song that is playing, or that the laptop refuses, stays here", async () => {
  await keepSong(song("playing"));
  await keepSong(song("broken"));
  const [playing, broken] = deviceTracks();
  const there = laptop();
  there.refuse = "broken.mp3";
  await sendSongs(playing.id);
  assert.deepEqual(waiting().songs.map((s) => [s.id, s.problem]), [[playing.id, undefined], [broken.id, "This file is damaged or not a song"]]);
  const before = there.calls.length;
  await sendSongs(playing.id);
  assert.equal(there.calls.length, before); // not again every 20 seconds
  await dropSong(broken.id);
  assert.deepEqual([...files.keys()], [playing.stream_url]);
});

test("links go to the download list", async () => {
  assert.equal(keepLink("aaaaaaaaaaa"), true);
  assert.equal(keepLink("aaaaaaaaaaa"), false);
  keepLink("hadaaaaaaaa");
  laptop();
  await sendSongs(null);
  assert.deepEqual([waiting().links, waiting().sent.map((s) => s.result)], [[], ["had", "list"]]);
});

test("links to single videos", () => {
  for (const url of ["youtu.be/abcdefghijk?si=x", "https://m.youtube.com/watch?v=abcdefghijk&t=3", "https://www.youtube.com/shorts/abcdefghijk", "https://music.youtube.com/watch?v=abcdefghijk"])
    assert.equal(videoId(url), "abcdefghijk", url);
  for (const url of ["", "https://youtube.com/playlist?list=x", "https://evil.example/watch?v=abcdefghijk", "https://youtube.com/watch", "not a link"]) assert.equal(videoId(url), "", url);
});

test("Up Next follows the new ids, without a song twice", () => {
  const ids = new Map([[-1, 7], [-2, 9]]);
  assert.deepEqual(renameQueue({ ids: [3, -1, 7, -2], index: 3 }, ids), { ids: [3, 7, 9], index: 2 });
});

test("a song this phone downloaded keeps playing until the laptop has added its video", async () => {
  await keepSong(song("video", "Flute.m4a"), { video: "abcdefghijk", details: { title: "Flute", artist: "Someone" } });
  assert.equal(await keepSong(song("again", "Flute again.m4a"), { video: "abcdefghijk" }), false);
  const [here] = deviceTracks();
  assert.deepEqual([here.title, here.artist, here.yt_id], ["Flute", "Someone", "abcdefghijk"]);
  const there = laptop();
  assert.equal((await sendSongs(null)).ids.size, 0);
  assert.deepEqual([waiting().songs[0].adding, files.size], [true, 1]);
  assert.equal((await sendSongs(null)).changed, false); // the laptop still works on it
  there.videos.abcdefghijk = { track: { id: 50, stream_url: "/api/stream/50" }, problem: "" };
  assert.deepEqual([...(await sendSongs(null)).ids], [[here.id, 50]]);
  assert.equal(there.calls.filter((c) => c === "/api/songs").length, 1);
  assert.deepEqual([...files.keys()], ["/api/stream/50"]);
});

test("a video the laptop can't add stays on the phone", async () => {
  await keepSong(song("gone", "Gone.m4a"), { video: "abcdefghij2" });
  const there = laptop();
  await sendSongs(null);
  there.videos.abcdefghij2 = { track: null, problem: "This video is unavailable" };
  await sendSongs(null);
  const [left] = waiting().songs;
  assert.deepEqual([left.adding, left.problem, files.size], [undefined, "The laptop could not add it: This video is unavailable", 1]);
});

test("a song from another phone keeps its details and lyrics, and the laptop gets the details", async () => {
  const lyrics = { track_id: 9, stream_url: "/api/stream/9", lines: [[1, "la la"]], editable: true } as any;
  await keepSong(song("given", "x.mp3"), { details: { title: "Given", singer: "S", gain_db: -3 }, lyrics });
  const [here] = deviceTracks();
  assert.deepEqual([here.title, here.singer, here.gain_db, here.lyrics_version], ["Given", "S", -3, 1]);
  const saved = await others.get("dhwani-lyrics-v1")!.get(`/api/lyrics/${here.id}`)!.clone().json();
  assert.deepEqual([saved.stream_url, saved.editable, saved.lines], [here.stream_url, false, lyrics.lines]);
  const there = laptop();
  await sendSongs(null);
  assert.deepEqual(there.changed, ['PATCH /api/tracks/100/tags {"title":"Given","singer":"S"}']);
  assert.equal(others.get("dhwani-lyrics-v1")!.size, 0);
});

test("another laptop starts afresh, but songs only this device has stay", async () => {
  await keepSong(song("mine"), { lyrics: { lines: [[1, "x"]] } as any });
  const [mine] = deviceTracks();
  files.set("/api/stream/5", new Response("the old laptop's"));
  (await openCache("dhwani-lyrics-v1")).put("/api/lyrics/5?v=1", new Response("{}"));
  recordEvent("like", 5, true);
  recordEvent("like", mine.id, true);
  await forgetLaptop();
  assert.deepEqual([...files.keys()], [mine.stream_url]);
  assert.deepEqual([...others.get("dhwani-lyrics-v1")!.keys()], [`/api/lyrics/${mine.id}`]);
  assert.deepEqual([saved.get("dhwani_space"), waiting().songs[0].space], [undefined, null]);
  assert.deepEqual(pendingEvents().map((e) => e.track_id), [mine.id]);
});

test("newer apps and songs that are here already are recognised", () => {
  assert.deepEqual(["1.3.0", "1.2.10", "2.0.0", "1.2.7", "1.2.6", "", null].map((v) => isNewer(v, "1.2.7")), [true, true, true, false, false, false, false]);
  const tracks = [{ yt_id: "abcdefghijk", file_size: 10, duration: 100 }, { yt_id: "local_1", file_size: 20, duration: 200 }];
  const given = (video: string, size: number, duration: number) => isHere({ video, size, duration }, tracks);
  assert.deepEqual([given("abcdefghijk", 1, 1), given("", 20, 200.4), given("", 20, 100), given("", 21, 200)], [true, true, false, false]);
  assert.equal(savedCopy(new Set(["/api/stream/1?v=1"]), "/api/stream/1?v=2"), "/api/stream/1?v=1");
});

// Last, because after a failure nothing is sent for a minute
test("stopped halfway, it carries on and sends nothing twice", async (t) => {
  await keepSong(song("first"));
  await keepSong(song("second"));
  const there = laptop();
  there.failOn = "/api/reindex"; // both are there, but not in the library yet
  const { problem, ids } = await sendSongs(null);
  assert.deepEqual([problem, ids.size, waiting().songs.map((s) => s.sent)], ["The laptop can't be reached", 0, ["first.mp3", "second.mp3"]]);
  assert.equal(files.size, 2);
  there.failOn = "";
  const before = there.calls.length;
  await sendSongs(null);
  assert.equal(there.calls.length, before); // it waits a minute first
  t.mock.timers.enable({ apis: ["Date"], now: Date.now() + 61000 });
  const again = await sendSongs(null);
  assert.deepEqual([again.ids.size, waiting().songs.length], [2, 0]);
  assert.equal(there.calls.filter((c) => c === "/api/songs").length, 2);
});
