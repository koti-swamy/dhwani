import assert from "node:assert/strict";
import test from "node:test";
import { addToQueue, moveInQueue, moveTo, playNext, removeFromQueue, stepQueue } from "../src/lib/queue.ts";
import { durationText, parseRepeatCommand, parseSleepCommand, savedMinutes, sleepFade, timeLeft } from "../src/lib/sleepTimer.ts";

const q = { ids: [1, 2, 3, 4], index: 1 };

test("play next moves or adds a song right after the current one", () => {
  assert.deepEqual(playNext(q, 9), { ids: [1, 2, 9, 3, 4], index: 1 });
  assert.deepEqual(playNext(q, 4), { ids: [1, 2, 4, 3], index: 1 });
  assert.deepEqual(playNext(q, 1), { ids: [2, 1, 3, 4], index: 0 }); // already played: the current song shifts up
  assert.deepEqual(playNext(q, 2), q);
  assert.deepEqual(playNext({ ids: [], index: 0 }, 5), { ids: [5], index: 0 });
});

test("add to queue puts it last, once", () => {
  assert.deepEqual(addToQueue(q, 9), { ids: [1, 2, 3, 4, 9], index: 1 });
  assert.deepEqual(addToQueue(q, 1), { ids: [2, 3, 4, 1], index: 0 });
  assert.deepEqual(addToQueue(q, 2), q);
});

test("removing keeps the current song, or moves on when it is the one removed", () => {
  assert.deepEqual(removeFromQueue(q, 1), { ids: [2, 3, 4], index: 0 });
  assert.deepEqual(removeFromQueue(q, 4), { ids: [1, 2, 3], index: 1 });
  assert.deepEqual(removeFromQueue(q, 2), { ids: [1, 3, 4], index: 1 });
  assert.deepEqual(removeFromQueue({ ids: [1, 2], index: 1 }, 2), { ids: [1], index: 0 });
  assert.deepEqual(removeFromQueue({ ids: [1], index: 0 }, 1), { ids: [1], index: 0 });
  assert.deepEqual(removeFromQueue(q, 99), q);
});

test("sleep timer phrases", () => {
  const minutes = (s: string) => (parseSleepCommand(s) as { minutes: number })?.minutes;
  assert.equal(minutes("Stop in 30 minutes."), 30);
  assert.equal(minutes("sleep timer 15 minutes"), 15);
  assert.equal(minutes("set a sleep timer for forty-five minutes"), 45);
  assert.equal(minutes("stop the music in an hour"), 60);
  assert.equal(minutes("pause after half an hour"), 30);
  assert.equal(parseSleepCommand("stop after this song"), "song");
  assert.equal(parseSleepCommand("stop at the end of the song"), "song");
  assert.equal(parseSleepCommand("cancel sleep timer"), "cancel");
  for (const s of ["stop", "pause", "stop the song", "play sleep songs", "play 30 minutes", "stop in 0 minutes", "next song"])
    assert.equal(parseSleepCommand(s), null, s);
});

test("repeat phrases", () => {
  assert.equal(parseRepeatCommand("Repeat this song."), true);
  assert.equal(parseRepeatCommand("repeat off"), false);
  assert.equal(parseRepeatCommand("stop repeating"), false);
  assert.equal(parseRepeatCommand("play repeat"), null);
});

test("the timer fades out at the end and shows what is left", () => {
  assert.equal(sleepFade({ endsAt: 60000 }, 0), 1);
  assert.equal(sleepFade({ endsAt: 5000 }, 0), 0.5);
  assert.equal(sleepFade({ endsAt: 0 }, 9000), 0);
  assert.equal(sleepFade("song", 0), 1);
  assert.equal(timeLeft({ endsAt: 30 * 60000 }, 0), "30 min");
  assert.equal(timeLeft({ endsAt: 9500 }, 0), "10 s");
  assert.equal(timeLeft({ endsAt: 90 * 60000 }, 0), "1 h 30 min");
});

test("long times are shown in hours", () => {
  assert.equal(durationText(59), "59 min");
  assert.equal(durationText(60), "1 h");
  assert.equal(durationText(61), "1 h 1 min");
  assert.equal(durationText(719), "11 h 59 min");
});

test("the timer opens on the last time used", () => {
  assert.equal(savedMinutes("75"), 75);
  for (const bad of [null, "", "0", "-5", "720", "2.5", "abc"]) assert.equal(savedMinutes(bad), 30, String(bad));
});

test("stepping through the queue starts a new cycle at the end and skips songs that can't play", () => {
  const cycle = (ids: number[]) => [...ids].reverse();
  assert.deepEqual(stepQueue(q, 2, cycle), { ids: q.ids, index: 2 });
  assert.deepEqual(stepQueue(q, -1, cycle), { ids: q.ids, index: 0 });
  assert.deepEqual(stepQueue(q, 4, cycle), { ids: [4, 3, 2, 1], index: 0 });
  assert.deepEqual(stepQueue(q, 2, cycle, new Set([1, 4])), { ids: q.ids, index: 3 });
  assert.deepEqual(stepQueue(q, 0, cycle, new Set([4])), { ids: q.ids, index: 3 }); // backwards, wrapping round
  assert.equal(stepQueue(q, 2, cycle, new Set()), null);
  assert.equal(stepQueue({ ids: [], index: 0 }, 1, cycle), null);
});

test("moving a song puts it in the place of another one", () => {
  assert.deepEqual(moveTo([1, 2, 3, 4], 1, 3), [2, 3, 1, 4]);
  assert.deepEqual(moveTo([1, 2, 3, 4], 4, 1), [4, 1, 2, 3]);
  assert.deepEqual(moveTo([1, 2, 3, 4], 1, 4), [2, 3, 4, 1]);
  for (const [id, target] of [[2, 2], [9, 1], [1, 9]]) assert.deepEqual(moveTo([1, 2, 3, 4], id, target), [1, 2, 3, 4]);
});

test("moving in the queue never moves the current song", () => {
  const long = { ids: [1, 2, 3, 4, 5], index: 1 };
  assert.deepEqual(moveInQueue(long, 5, 3), { ids: [1, 2, 5, 3, 4], index: 1 });
  assert.deepEqual(moveInQueue(long, 3, 5), { ids: [1, 2, 4, 5, 3], index: 1 });
  assert.deepEqual(moveInQueue(long, 2, 4), long);
  // The next song started during the move: what was let go on it, or before it, plays right after it
  assert.deepEqual(moveInQueue(long, 5, 2), { ids: [1, 2, 5, 3, 4], index: 1 });
  assert.deepEqual(moveInQueue(long, 5, 1), { ids: [1, 2, 5, 3, 4], index: 1 });
  assert.deepEqual(moveInQueue(long, 1, 4), { ids: [2, 3, 4, 1, 5], index: 0 });
  assert.deepEqual(moveInQueue(long, 9, 4), long);
  assert.deepEqual(moveInQueue(long, 4, 9), long);
});
