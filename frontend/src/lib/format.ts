// Number and time formatting, one way everywhere: Indian grouping, rupees.

type N = number | null | undefined;
const absent = (v: N): v is null | undefined => v === null || v === undefined || Number.isNaN(v);

export function price(v: N): string {
  return absent(v) ? "—" : v.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function num(v: N, digits = 2): string {
  return absent(v) ? "—" : v.toLocaleString("en-IN", { maximumFractionDigits: digits });
}

/** Whole rupees: "₹12,34,567". */
export function rupees(v: N): string {
  return absent(v) ? "—" : `${v <= -0.5 ? "−" : ""}₹${num(Math.abs(v), 0)}`;
}

/** Rupees made or lost: "+₹1,200", "−₹300". */
export function signedRupees(v: N): string {
  return `${!absent(v) && v >= 0.5 ? "+" : ""}${rupees(v)}`;
}

/** A length of time in seconds: "45m", "3h 10m", "2d 4h". */
export function duration(seconds: N): string {
  if (absent(seconds)) return "—";
  const m = Math.round(seconds / 60), h = Math.floor(m / 60);
  return m < 60 ? `${m}m` : h < 48 ? `${h}h ${m % 60}m` : `${Math.floor(h / 24)}d ${h % 24}h`;
}

/** An amount already in crore: "₹1,234 cr", with decimals only while it is small. */
export function crore(v: N): string {
  return absent(v) ? "—" : `${v < 0 ? "−" : ""}₹${num(Math.abs(v), Math.abs(v) < 10 ? 2 : 0)} cr`;
}

/** A count in lakh and crore: "12.4 L", "3.1 Cr". */
export function compact(v: N): string {
  if (absent(v)) return "—";
  const a = Math.abs(v), sign = v < 0 ? "−" : "";
  if (a >= 1e7) return `${sign}${num(a / 1e7, 2)} Cr`;
  if (a >= 1e5) return `${sign}${num(a / 1e5, 1)} L`;
  return `${sign}${num(a, 0)}`;
}

export function pct(v: N, digits = 1): string {
  return absent(v) ? "—" : `${v.toFixed(digits)}%`;
}

export function signedPct(v: N, digits = 2): string {
  return absent(v) ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(digits)}%`;
}

export function pnlClass(v: N): string {
  if (!v) return "text-muted-foreground";
  return v > 0 ? "text-profit" : "text-loss";
}

/** A calendar date from the backend ("2026-12-31"): "31 Dec 2026". Built in UTC, so no timezone moves it. */
export function day(v: string | null | undefined, year = true): string {
  if (!v) return "—";
  return new Date(`${v}T00:00:00Z`).toLocaleDateString("en-GB", { day: "2-digit", month: "short", ...(year && { year: "numeric" }), timeZone: "UTC" });
}

/** In Indian time, wherever the browser is. */
export function dateTime(ts: N): string {
  if (!ts) return "—";
  return new Date(ts * 1000).toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" });
}

/** Whether a price seen to move at `ts` can still be called live: the trader, too, takes one for old after two minutes. */
export function isFresh(ts: N): boolean {
  return !!ts && Date.now() / 1000 - ts < 120;
}

export function ago(ts: N): string {
  if (!ts) return "never";
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return `${Math.round(s)}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${(s / 3600).toFixed(1)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
}

export function until(ts: N): string {
  if (!ts) return "—";
  const s = ts - Date.now() / 1000;
  if (s <= 0) return "now";
  if (s < 60) return `in ${Math.round(s)}s`;
  if (s < 3600) return `in ${Math.round(s / 60)}m`;
  return `in ${(s / 3600).toFixed(1)}h`;
}

export function hours(h: N): string {
  if (absent(h)) return "—";
  if (h < 1) return `${Math.round(h * 60)}m`;
  if (h < 48) return `${h.toFixed(1)}h`;
  return `${(h / 24).toFixed(1)}d`;
}

export function titleCase(s: string): string {
  return s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}
