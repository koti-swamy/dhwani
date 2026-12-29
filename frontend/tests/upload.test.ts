import assert from "node:assert/strict";
import { test } from "node:test";
import { droppedFiles, isSong } from "../src/lib/upload.ts";

test("only song files are taken", () => {
  assert.deepEqual(["a.mp3", "b.FLAC", "c.jpg", "mp3", "._a.mp3"].map(isSong), [true, true, false, false, false]);
});

test("a dropped folder gives the files in it, also when it comes in parts", async () => {
  const file = (name: string) => ({ isFile: true, file: (done: (f: unknown) => void) => done({ name }) });
  const folder = (...parts: unknown[][]) => ({ isFile: false, createReader: () => ({ readEntries: (done: (e: unknown[]) => void) => done(parts.shift() ?? []) }) });
  const dropped = folder([file("1.mp3"), folder([file("2.mp3")])], [file("3.mp3")]);
  const items = [dropped, file("4.mp3")].map((entry) => ({ webkitGetAsEntry: () => entry }));
  const files = await droppedFiles({ items, files: [] } as unknown as DataTransfer);
  assert.deepEqual(files.map((f) => f.name), ["1.mp3", "2.mp3", "3.mp3", "4.mp3"]);
});
