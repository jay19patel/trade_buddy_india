/** The most units a trade can take: what the risk limit allows between entry and stop, and what the bucket has
 *  room for, whichever is less, in whole lots. */
export function maxUnits({ price, stop, risk, room, lot = 1 }: { price: number; stop: number | null; risk: number | null; room: number; lot?: number }): number {
  if (!(price > 0)) return 0;
  const byMoney = room / price;
  const gap = stop === null ? price : Math.abs(price - stop);
  const byRisk = risk !== null && gap > 0 ? risk / gap : Infinity;
  return Math.floor(Math.min(byMoney, byRisk) / lot + 1e-9) * lot;
}
