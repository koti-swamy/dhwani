import assert from "node:assert/strict";
import test from "node:test";
import { positionNow } from "../src/lib/remote.ts";

test("the other device's position moves on only while it plays", () => {
  assert.equal(positionNow({ playing: true, position: 10, heardAt: 1000 }, 6000, 200), 15);
  assert.equal(positionNow({ playing: false, position: 10, heardAt: 1000 }, 6000, 200), 10);
  assert.equal(positionNow({ playing: true, position: 199, heardAt: 1000 }, 60000, 200), 200);
  assert.equal(positionNow({ playing: true, position: 10, heardAt: 5000 }, 1000, 0), 10);
});
