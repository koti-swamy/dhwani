import assert from "node:assert/strict";
import test from "node:test";
import { silentWav } from "../src/lib/keepAlive.ts";

test("the silent file is a valid WAV that is long enough to count as music", () => {
  const buffer = silentWav(30);
  const view = new DataView(buffer);
  const text = (at: number, n: number) => String.fromCharCode(...new Uint8Array(buffer, at, n));
  assert.equal(text(0, 4), "RIFF");
  assert.equal(text(8, 8), "WAVEfmt ");
  assert.equal(text(36, 4), "data");
  assert.equal(view.getUint32(4, true), buffer.byteLength - 8);
  assert.equal(view.getUint32(40, true) / view.getUint32(28, true), 30);
  assert.ok(new Uint8Array(buffer, 44).every((b) => b === 128));
});
