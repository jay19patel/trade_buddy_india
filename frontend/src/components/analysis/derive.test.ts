import { describe, expect, it } from "vitest";

import { breakdown, byHour, filterTrades, history, monthGrid, shiftMonth, summarise, weekday } from "@/components/analysis/derive";
import type { Trade } from "@/lib/types";

const t = (over: Partial<Trade>): Trade => ({
  id: "1", source: "fyers", strategy: "intraday", strategy_label: "Intraday", symbol: "SBIN", name: "SBIN", market: "NSE shares", side: "long", qty: 1,
  entry: 1, exit: 1, opened: "2026-12-28", day: "2026-12-28", at: 0, hour: 10, held: 60, pnl: 1, ret: null, charges: 0, expired: false, ...over,
});
const rows = [
  t({ pnl: 10 }),
  t({ pnl: -4, strategy: "options", market: "NSE F&O", symbol: "NIFTY", side: "short", day: "2026-12-30", hour: 14 }),
  t({ pnl: -6, day: "2026-12-30", hour: null }),
];
const ALL = { strategies: [], markets: [], symbols: [], sides: [], days: 0, day: "" };
const pnls = (f: object) => filterTrades(rows, { ...ALL, ...f }, "2026-12-30").map((x) => x.pnl);

describe("analysis", () => {
  it("filters by strategy, market, symbol, side, period and one day", () => {
    expect(pnls({})).toEqual([10, -4, -6]);
    expect(pnls({ strategies: ["options"] })).toEqual([-4]);
    expect(pnls({ markets: ["NSE shares"], symbols: ["SBIN"], sides: ["long"] })).toEqual([10, -6]);
    expect(pnls({ days: 1 })).toEqual([-4, -6]); // today alone
    expect(pnls({ days: 2 })).toEqual([-4, -6]);
    expect(pnls({ days: 3 })).toEqual([10, -4, -6]);
    expect(pnls({ day: "2026-12-28" })).toEqual([10]);
  });

  it("adds up", () => {
    const s = summarise(rows);
    expect([s.pnl, s.trades, s.wins, s.profitFactor, s.avgWin, s.avgLoss, s.greenDays, s.redDays]).toEqual([0, 3, 1, 1, 10, -5, 1, 1]);
    expect([s.bestDay?.key, s.worstDay?.key]).toEqual(["2026-12-28", "2026-12-30"]);
    expect(summarise([]).winRate).toBeNull();
    expect(breakdown(rows, (x) => x.strategy).map((g) => [g.key, g.pnl])).toEqual([["intraday", 4], ["options", -4]]);
  });

  it("keeps the quiet days of a history and the hours of the market", () => {
    expect(history(rows)).toEqual([{ day: "2026-12-28", pnl: 10, total: 10 }, { day: "2026-12-29", pnl: 0, total: 10 }, { day: "2026-12-30", pnl: -10, total: 0 }]);
    expect(history([])).toEqual([]);
    expect(byHour(rows).map((g) => g.key)).toEqual(["9", "10", "11", "12", "13", "14", "15"]);
    expect(byHour(rows)[1].pnl).toBe(10);
    expect(byHour([rows[2]])).toEqual([]);
  });

  it("lays a month out from Monday", () => {
    expect(weekday("2026-12-28")).toBe("Mon");
    const grid = monthGrid("2027-02"); // starts on a Monday, 28 days
    expect(grid).toHaveLength(28);
    expect(monthGrid("2026-12").indexOf("2026-12-01")).toBe(1);
    expect(shiftMonth("2027-01", -1)).toBe("2026-12");
  });
});
