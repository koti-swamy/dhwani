import assert from "node:assert/strict";
import test, { beforeEach } from "node:test";
import { guessDeviceName, isAppleMobile } from "../src/lib/device.ts";
import { applyEvents, flushOutbox, pendingEvents, recordEvent } from "../src/lib/outbox.ts";

const saved = new Map<string, string>();
Object.assign(globalThis, {
  window: {},
  localStorage: {
    getItem: (k: string) => saved.get(k) ?? null,
    setItem: (k: string, v: string) => void saved.set(k, v),
    removeItem: (k: string) => void saved.delete(k),
  },
});
beforeEach(() => saved.clear());

const song = (id: number) => ({ id, liked: false, plays: 1, last_played_at: "2020-01-01 00:00:00" }) as any;

test("unsent likes and plays show in the library", () => {
  recordEvent("like", 1, true);
  recordEvent("play", 1);
  recordEvent("play", 1);
  const [one, two] = applyEvents([song(1), song(2)], pendingEvents());
  assert.deepEqual([one.liked, one.plays], [true, 3]);
  assert.match(one.last_played_at!, /^20\d\d-\d\d-\d\d \d\d:\d\d:\d\d$/);
  assert.ok(one.last_played_at! > "2020-01-01 00:00:00");
  assert.deepEqual(two, song(2));
});

test("only the last like of a song is kept, and every play", () => {
  recordEvent("like", 1, true);
  recordEvent("play", 1);
  recordEvent("like", 2, true);
  recordEvent("like", 1, false);
  assert.deepEqual(pendingEvents().map((e) => [e.kind, e.track_id, e.liked]), [["play", 1, undefined], ["like", 2, true], ["like", 1, false]]);
});

test("events stay until the laptop answers, and new ones made meanwhile are sent too", async () => {
  recordEvent("play", 1);
  globalThis.fetch = async () => {
    throw new TypeError("offline");
  };
  await assert.rejects(flushOutbox());
  assert.equal(pendingEvents().length, 1);

  const sent: number[][] = [];
  globalThis.fetch = (async (_url: string, init: RequestInit) => {
    const { events } = JSON.parse(String(init.body));
    if (!sent.length) recordEvent("play", 2);
    sent.push(events.map((e: any) => e.track_id));
    return new Response(JSON.stringify({ tracks: events.map((e: any) => ({ id: e.track_id, plays: 5 })) }));
  }) as any;
  const [a, b] = await Promise.all([flushOutbox(), flushOutbox()]);
  assert.equal(a, b); // one run, not two
  assert.deepEqual(sent, [[1], [2]]);
  assert.deepEqual(a.map((t) => t.id), [1, 2]);
  assert.equal(pendingEvents().length, 0);
});

test("damaged storage doesn't break the app", () => {
  saved.set("dhwani_outbox", "{oops");
  assert.deepEqual(pendingEvents(), []);
});

test("device names", () => {
  assert.equal(guessDeviceName("Mozilla/5.0 (Linux; Android 15; SM-S931B) Chrome/140 Mobile Safari"), "Phone");
  assert.equal(guessDeviceName("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari", 5), "Tablet");
  assert.equal(guessDeviceName("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Mobile Safari"), "Phone");
  assert.equal(guessDeviceName("Mozilla/5.0 (Linux; Android 15; SM-X710) Chrome/140 Safari"), "Tablet");
  assert.equal(guessDeviceName("Mozilla/5.0 (X11; Linux x86_64) Chrome/140 Safari", 5), "Tablet"); // desktop site on
  assert.equal(guessDeviceName("Mozilla/5.0 (X11; Linux x86_64) Chrome/140 Safari", 0), "Laptop");
  assert.equal(guessDeviceName("Mozilla/5.0 (Windows NT 10.0; Win64; x64)"), "Laptop");
});

test("only Apple phones and tablets count as unable to set the volume", () => {
  assert.equal(isAppleMobile("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Mobile Safari"), true);
  assert.equal(isAppleMobile("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari", 5), true);
  assert.equal(isAppleMobile("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari", 0), false);
  assert.equal(isAppleMobile("Mozilla/5.0 (Linux; Android 15; SM-S931B) Chrome/140 Mobile Safari"), false);
});
