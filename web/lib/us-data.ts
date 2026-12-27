import "server-only";

import { unstable_cache } from "next/cache";
import { extractFinancials, type SecFacts, type SecSubmissions } from "@/lib/sec-financials";
import { tickerPattern } from "@/lib/us-catalog";

const SEC = "https://data.sec.gov";
const MARKET_DATA = process.env.US_MARKET_DATA_URL ?? "https://github.com/parthrajsinghbhati/FinAgent/releases/download/us-market-data";
const SEC_USER_AGENT = process.env.SEC_USER_AGENT?.trim() || "FinAgent Delta parthrajsinghbhati@gmail.com";

let nextSecRequest = 0;

async function secJson<T>(path: string): Promise<T> {
  // Space uncached requests within each server instance. The data cache shares normalized results.
  const now = Date.now();
  const start = Math.max(now, nextSecRequest);
  nextSecRequest = start + 250;
  await new Promise(resolve => setTimeout(resolve, start - now));
  const response = await fetch(`${SEC}${path}`, {
    headers: { "User-Agent": SEC_USER_AGENT, Accept: "application/json" },
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(12_000),
  });
  if (!response.ok) throw new Error(`SEC returned HTTP ${response.status}`);
  return response.json();
}

export const getFinancials = unstable_cache(async (cik: number) => {
  const padded = String(cik).padStart(10, "0");
  const [facts, submission] = await Promise.allSettled([
    secJson<SecFacts>(`/api/xbrl/companyfacts/CIK${padded}.json`),
    secJson<SecSubmissions>(`/submissions/CIK${padded}.json`),
  ]);
  if (submission.status === "rejected") throw submission.reason;
  if (facts.status === "rejected") {
    if (!submission.value.filings.recent.form.some(form => form === "10-K" || form === "10-Q")) {
      return { periods: [], financialSector: false };
    }
    throw facts.reason;
  }
  return extractFinancials(cik, facts.value, submission.value);
}, ["sec-company-financials-v1"], { revalidate: 21_600 });

type MarketSnapshot = { dates: string[]; series: Record<string, (number | null)[]> };

export async function getMarketPrices(ticker: string, since: string) {
  if (!tickerPattern.test(ticker) || !/^\d{4}-\d{2}-\d{2}$/.test(since)) throw new Error("Invalid price query");
  const symbol = ticker.replace("-", ".");
  const response = await fetch(`${MARKET_DATA}/market-${symbol[0]}.json`, {
    next: { revalidate: 3600 },
    signal: AbortSignal.timeout(10_000),
  });
  if (!response.ok) throw new Error(`Price feed returned HTTP ${response.status}`);
  const snapshot: MarketSnapshot = await response.json();
  if (!Array.isArray(snapshot.dates) || !snapshot.series || typeof snapshot.series !== "object") {
    throw new Error("Invalid market price snapshot");
  }
  const values = Object.hasOwn(snapshot.series, symbol) ? snapshot.series[symbol] : undefined;
  if (values === undefined) return [];
  if (!Array.isArray(values) || values.length !== snapshot.dates.length) throw new Error("Invalid market price series");
  return snapshot.dates.flatMap((date, index) => {
    const price = values[index];
    return date >= since && typeof price === "number" && Number.isFinite(price) && price > 0 ? [{ date, price }] : [];
  });
}
