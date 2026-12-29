import assert from "node:assert/strict";
import test from "node:test";
import { QUIET_MIC, UtteranceDetector, chooseMic, encodeWav, louder } from "../src/lib/handsFree.ts";

/** Runs [level, milliseconds] steps through a detector and returns the events with their times. */
function run(steps: [number, number][], wobble = 0, options = {}) {
  const d = new UtteranceDetector(options);
  const events: [string, number][] = [];
  let t = 0;
  for (const [level, ms] of steps)
    for (const end = t + ms; t < end; t += 40) {
      const e = d.push(level * (1 + wobble * Math.sin(t / 90)), t);
      if (e) events.push([e, t]);
    }
  return events;
}

test("steady music is not taken for speech", () => {
  assert.deepEqual(run([[0.15, 30000]], 0.3), []);
});

test("speech over music is found, and ends after a pause", () => {
  const events = run([[0.08, 5000], [0.2, 1500], [0.08, 3000]], 0.1);
  assert.deepEqual(events.map((e) => e[0]), ["start", "end"]);
  assert.ok(events[0][1] >= 5000 && events[0][1] < 5300 && events[1][1] < 7700);
});

test("speech in a quiet room is found, and background noise is not", () => {
  assert.equal(run([[0.004, 3000], [0.1, 1000], [0.004, 2000]]).length, 2);
  assert.deepEqual(run([[0.004, 3000], [0.012, 1000], [0.004, 2000]]), []);
});

test("a quiet microphone needs its own limit to notice speech", () => {
  const speech: [number, number][] = [[0.0008, 3000], [0.01, 1000], [0.0008, 2000]];
  assert.deepEqual(run(speech), []);
  assert.equal(run(speech, 0, QUIET_MIC).length, 2);
  assert.deepEqual(run([[0.0008, 10000]], 0.5, QUIET_MIC), []);
});

test("quiet speech is made louder, and normal speech stays the same", () => {
  assert.ok(Math.abs(louder([new Float32Array([0.02, -0.05])])[0][1] + 0.5) < 1e-6);
  assert.ok(louder([new Float32Array([0.001])])[0][0] < 0.031); // noise isn't blown up without limit
  const normal = [new Float32Array([0.6])];
  assert.equal(louder(normal), normal);
});

test("a louder song settles down instead of triggering forever", () => {
  const events = run([[0.05, 5000], [0.2, 30000]]);
  assert.deepEqual(events.map((e) => e[0]), ["start", "end"]);
});

test("a drum hit is ignored", () => {
  assert.deepEqual(run([[0.05, 3000], [0.4, 80], [0.05, 2000]]), []);
});

test("WAV is 16 kHz mono with the right length", () => {
  const v = new DataView(encodeWav([new Float32Array(4800).fill(0.5), new Float32Array(4800).fill(2)], 48000));
  assert.equal(v.getUint32(24, true), 16000);
  assert.equal(v.getUint32(40, true), 6400);
  assert.equal(v.byteLength, 6444);
  assert.equal(v.getInt16(44, true), 16383);
  assert.equal(v.getInt16(6442, true), 32767);
});

test("with Bluetooth connected, the device's own microphone is chosen", () => {
  const mics = (...labels: string[]) =>
    labels.map((label, i) => ({ kind: "audioinput" as const, label, deviceId: label === "Default" ? "default" : `id${i}` }));
  const android = ["Default", "Speakerphone", "Headset earpiece"];
  assert.deepEqual(chooseMic(mics(...android)), { bluetooth: false, own: null }); // nothing changes without Bluetooth
  assert.deepEqual(chooseMic(mics(...android, "Bluetooth headset")), { bluetooth: true, own: "id1" });
  assert.deepEqual(chooseMic(mics("My earphones", "iPad Microphone")), { bluetooth: true, own: "id1" });
  assert.deepEqual(chooseMic(mics("iPhone Microphone")), { bluetooth: false, own: null });
  assert.deepEqual(chooseMic(mics("Default", "Bluetooth headset")), { bluetooth: true, own: null }); // no own one offered
  // Windows, as Chrome names them
  const pc = ["Default - Headset (CMF Buds Pro 2) (Bluetooth)", "Microphone Array (Realtek(R) Audio)"];
  assert.deepEqual(chooseMic(mics(pc[1])), { bluetooth: false, own: null });
  assert.deepEqual(chooseMic(mics(...pc)), { bluetooth: true, own: "id1" });
  assert.deepEqual(chooseMic(mics("Headset (Mivi Roam 2)", "Stereo Mix (Realtek(R) Audio)", "Microphone (USB Audio)")), { bluetooth: true, own: "id2" });
  assert.deepEqual(chooseMic(mics("Headset Microphone (Realtek(R) Audio)", pc[1])), { bluetooth: false, own: null }); // plugged in by wire
  assert.deepEqual(chooseMic(mics("", "")), { bluetooth: false, own: null }); // names hidden until allowed
});
