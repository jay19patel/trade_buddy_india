import { expect, it } from "vitest";

import { sorted } from "@/components/research/sort-head";

it("orders both ways and keeps rows without a value last", () => {
  const rows = [{ v: 1 }, { v: null }, { v: 3 }];
  expect(sorted(rows, { by: "v", desc: true }).map((r) => r.v)).toEqual([3, 1, null]);
  expect(sorted(rows, { by: "v", desc: false }).map((r) => r.v)).toEqual([1, 3, null]);
});
