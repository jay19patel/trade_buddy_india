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
