import { expect, test } from "vitest";

import { groupMove, heat, longShare } from "./heat";

test("a cell is tinted by its sign and size, and an absent or flat one is not", () => {
  expect(heat(5, 10)).toBe("color-mix(in srgb, var(--profit) 23%, transparent)");
  expect(heat(-20, 10)).toBe("color-mix(in srgb, var(--loss) 45%, transparent)");
  expect([heat(null, 10), heat(0, 10), heat(1, 0)]).toEqual([undefined, undefined, undefined]);
});

test("the long share of nothing is absent", () => {
  expect(longShare(30, 70)).toBe(30);
  expect(longShare(0, 0)).toBeNull();
});

test("a group moves by its worth, and stocks without a number are left out", () => {
  expect(groupMove([{ mcap: 200, move: 100 }, { mcap: 100, move: 0 }, { mcap: null, move: 50 }, { mcap: 900, move: null }])).toBeCloseTo(50);
  expect(groupMove([{ mcap: null, move: 1 }])).toBeNull();
});
