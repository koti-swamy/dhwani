import assert from "node:assert/strict";
import test from "node:test";
import { isThisComputer, remindTomorrow, skipVersion, updateCommand, updateStarted, wantsNotice, wasUpdated } from "../src/lib/updates.ts";

const info = { current: "1.1.1", latest: "1.2.0", news: [], docker: true, link: true };
function store() {
  const kept = new Map<string, string>();
  return {
    getItem: (k: string) => kept.get(k) ?? null,
    setItem: (k: string, v: string) => void kept.set(k, v),
    removeItem: (k: string) => void kept.delete(k),
  };
}

test("the notice shows only when there is a newer version", () => {
  assert.equal(wantsNotice(info, store()), true);
  assert.equal(wantsNotice({ ...info, latest: null }, store()), false);
});

test("Later hides it for a day", () => {
  const s = store();
  remindTomorrow(s, 1000);
  assert.equal(wantsNotice(info, s, 1000 + 23 * 3600_000), false);
  assert.equal(wantsNotice(info, s, 1000 + 24 * 3600_000), true);
});

test("a skipped version stays hidden, the next one doesn't", () => {
  const s = store();
  skipVersion(s, "1.2.0");
  assert.equal(wantsNotice(info, s), false);
  assert.equal(wantsNotice({ ...info, latest: "1.3.0" }, s), true);
});

test("a finished update is reported once", () => {
  const s = store();
  assert.equal(wasUpdated(s, "1.1.1"), false);
  updateStarted(s, "1.1.1");
  assert.equal(wasUpdated(s, "1.1.1"), false);
  assert.equal(wasUpdated(s, "1.2.0"), true);
  assert.equal(wasUpdated(s, "1.2.0"), false);
});

test("only the computer itself can start the update, with the command of its system", () => {
  assert.equal(isThisComputer("localhost"), true);
  assert.equal(isThisComputer("192.168.1.20"), false);
  assert.match(updateCommand("Mozilla/5.0 (Windows NT 10.0; Win64; x64)").command, /install\.ps1/);
  assert.match(updateCommand("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)").command, /docker compose pull/);
  assert.match(updateCommand("Mozilla/5.0 (X11; Linux x86_64)").command, /setup\.sh/);
});
