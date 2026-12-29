import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { test } from "node:test";
import { qrCode } from "../src/lib/qr.ts";

const print = (text: string) => createHash("sha256").update(qrCode(text).map((r) => r.map(Number).join("")).join("\n")).digest("hex").slice(0, 16);

// Compared square by square with the package qrcode-generator 2.0.4 when this was written
test("codes stay the same as those of a known QR library", () => {
  assert.equal(print("http://192.168.1.20:8000/phone"), "9b6b0aba7812d88b");
  assert.equal(print("a"), "bf35b1e154e92eb4");
  assert.equal(print("x".repeat(106)), "28571cbdad171764");
});

test("the size follows the text, and too long a text is refused", () => {
  assert.deepEqual([17, 18, 32, 33, 53, 106].map((n) => qrCode("x".repeat(n)).length), [21, 25, 25, 29, 29, 37]);
  assert.throws(() => qrCode("x".repeat(107)));
});
