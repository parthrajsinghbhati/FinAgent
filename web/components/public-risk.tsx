"use client";

import { useState, type FormEvent } from "react";
import { calculateRisk, parsePriceCsv } from "@/lib/research-calculators";
import { RiskChart } from "@/components/risk-chart";

const maxFileBytes = 5 * 1024 * 1024;
const percent = (value: number | null) => value === null ? "—" : `${value.toFixed(2)}%`;

export function PublicRisk({ symbol }: { symbol: string }) {
  const [result, setResult] = useState<ReturnType<typeof calculateRisk>>();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setPending(true);
    setError("");
    setResult(undefined);
    try {
      const stockFile = data.get("stock");
      const benchmarkFile = data.get("benchmark");
      if (!(stockFile instanceof File) || !stockFile.size) throw new Error("Choose a stock-price CSV file.");
      if (stockFile.size > maxFileBytes || (benchmarkFile instanceof File && benchmarkFile.size > maxFileBytes)) {
        throw new Error("Each CSV must be 5 MB or smaller.");
      }
      const stock = parsePriceCsv(await stockFile.text(), symbol || undefined);
      if (!stock.adjusted && data.get("checked-actions") !== "on") {
        throw new Error("Use an Adjusted Close column or confirm that stock splits and bonus issues were handled for this period.");
      }
      const benchmark = benchmarkFile instanceof File && benchmarkFile.size ? parsePriceCsv(await benchmarkFile.text()) : undefined;
      setResult(calculateRisk(stock.points, benchmark?.points));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not read the price history.");
    } finally {
      setPending(false);
    }
  }

  return <section className="space-y-5" aria-label="Historical risk calculator">
    <details open className="rounded-lg border border-border bg-muted/30 p-4">
      <summary className="cursor-pointer font-semibold">Get a CSV from NSE</summary>
      <ol className="mt-3 list-decimal space-y-2 pl-5 text-sm">
        <li>Open <a className="font-medium text-primary hover:underline" href="https://www.nseindia.in/report-detail/eq_security" target="_blank" rel="noreferrer">NSE Security-wise Archives (Equities)</a>. Select {symbol || "the company ticker"}, choose the regular equity trading series (usually EQ), and use dates covering at least one month of trading.</li>
        <li>Run the search and choose <strong>Download (.csv)</strong>. Keep the Date and Close Price columns, and verify that splits and bonus issues are adjusted or outside the date range.</li>
        <li>For beta, also download the <a className="font-medium text-primary hover:underline" href="https://www.niftyindices.com/reports/historical-data" target="_blank" rel="noreferrer">Nifty 50 historical index CSV</a> for the same dates. Use the price index if your stock file excludes dividends.</li>
      </ol>
      <p className="mt-3 text-sm text-muted-foreground">Use files you have permission to analyze. This form reads the files on your device and keeps them out of FinAgent’s server and database.</p>
    </details>
    <form onSubmit={submit} className="space-y-4 rounded-lg border border-border p-4" onChange={() => { setResult(undefined); setError(""); }}>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="text-sm font-medium">Stock price CSV
          <input className="mt-2 block max-w-full text-sm" type="file" name="stock" accept=".csv,text/csv" required disabled={pending} />
        </label>
        <label className="text-sm font-medium">Benchmark CSV (optional)
          <input className="mt-2 block max-w-full text-sm" type="file" name="benchmark" accept=".csv,text/csv" disabled={pending} />
        </label>
      </div>
      <p className="text-sm text-muted-foreground">Supported columns include Date and Close, Close Price, or Adjusted Close. Use one ticker and trading series per file, with one row per trading day.</p>
      <label className="flex max-w-2xl items-start gap-2 text-sm"><input className="mt-1" type="checkbox" name="checked-actions" disabled={pending} />I checked that these stock prices account for splits and bonus issues or that none occurred during the period.</label>
      <button disabled={pending} className="rounded-md bg-primary px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">{pending ? "Reading CSV…" : "Calculate risk"}</button>
    </form>
    {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    {result && <section className="space-y-3 rounded-lg border border-border p-4" aria-labelledby="public-risk-result">
      <h2 id="public-risk-result" className="text-lg font-semibold">Historical risk · {result.start} to {result.end}</h2>
      <dl className="grid gap-3 text-sm sm:grid-cols-4">
        <div><dt>Period return</dt><dd className="font-semibold tabular-nums">{percent(result.periodReturn)}</dd></div>
        <div><dt>Largest drop from a peak</dt><dd className="font-semibold tabular-nums">{percent(result.drawdown)}</dd></div>
        <div><dt>Annualized volatility</dt><dd className="font-semibold tabular-nums">{percent(result.volatility)}</dd></div>
        <div><dt>Beta vs uploaded benchmark</dt><dd className="font-semibold tabular-nums">{result.beta === null ? "—" : result.beta.toFixed(2)}</dd></div>
      </dl>
      <p className="text-sm text-muted-foreground">{result.returns} daily returns. Volatility and beta require at least 20 returns. Beta uses returns with matching start and end dates{result.paired ? ` (${result.paired} matched)` : ""} and a benchmark with variable returns.</p>
      <RiskChart points={result.path} series={[{ key: "primary", label: symbol || "Stock" }]} />
    </section>}
  </section>;
}
