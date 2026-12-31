// Finished trades, cut every way the Performance page shows them. Pure: trades in, numbers out.

import type { Trade } from "@/lib/types";

export interface Filters {
  strategies: string[]; // [] all
  markets: string[];
  symbols: string[];
  sides: string[];
  days: number; // 0 all time
  day: string; // "" every day; else one YYYY-MM-DD
}

export interface Group {
  key: string;
  trades: number;
  wins: number;
  pnl: number;
}

export interface Summary extends Group {
  winRate: number | null;
  profitFactor: number | null;
  avgWin: number | null;
  avgLoss: number | null;
  bestDay: Group | null;
  worstDay: Group | null;
  greenDays: number;
  redDays: number;
}

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function shiftDay(day: string, by: number): string {
  return new Date(Date.parse(`${day}T00:00:00Z`) + by * 86_400_000).toISOString().slice(0, 10);
}

export function weekday(day: string): string {
  return WEEKDAYS[(new Date(`${day}T00:00:00Z`).getUTCDay() + 6) % 7];
}

export function filterTrades(rows: Trade[], f: Filters, today: string): Trade[] {
  const from = f.days ? shiftDay(today, 1 - f.days) : "";
  const keeps = (chosen: string[], value: string) => !chosen.length || chosen.includes(value);
  return rows.filter((t) =>
    keeps(f.strategies, t.strategy) && keeps(f.markets, t.market) && keeps(f.symbols, t.symbol) && keeps(f.sides, t.side)
    && t.day >= from && (!f.day || t.day === f.day),
  );
}

/** Trades grouped by a key, the biggest profit first. */
export function breakdown(rows: Trade[], keyOf: (t: Trade) => string): Group[] {
  const groups = new Map<string, Group>();
  for (const t of rows) {
    const key = keyOf(t);
    const g = groups.get(key) ?? { key, trades: 0, wins: 0, pnl: 0 };
    groups.set(key, { key, trades: g.trades + 1, wins: g.wins + (t.pnl > 0 ? 1 : 0), pnl: g.pnl + t.pnl });
  }
  return [...groups.values()].sort((a, b) => b.pnl - a.pnl);
}

export function byKey(groups: Group[]): Record<string, Group> {
  return Object.fromEntries(groups.map((g) => [g.key, g]));
}

/** A group per hour, from the market's own hours outwards; trades whose hour is not known are left out. */
export function byHour(rows: Trade[]): Group[] {
  const timed = rows.filter((t) => t.hour !== null);
  if (!timed.length) return [];
  const by = byKey(breakdown(timed, (t) => String(t.hour)));
  const all = timed.map((t) => t.hour as number);
  const first = Math.min(9, ...all), last = Math.max(15, ...all);
  return Array.from({ length: last - first + 1 }, (_, i) => by[first + i] ?? { key: String(first + i), trades: 0, wins: 0, pnl: 0 });
}

export function summarise(rows: Trade[]): Summary {
  const sum = (v: number[]) => v.reduce((a, x) => a + x, 0);
  const wins = rows.map((t) => t.pnl).filter((p) => p > 0);
  const losses = rows.map((t) => t.pnl).filter((p) => p <= 0);
  const days = breakdown(rows, (t) => t.day);
  const lost = -sum(losses);
  return {
    key: "all", trades: rows.length, wins: wins.length, pnl: sum(wins) - lost,
    winRate: rows.length ? (100 * wins.length) / rows.length : null,
    profitFactor: lost > 0 ? sum(wins) / lost : null,
    avgWin: wins.length ? sum(wins) / wins.length : null,
    avgLoss: losses.length ? -lost / losses.length : null,
    bestDay: days[0] ?? null,
    worstDay: days.at(-1) ?? null,
    greenDays: days.filter((d) => d.pnl > 0).length,
    redDays: days.filter((d) => d.pnl < 0).length,
  };
}

/** Every calendar day from the first trade to the last with its profit and the running total, so a quiet
 *  stretch reads as flat and not as nothing. */
export function history(rows: Trade[]): { day: string; pnl: number; total: number }[] {
  const by = byKey(breakdown(rows, (t) => t.day));
  const days = Object.keys(by).sort();
  const out: { day: string; pnl: number; total: number }[] = [];
  let total = 0;
  for (let d = days[0]; d && d <= days[days.length - 1]; d = shiftDay(d, 1)) {
    const pnl = by[d]?.pnl ?? 0;
    total += pnl;
    out.push({ day: d, pnl, total });
  }
  return out;
}

/** The days of a month (YYYY-MM) in Monday-first weeks; null pads the first and the last week. */
export function monthGrid(month: string): (string | null)[] {
  const [y, m] = month.split("-").map(Number);
  const lead = WEEKDAYS.indexOf(weekday(`${month}-01`));
  const days = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const cells: (string | null)[] = [...Array<null>(lead).fill(null), ...Array.from({ length: days }, (_, i) => `${month}-${String(i + 1).padStart(2, "0")}`)];
  while (cells.length % 7) cells.push(null);
  return cells;
}

export function shiftMonth(month: string, by: number): string {
  const [y, m] = month.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1 + by, 1)).toISOString().slice(0, 7);
}
