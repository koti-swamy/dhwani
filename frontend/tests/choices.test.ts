import assert from "node:assert/strict";
import test from "node:test";
import { changedChoices, currentChoices } from "../src/lib/choices.ts";

const song = { title: "Keka", movie: "Rebel", music_director: "", singer: "", language: "Telugu" };

test("only what the user picked is sent", () => {
  assert.deepEqual(changedChoices(song, currentChoices(song)), {});
  assert.deepEqual(changedChoices(song, { ...song, singer: "Karthik" }), { singer: "Karthik" });
});
