import assert from "node:assert/strict";
import test from "node:test";
import { getPosition, onPosition, setPosition } from "../src/lib/position.ts";

test("the song's position tells only those who follow it, and only when it moves", () => {
  let told = 0;
  const stop = onPosition(() => told++);
  setPosition(12.5);
  setPosition(12.5);
  assert.equal(getPosition(), 12.5);
  assert.equal(told, 1);
  stop();
  setPosition(0);
  assert.equal(told, 1);
});
