import type { PricePoint } from "./research-calculators.ts";

export const marketSource = "https://www.dolthub.com/repositories/post-no-preference/stocks";
export const marketLicense = "https://creativecommons.org/licenses/by-sa/4.0/";
export const benchmarkTicker = "SPY";

export type MarketRow = {
  act_symbol: string;
  date: string;
  close: string | null;
  to_factor: string | null;
  for_factor: string | null;
};

export function splitAdjustedPrices(rows: MarketRow[], symbol: string): PricePoint[] {
  const sorted = rows.filter(row => row.act_symbol === symbol).sort((a, b) => b.date.localeCompare(a.date) || Number(a.close === null) - Number(b.close === null));
  const prices: PricePoint[] = [];
  let factor = 1;
  for (const row of sorted) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(row.date)) throw new Error("Invalid price date");
    const close = Number(row.close);
    if (close > 0 && Number.isFinite(close)) prices.push({ date: row.date, price: close / factor });
    if (row.to_factor !== null || row.for_factor !== null) {
      const split = Number(row.to_factor) / Number(row.for_factor);
      if (!Number.isFinite(split) || split <= 0) throw new Error("Invalid split ratio");
      factor *= split;
    }
  }
  return prices.reverse();
}
