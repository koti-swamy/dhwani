import assert from "node:assert/strict";
import test, { beforeEach } from "node:test";

const saved = new Map<string, string>([["dhwani_space", "2"], ["dhwani_space_key", "k2"]]);
const heard: string[] = [];
const stored = new Map<string, Response>();
const cache = {
  put: async (url: string, r: Response) => void stored.set(url, r),
  match: async (url: string) => stored.get(url)?.clone(),
};
Object.assign(globalThis, {
  window: { setTimeout, clearTimeout, caches: true, dispatchEvent: (e: CustomEvent) => void heard.push(e.detail) },
  caches: { open: async () => cache },
  localStorage: {
    getItem: (k: string) => saved.get(k) ?? null,
    setItem: (k: string, v: string) => void saved.set(k, v),
    removeItem: (k: string) => void saved.delete(k),
  },
});
const spaces = await import("../src/lib/spaces.ts");
const { fetchLibraryJson, sendJson } = await import("../src/lib/api.ts");
const outbox = await import("../src/lib/outbox.ts");

beforeEach(() => {
  saved.delete("dhwani_outbox");
  stored.clear();
  heard.length = 0;
});

test("every request says whose space it is for, with the key only for the one on screen", async () => {
  const sent: any[] = [];
  globalThis.fetch = (async (_url: string, init: RequestInit) => {
    sent.push(init.headers);
    return new Response("{}");
  }) as any;
  await sendJson("/api/x", "POST", {});
  await sendJson("/api/x", "GET", undefined, undefined, 5);
  await fetchLibraryJson("/api/tracks");
  assert.deepEqual(sent[0], { "X-Dhwani-Space": "2", "X-Dhwani-Space-Key": "k2", "Content-Type": "application/json" });
  assert.deepEqual(sent[1], { "X-Dhwani-Space": "5" });
  assert.equal(sent[2]["X-Dhwani-Space"], "2");
  assert.deepEqual([...stored.keys()], ["/api/tracks?space=2"]);
});

test("a locked space is never shown from what is saved", async () => {
  stored.set("/api/tracks?space=2", new Response('{"tracks":[1]}'));
  globalThis.fetch = (async () => new Response('{"detail":"PIN"}', { status: 403, headers: { "X-Dhwani-Space": "locked" } })) as any;
  await assert.rejects(fetchLibraryJson("/api/tracks"));
  assert.deepEqual(heard, ["locked"]);
  globalThis.fetch = async () => {
    throw new TypeError("offline");
  };
  assert.deepEqual(await fetchLibraryJson("/api/tracks"), { data: { tracks: [1] }, fromCache: true });
});

test("likes made in several spaces go to the right ones", async () => {
  saved.set("dhwani_outbox", JSON.stringify([
    { id: "old", kind: "play", track_id: 7, at: 1, device: "Phone" },
    { id: "hers", kind: "like", track_id: 1, liked: true, at: 1, device: "Phone", space: 3 },
  ]));
  outbox.claimOldEvents(1);
  outbox.recordEvent("like", 1, false); // in space 2: must not replace the like of space 3
  assert.deepEqual(outbox.pendingEvents().map((e) => e.space), [2]);
  const sent: [string, number[]][] = [];
  globalThis.fetch = (async (_url: string, init: any) => {
    const { events } = JSON.parse(init.body);
    sent.push([init.headers["X-Dhwani-Space"], events.map((e: any) => e.track_id)]);
    return new Response(JSON.stringify({ tracks: events.map((e: any) => ({ id: e.track_id, plays: 1 })) }));
  }) as any;
  const changed = await outbox.flushOutbox();
  assert.deepEqual(sent, [["1", [7]], ["3", [1]], ["2", [1]]]);
  assert.deepEqual(changed.map((t) => t.id), [1]); // only the space on screen
  assert.equal(outbox.anyWaiting(), false);
});

test("which songs are the space's", () => {
  assert.equal(spaces.inSpace({ space_ids: [1, 2] }), true);
  assert.equal(spaces.inSpace({ space_ids: [1] }), false);
  assert.equal(spaces.inSpace({}), true); // saved before there were spaces
});

test("without the laptop only the right PIN opens a locked space", async () => {
  await spaces.rememberPin(3, "1234", "secret-key");
  assert.ok(!saved.get("dhwani_space_pins")!.includes("secret-key") && !saved.get("dhwani_space_pins")!.includes("1234"));
  assert.equal(await spaces.keyForPin(3, "1234"), "secret-key");
  assert.equal(await spaces.keyForPin(3, "4321"), null);
  assert.equal(await spaces.keyForPin(4, "1234"), undefined);
});

test("names and groups", () => {
  assert.equal(spaces.spaceNames([{ name: "Amma" }]), "Amma");
  assert.equal(spaces.spaceNames([{ name: "Amma" }, { name: "Nanna" }]), "Amma and Nanna");
  const t = (mood: string) => ({ mood }) as any;
  assert.deepEqual(spaces.countGroups([t("B"), t("A"), t("C"), t("C")], "mood"), [{ name: "C", count: 2 }, { name: "A", count: 1 }, { name: "B", count: 1 }]);
});
