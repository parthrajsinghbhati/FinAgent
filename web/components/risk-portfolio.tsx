import Link from "next/link";
import { CompanySearch, type Issuer } from "@/components/company-search";
import { RiskChart, type RiskSeriesKey } from "@/components/risk-chart";

type Metrics = {
  period_return: number;
  volatility: number;
  beta: number | null;
  max_drawdown: number;
  sharpe: number | null;
};
type Archive = { official_url: string; raw_value: string; locator: string; content_hash: string };
type Action = { symbol: string; date: string; subject: string; factor: string | null; treatment: string; locator: string };

export type RiskReport = {
  primary_symbol: string;
  peer_symbol: string | null;
  benchmark: string;
  latest_eligible_date: string;
  earliest_date: string;
  requested_start: string;
  requested_end: string;
  actual_start: string | null;
  actual_end: string | null;
  observations: number;
  window_days: number;
  risk_free_rate: string;
  primary_weight: string;
  series: ({ key: RiskSeriesKey; label: string } & Metrics)[];
  path: ({ date: string } & Partial<Record<RiskSeriesKey, number>>)[];
  sources: { date: string; primary: Archive; peer: Archive | null; benchmark: Archive }[];
  actions: Action[];
  action_sources: { symbol: string; official_url: string; content_hash: string }[];
  correlation: number | null;
  warnings: string[];
  gap: string | null;
};

export type RiskInputs = { risk_end?: string; risk_days?: string; risk_weight?: string; risk_rate?: string };

const metrics = [
  ["period_return", "Period price return", "%"],
  ["volatility", "Annualized volatility", "%"],
  ["beta", "Beta vs Nifty 50", ""],
  ["max_drawdown", "Maximum drawdown", "%"],
  ["sharpe", "Annualized Sharpe", ""],
] as const;

const format = (value: number | null, suffix = "") => value === null ? "—" : `${value.toFixed(2)}${suffix}`;

function ArchiveLink({ item }: { item: Archive | null }) {
  if (!item) return <span>—</span>;
  return (
    <a href={item.official_url} target="_blank" rel="noreferrer"
      title={`${item.locator} · SHA-256 ${item.content_hash}`}
      className="font-medium text-primary hover:underline">{item.raw_value}</a>
  );
}

