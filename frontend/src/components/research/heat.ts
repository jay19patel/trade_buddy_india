/** A heatmap cell's fill: `a` above zero, `b` below, stronger towards `max`. Capped at 45% so the text on it stays readable. */
export function heat(value: number | null | undefined, max: number, a = "var(--profit)", b = "var(--loss)"): string | undefined {
  if (!value || !max) return undefined;
  const strength = Math.round(45 * Math.min(1, Math.abs(value) / max));
  return `color-mix(in srgb, ${value > 0 ? a : b} ${strength}%, transparent)`;
}

/** Longs as a share of all open contracts, in percent. */
export function longShare(long: number, short: number): number | null {
  return long + short ? (100 * long) / (long + short) : null;
}

/** How a group of stocks moved together, in percent: what they are worth now over what they were worth then. */
export function groupMove(stocks: { mcap: number | null; move: number | null }[]): number | null {
  let now = 0, then = 0;
  for (const { mcap, move } of stocks) {
    if (!mcap || move === null || move <= -100) continue;
    now += mcap;
    then += mcap / (1 + move / 100);
  }
  return then ? 100 * (now / then - 1) : null;
}
