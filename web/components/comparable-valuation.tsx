import { ArrowUpRight } from "lucide-react";
import { formatAmount } from "@/lib/financial-history";

type Source = {
  row_label: string;
  value: string;
  raw_value: string;
  scale: string;
  period_start: string | null;
  period_end: string;
  official_url: string;
  locator: string;
  provider: string;
  revision_id?: number;
};

export type ValueRow = {
  key?: string;
  label: string;
  scale: string;
  value: string | null;
  formula: string;
  inputs: Source[];
  gap?: string | null;
};

type Subject = {
  issuer_id: string;
  symbol: string;
  name: string;
  industry: string | null;
  scope?: string | null;
  basis?: string | null;
  share_count_date: string | null;
  rows: ValueRow[];
};

export type ComparableReport = {
  primary: Subject;
  peer: Subject | null;
  price_date: string | null;
  price_source: string | null;
  latest_eligible_date: string;
  research_delay_days: number;
  period_end: string;
  implied_prices: ValueRow[];
  peer_gap: string | null;
};

function formatMetric(value: string | null, scale: string) {
  if (value === null) return "—";
  if (scale === "multiple") return `${Number(value).toFixed(2)}×`;
  if (scale === "shares") return Number(value).toLocaleString("en-IN", { maximumFractionDigits: 0 });
  if (scale === "per_share") return `₹${Number(value).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  return formatAmount(value, scale);
}

function SubjectHeading({ subject }: { subject: Subject }) {
  return (
    <th scope="col" className="px-4 py-3">
      {subject.symbol}
      {subject.basis && <span className="mt-1 block font-normal text-muted-foreground">{subject.scope} · {subject.basis}</span>}
      {subject.share_count_date && <span className="mt-1 block font-normal text-muted-foreground">Shares as of {subject.share_count_date}</span>}
    </th>
  );
}

export function MetricValue({ row }: { row?: ValueRow }) {
  if (!row) return <span className="text-muted-foreground">—</span>;
  return (
    <div>
      <p className="font-semibold tabular-nums">{formatMetric(row.value, row.scale)}</p>
      {row.gap && <p className="mt-1 text-xs text-amber-800">{row.gap}</p>}
      {!!row.inputs.length && (
        <details className="mt-1">
          <summary className="cursor-pointer text-xs font-medium text-primary">Calculation and evidence</summary>
          <p className="my-2 text-xs">{row.formula}</p>
          <div className="space-y-2">{row.inputs.map((source, i) => (
            <div key={`${source.official_url}:${source.locator}:${i}`} className="rounded-md border border-border bg-background p-2 text-xs">
              <div className="flex flex-wrap justify-between gap-2">
                <span className="font-medium">{source.row_label} · {formatMetric(source.value, source.scale)}</span>
                <a href={source.official_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium text-primary hover:underline">
                  {source.provider === "nse_market" ? "NSE closing archive" : source.provider === "nse" ? "NSE filing" : "SEC filing"} <ArrowUpRight size={12} />
                </a>
              </div>
              <p className="mt-1 text-muted-foreground">{source.period_start ? `${source.period_start} – ${source.period_end}` : `As at ${source.period_end}`}</p>
              <p className="mt-1 break-all text-muted-foreground">{source.locator}{source.revision_id ? ` · revision ${source.revision_id}` : ""} · original {source.raw_value}</p>
            </div>
          ))}</div>
        </details>
      )}
    </div>
  );
}

const comparisonMetrics = [
  { key: "pe", label: "Price to earnings", context: "Price paid per ₹1 of trailing profit" },
  { key: "pb", label: "Price to book", context: "Price paid per ₹1 of reported equity" },
  { key: "ev_ebitda", label: "Enterprise value to EBITDA", context: "Business value per ₹1 of estimated operating earnings before interest, taxes and depreciation" },
];

function PeerValuationSummary({ primary, peer }: { primary: Subject; peer: Subject }) {
  const pairs = comparisonMetrics.flatMap((metric) => {
    const left = primary.rows.find((row) => row.key === metric.key)?.value;
    const right = peer.rows.find((row) => row.key === metric.key)?.value;
    return left && right && Number.isFinite(Number(left)) && Number.isFinite(Number(right)) && Number(right) > 0
      ? [{ ...metric, left, right }] : [];
  });
  if (!pairs.length) return null;
  return (
    <section className="mt-4 rounded-xl border border-border bg-muted/30 p-4 sm:p-5" aria-labelledby="peer-valuation-summary">
      <h4 id="peer-valuation-summary" className="font-semibold">How the two valuations compare</h4>
      <dl className="mt-3 grid gap-3 lg:grid-cols-3">
        {pairs.map(({ key, label, context, left, right }) => {
          const change = (Number(left) / Number(right) - 1) * 100;
          const rounded = Math.round(Math.abs(change) * 10) / 10;
          return <div className="rounded-lg border border-border bg-card p-3" key={key}>
            <dt className="text-sm font-medium">{label}</dt>
            <dd className="mt-1 text-xs text-muted-foreground">{context}</dd>
            <dd className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-sm tabular-nums">
              <strong>{primary.symbol} {formatMetric(left, "multiple")}</strong><span>{peer.symbol} {formatMetric(right, "multiple")}</span>
            </dd>
            <dd className="mt-1 text-sm font-medium">{rounded ? `${primary.symbol} is ${rounded}% ${change > 0 ? "higher" : "lower"} on this measure.` : "The two multiples are about the same."}</dd>
          </div>;
        })}
      </dl>
      <p className="mt-3 text-sm text-muted-foreground">A lower multiple can reflect a lower price for the same financial measure. Check growth, debt, margins, and business mix before interpreting the difference.</p>
    </section>
  );
}

export function ComparableValuation({ report, error, selectedUrl, query, selected, periodStart, periodEnd, peerId }: {
  report?: ComparableReport;
  error?: boolean;
  selectedUrl: string;
  query: string;
  selected: string;
  periodStart: string;
  periodEnd: string;
  peerId?: string;
}) {
  if (!report) return <p role="status" className="mt-5 rounded-lg border border-border p-4 text-sm">{error ? "Comparable valuation is temporarily unavailable. Check the historical price date and financial period." : "Select a company and reporting period."}</p>;
  const peerRows = new Map(report.peer?.rows.map(row => [row.key, row]));
  return (
    <section className="mt-6" aria-labelledby="comps-heading">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 id="comps-heading" className="text-xl font-semibold">Comparable company valuation</h3>
          <p className="mt-1 text-sm text-muted-foreground">Financials through {report.period_end} · historical NSE close {report.price_date ?? "unavailable"}</p>
        </div>
        <form className="flex flex-wrap items-end gap-2" method="get">
          <input type="hidden" name="q" value={query} />
          <input type="hidden" name="issuer" value={selected} />
          <input type="hidden" name="quarter" value={periodEnd} />
          <input type="hidden" name="start" value={periodStart} />
          <input type="hidden" name="view" value="valuation" />
          {peerId && <input type="hidden" name="peer" value={peerId} />}
          <label className="text-xs font-medium">Historical price date
            <input name="price_date" type="date" max={report.latest_eligible_date} defaultValue={report.price_date ?? report.latest_eligible_date} className="mt-1 block rounded-md border border-border bg-background px-2 py-2 text-sm" />
          </label>
          <button className="rounded-md bg-primary px-3 py-2 text-sm font-semibold text-white">Apply</button>
        </form>
      </div>
      <p className="mt-3 rounded-lg border border-border bg-muted p-3 text-xs text-muted-foreground">
        Educational research prices are delayed at least {report.research_delay_days} days. Prices are closing snapshots, and share counts are taken from the latest eligible aggregate filing. Enterprise value and operating EBITDA use the displayed proxy definitions; debt excludes separately reported leases.
      </p>
      {!report.peer && <p className="mt-3 text-sm text-muted-foreground">Choose a comparable company from the <a href={`${selectedUrl}&view=peer`} className="font-medium text-primary hover:underline">Peer tab</a> to calculate indicative relative valuations.</p>}
      {report.peer_gap && <p role="status" className="mt-3 text-sm text-amber-800">{report.peer_gap}</p>}
      {report.peer && report.price_date && !report.peer_gap && <PeerValuationSummary primary={report.primary} peer={report.peer} />}
      <div className="mt-4 overflow-x-auto rounded-lg border border-border">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-border bg-muted text-xs">
              <th scope="col" className="px-4 py-3">Metric</th>
              <SubjectHeading subject={report.primary} />
              {report.peer && <SubjectHeading subject={report.peer} />}
            </tr>
          </thead>
          <tbody>{report.primary.rows.map(row => (
            <tr key={row.key} className="align-top border-b border-border last:border-b-0">
              <th scope="row" className="px-4 py-3 font-medium">{row.label}</th>
              <td className="min-w-36 px-4 py-3"><MetricValue row={row} /></td>
              {report.peer && <td className="min-w-36 px-4 py-3"><MetricValue row={peerRows.get(row.key)} /></td>}
            </tr>
          ))}</tbody>
        </table>
      </div>
      {report.implied_prices.length > 0 && (
        <section className="mt-6 rounded-xl border border-border p-4">
          <h4 className="font-semibold">Indicative single-peer implied values · {report.primary.symbol}</h4>
          <p className="mt-1 text-sm text-muted-foreground">Illustrative relative valuations using {report.peer?.symbol}&apos;s reported multiples. One peer is a limited benchmark; growth, risk and business mix may differ.</p>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            {report.implied_prices.map(row => <article className="rounded-lg border border-border p-3" key={row.label}>
              <p className="mb-1 text-xs font-medium text-muted-foreground">{row.label}</p><MetricValue row={row} />
            </article>)}
          </div>
        </section>
      )}
    </section>
  );
}
