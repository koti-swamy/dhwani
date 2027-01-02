import assert from "node:assert/strict";
import test from "node:test";
import { markTourSeen, placeCard, tourSeen, tourSteps } from "../src/lib/tour.ts";

test("the tour leaves out what can't be shown", () => {
  const all = tourSteps([]);
  assert.equal(all.length, 10);
  assert.equal(all[0].target, undefined);
  assert.deepEqual(tourSteps(["player", "add"]).map((s) => s.target), all.map((s) => s.target).filter((t) => t !== "player" && t !== "add"));
});

test("the tour is shown once", () => {
  const saved = new Map<string, string>();
  const storage = { getItem: (k: string) => saved.get(k) ?? null, setItem: (k: string, v: string) => void saved.set(k, v) };
  assert.equal(tourSeen(storage), false);
  markTourSeen(storage);
  assert.equal(tourSeen(storage), true);
});

test("the card stands next to what it explains and stays on the screen", () => {
  const card = { width: 350, height: 160 };
  const phone = { width: 375, height: 812 };
  assert.deepEqual(placeCard({ left: 10, top: 60, width: 355, height: 50 }, card, phone), { left: 12.5, top: 124 });
  assert.equal(placeCard({ left: 300, top: 740, width: 60, height: 60 }, card, phone).top, 740 - 14 - 160); // the tabs below: above them
  assert.equal(placeCard({ left: 10, top: 100, width: 355, height: 700 }, card, phone).top, 812 - 160 - 12); // no room: over it
  assert.deepEqual(placeCard(null, card, phone), { left: 12.5, top: 326 });
  for (const screen of [phone, { width: 812, height: 375 }, { width: 1440, height: 900 }])
    for (const left of [0, screen.width - 40])
      for (const top of [0, screen.height / 2, screen.height - 40]) {
        const at = placeCard({ left, top, width: 40, height: 40 }, card, screen);
        assert.ok(at.left >= 12 && at.left + card.width <= screen.width - 12 && at.top >= 12 && at.top + card.height <= screen.height - 12);
      }
});
