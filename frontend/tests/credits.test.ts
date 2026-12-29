import assert from "node:assert/strict";
import test from "node:test";
import { composerOf, creditsOf, singerOf } from "../src/lib/credits.ts";
import { searchTracksWithFuse } from "../src/lib/fuzzySearch.ts";

const song = (id: number, artist: string, music_director: string, singer: string) =>
  ({ id, title: `Song ${id}`, artist, music_director, singer, cast: "", movie: "", language: "", category: "", mood: "" }) as never;

test("composer and singer are shown separately", () => {
  const both = { artist: "Thaman S", music_director: "Thaman", singer: "Sid Sriram" };
  assert.deepEqual([composerOf(both), singerOf(both), creditsOf(both)], ["Thaman", "Sid Sriram", "Thaman S · Sid Sriram"]);
  const old = { artist: "Harris Jayaraj", music_director: "", singer: "Various Artists" };
  assert.deepEqual([composerOf(old), singerOf(old), creditsOf(old)], ["Harris Jayaraj", "", "Harris Jayaraj"]);
  const singerOnly = { artist: "Rakshita Suresh", music_director: "", singer: "Rakshita Suresh" };
  assert.deepEqual([composerOf(singerOnly), creditsOf(singerOnly)], ["", "Rakshita Suresh"]);
});

test("search by singer does not return the composer's songs", () => {
  const songs = [song(1, "Thaman S", "Thaman S", "Sid Sriram"), song(2, "Mani Sharma", "Mani Sharma", "Karthik")];
  const ids = (q: string, scope: never) => searchTracksWithFuse(songs, q, scope).items.map((i) => i.track.id);
  assert.deepEqual(ids("sid sriram", "singer" as never), [1]);
  assert.deepEqual(ids("thaman", "singer" as never), []);
  assert.deepEqual(ids("mani sharma", "music_director" as never), [2]);
  assert.deepEqual(ids("karthik", "all" as never), [2]);
});
