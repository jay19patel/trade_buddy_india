import { describe, expect, it } from "vitest";

import { backoff } from "@/lib/api";
import { compact, crore, dateTime, day, isFresh, price, signedPct } from "@/lib/format";

describe("numbers", () => {
  it("groups the Indian way and says the sign, so colour is never the only cue", () => {
    expect(price(123456.7)).toBe("1,23,456.70");
    expect(crore(-1282.5)).toBe("−₹1,283 cr");
    expect(crore(1.234)).toBe("₹1.23 cr");
    expect(compact(12_44_000)).toBe("12.4 L");
    expect(compact(275634475)).toBe("27.56 Cr");
    expect(signedPct(-0.5)).toBe("−0.50%");
    expect(signedPct(1.234)).toBe("+1.23%");
  });
  it("shows a dash for what is missing, never a zero", () => {
    for (const f of [price, crore, compact, signedPct]) expect(f(null)).toBe("—");
  });
});

describe("day", () => {
  it("keeps the calendar date in any timezone", () => {
    expect(day("2026-12-31")).toBe("31 Dec 2026");
    expect(day(null)).toBe("—");
  });
});

describe("times", () => {
  it("are India's, wherever the browser is", () => {
    expect(dateTime(Date.UTC(2027, 0, 3, 20, 0) / 1000)).toBe("04 Jan, 01:30");
  });
  it("calls a price live for two minutes only", () => {
    const now = Date.now() / 1000;
    expect([isFresh(now - 60), isFresh(now - 180), isFresh(null)]).toEqual([true, false, false]);
  });
});

describe("backoff", () => {
  it("doubles from 1s to 30s, scaled by 50-100% so dashboards do not reconnect in step", () => {
    expect(backoff(0, () => 1)).toBe(1000);
    expect(backoff(0, () => 0)).toBe(500);
    expect(backoff(3, () => 1)).toBe(8000);
    expect(backoff(20, () => 1)).toBe(30_000);
  });
});