export function RiskPortfolio({ report, error, issuer, query, peerId, baseUrl, inputs, period, periodStart }: {
  report?: RiskReport;
  error?: string;
  issuer: Issuer;
  query: string;
  peerId?: string;
  baseUrl: string;
  inputs: RiskInputs;
  period?: string;
  periodStart?: string;
}) {
  const series = report?.series ?? [];
  const primary = series.find(row => row.key === "primary");
  const benchmark = series.find(row => row.key === "benchmark");
  const withPeer = series.some(row => row.key === "peer");
  const weight = report?.primary_weight ?? inputs.risk_weight ?? "50";
  return (
    <section className="mt-6 space-y-5" aria-labelledby="risk-heading">
      <header>
        <h3 id="risk-heading" className="text-xl font-semibold">Market risk and portfolio</h3>
        <p className="mt-1 text-sm text-muted-foreground">NSE daily price returns against the Nifty 50 price index. Cash dividends are excluded from returns.</p>
      </header>
      {primary && benchmark && (
        <section className="rounded-xl border border-border bg-muted/30 p-4 sm:p-5" aria-labelledby="risk-summary-heading">
          <h4 id="risk-summary-heading" className="font-semibold">What the historical risk shows</h4>
          <dl className="mt-3 grid gap-2 text-sm sm:grid-cols-3">
            <div className="rounded-lg border border-border bg-card p-3"><dt className="font-medium">Price return</dt>
              <dd className="mt-1 tabular-nums">{format(primary.period_return, "%")} vs {format(benchmark.period_return, "%")} for {report?.benchmark}</dd></div>
            <div className="rounded-lg border border-border bg-card p-3"><dt className="font-medium">Largest drop from a peak</dt>
              <dd className="mt-1 tabular-nums">{format(Math.abs(primary.max_drawdown), "%")} vs {format(Math.abs(benchmark.max_drawdown), "%")} for {report?.benchmark}</dd></div>
            <div className="rounded-lg border border-border bg-card p-3"><dt className="font-medium">Price swings</dt>
              <dd className="mt-1 tabular-nums">{format(primary.volatility, "%")} vs {format(benchmark.volatility, "%")} annualized</dd></div>
          </dl>
          <p className="mt-3 text-sm text-muted-foreground">These figures use the same {report?.observations} daily returns. Try the longer window to see how much the comparison depends on the dates.</p>
        </section>
      )}
      <div className="rounded-lg border border-border p-4">
        <p className="text-sm font-semibold">Portfolio stocks</p>
        <p className="mt-1 text-sm text-muted-foreground">{issuer.nse_symbol}{report?.peer_symbol ? ` and ${report.peer_symbol}` : " · add a second stock to simulate a portfolio"}</p>
        <CompanySearch key={peerId ?? issuer.id} initialQuery={report?.peer_symbol ?? ""} initialResults={[]}
          peerContext={{ baseUrl, primaryIssuerId: issuer.id, industry: null }} />
        {peerId && <Link href={baseUrl} prefetch={false} className="mt-3 inline-block text-xs font-medium text-primary hover:underline">Remove second stock</Link>}
        <form method="get" className="mt-4">
          <input type="hidden" name="q" value={query} />
          <input type="hidden" name="issuer" value={issuer.id} />
          <input type="hidden" name="view" value="risk" />
          {period && <input type="hidden" name="quarter" value={period} />}
          {periodStart && <input type="hidden" name="start" value={periodStart} />}
          {peerId && <input type="hidden" name="peer" value={peerId} />}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <label className="text-xs font-medium">Window end
              <input type="date" name="risk_end" max={report?.latest_eligible_date} defaultValue={report?.requested_end ?? inputs.risk_end}
                className="mt-1 block w-full rounded-md border border-border bg-background px-2 py-2 text-sm" />
            </label>
            <label className="text-xs font-medium">Calendar window
              <select name="risk_days" defaultValue={report?.window_days ?? inputs.risk_days ?? "45"}
                className="mt-1 block w-full rounded-md border border-border bg-background px-2 py-2 text-sm">
                <option value="45">45 days</option><option value="90">90 days</option>
              </select>
            </label>
            <label className="text-xs font-medium">Annual risk-free rate (%)
              <input type="number" name="risk_rate" min="0" max="25" step="0.0001" required defaultValue={report?.risk_free_rate ?? inputs.risk_rate ?? "6.5"}
                className="mt-1 block w-full rounded-md border border-border bg-background px-2 py-2 text-sm" />
            </label>
            {peerId && <label className="text-xs font-medium">{issuer.nse_symbol} weight (%)
              <input type="number" name="risk_weight" min="0" max="100" step="0.0001" required defaultValue={weight}
                className="mt-1 block w-full rounded-md border border-border bg-background px-2 py-2 text-sm" />
            </label>}
          </div>
          <button className="mt-4 rounded-md bg-primary px-4 py-2 text-sm font-semibold text-white">Calculate risk</button>
          <p className="mt-2 text-xs text-muted-foreground">Prices are at least 30 days old. The risk-free rate is an editable scenario assumption.</p>
        </form>
      </div>
      {(error || report?.gap) && <p role="status" className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">{error ?? report?.gap}</p>}
      {!!report?.warnings.length && <ul className="list-disc space-y-1 pl-5 text-sm text-amber-900">{report.warnings.map(item => <li key={item}>{item}</li>)}</ul>}
      {report && !!series.length && (
        <>
          <div className="rounded-lg border border-border p-4">
            <h4 className="font-semibold">Indexed performance</h4>
            <p className="mb-3 mt-1 text-sm text-muted-foreground">{report.actual_start} to {report.actual_end} · {report.observations} daily returns · starting value 100</p>
            <RiskChart points={report.path} series={series} />
          </div>
          <div className="overflow-x-auto rounded-lg border border-border">
            <table className="w-full text-left text-sm">
              <caption className="sr-only">Historical market risk and returns</caption>
              <thead className="bg-muted"><tr><th scope="col" className="p-3">Metric</th>{series.map(item => <th scope="col" key={item.key} className="p-3">{item.label}</th>)}</tr></thead>
              <tbody>{metrics.map(([key, label, suffix]) => <tr key={key} className="border-t border-border">
                <th scope="row" className="p-3 font-medium">{label}</th>
                {series.map(item => <td key={item.key} className="p-3 tabular-nums">{format(item[key], suffix)}</td>)}
              </tr>)}</tbody>
            </table>
          </div>
          {withPeer && <p className="text-sm text-muted-foreground">
            Stock return correlation {format(report.correlation)} · {weight}% {report.primary_symbol} and {Number((100 - Number(weight)).toFixed(4))}% {report.peer_symbol}. The portfolio restores those weights daily and excludes fees, taxes and transaction costs.
          </p>}
          <details className="rounded-lg border border-border p-4 text-sm">
            <summary className="cursor-pointer font-semibold">Calculation and market evidence</summary>
            <p className="my-3 text-muted-foreground">Period returns compound the daily moves. Volatility and Sharpe use daily sample volatility and 252 trading days per year. Beta divides return covariance by benchmark variance. Drawdown is the largest percentage drop from a previous peak.</p>
            <p className="my-3 text-muted-foreground">Verified split and bonus ratios adjust daily price relatives. Corporate actions the app cannot reconcile shorten the window. All series use the same consecutive exchange sessions.</p>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <caption className="sr-only">Daily closing prices with links to official NSE archives</caption>
                <thead className="bg-muted"><tr><th scope="col" className="p-2">Date</th><th scope="col" className="p-2">{report.primary_symbol}</th>{withPeer && <th scope="col" className="p-2">{report.peer_symbol}</th>}<th scope="col" className="p-2">{report.benchmark}</th></tr></thead>
                <tbody>{report.sources.map(item => <tr key={item.date} className="border-t border-border">
                  <th scope="row" className="whitespace-nowrap p-2 font-medium">{item.date}</th>
                  <td className="p-2"><ArchiveLink item={item.primary} /></td>
                  {withPeer && <td className="p-2"><ArchiveLink item={item.peer} /></td>}
                  <td className="p-2"><ArchiveLink item={item.benchmark} /></td>
                </tr>)}</tbody>
              </table>
            </div>
          </details>
        </>
      )}
      {!!report?.action_sources.length && (
        <details className="rounded-lg border border-border p-4 text-sm">
          <summary className="cursor-pointer font-semibold">Corporate actions checked</summary>
          <ul className="mt-3 space-y-1 text-xs">{report.action_sources.map(source => <li key={source.symbol}>
            <a href={source.official_url} target="_blank" rel="noreferrer" title={`SHA-256 ${source.content_hash}`}
              className="font-medium text-primary hover:underline">{source.symbol} NSE corporate-action history</a>
          </li>)}</ul>
          {report.actions.length ? <ul className="mt-3 list-disc space-y-2 pl-5 text-xs">{report.actions.map(item => <li key={`${item.symbol}:${item.locator}`}>
            {item.date} · {item.symbol} · {item.subject} · {item.treatment}{item.factor && item.factor !== "1" ? ` ×${item.factor}` : ""}
          </li>)}</ul> : <p className="mt-3 text-xs text-muted-foreground">No matching EQ actions in the requested window.</p>}
        </details>
      )}
    </section>
  );
}
