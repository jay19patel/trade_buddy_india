import { expect, it } from "vitest";

import { maxUnits } from "./size";

it("takes the smaller of the risk limit and the room", () => {
  expect(maxUnits({ price: 100, stop: 92, risk: 500, room: 10_000 })).toBe(62);
  expect(maxUnits({ price: 100, stop: 99, risk: 500, room: 10_000 })).toBe(100);
  expect(maxUnits({ price: 100, stop: null, risk: null, room: 1_050 })).toBe(10);
});

it("counts whole lots, and none when one does not fit", () => {
  expect(maxUnits({ price: 20, stop: 15, risk: 700, room: 5_000, lot: 65 })).toBe(130);
  expect(maxUnits({ price: 150, stop: 100, risk: 500, room: 5_000, lot: 65 })).toBe(0);
});
