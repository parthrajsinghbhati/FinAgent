import { ArrowUpRight } from "lucide-react";
import { formatAmount } from "@/lib/financial-history";

type StatementFact = {
  metric: string;
  value: string;
  scale: string;
  period_start: string | null;
  period_end: string;
  raw_value: string;
  row_label: string;
  locator: string;
  official_url: string;
  provider: string;
  revision_id: number;
  basis: string;
  scope: string;
};

type Ratio = {
  label: string;
  category: string;
  value: string | null;
  scale: string;
  formula: string;
  period_start: string | null;
  period_end: string;
  inputs: StatementFact[];
  gap: string | null;
};

export type FundamentalsReport = {
  issuer_id: string;
  symbol: string;
  name: string;
  scope: string | null;
  basis: string | null;
  selected_period: { period_start: string; period_end: string };
  cash_flow_period_start: string | null;
  return_period_start: string;
  statements: Record<"income" | "balance" | "cash_flow", StatementFact[]>;
  ratios: Ratio[];
  verified_ratio_count: number;
  statement_coverage: number;
};

const sections = { income: "Income statement", balance: "Balance sheet", cash_flow: "Cash flow statement" } as const;

function period(start: string | null, end: string) {
  return start ? `${start} – ${end}` : `As at ${end}`;
}

function formatRatio(value: string | null, scale: string) {
  if (value === null) return "—";
  if (scale === "multiple") return `${Number(value).toFixed(2)}×`;
  if (scale === "days") return `${Number(value).toFixed(1)} days`;
  return formatAmount(value, scale);
}

function Citation({ fact }: { fact: StatementFact }) {
  return (
    <div className="rounded-md border border-border bg-background p-2 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium">{fact.row_label} · {formatAmount(fact.value, fact.scale)}</span>
        <a className="inline-flex items-center gap-1 font-medium text-primary hover:underline" href={fact.official_url} target="_blank" rel="noreferrer">
          {fact.provider === "nse" ? "NSE" : "SEC"} filing <ArrowUpRight size={12} />
        </a>
      </div>
      <p className="mt-1 text-muted-foreground">{period(fact.period_start, fact.period_end)} · {fact.scope} · {fact.basis}</p>
      <p className="mt-1 break-all text-muted-foreground">{fact.locator} · revision {fact.revision_id} · original value {fact.raw_value}</p>
    </div>
  );
}

function RatioValue({ item }: { item?: Ratio }) {
  if (!item) return <span className="text-muted-foreground">—</span>;
  return (
    <div>
      <p className="font-semibold tabular-nums">{formatRatio(item.value, item.scale)}</p>
      <p className="text-xs text-muted-foreground">{period(item.period_start, item.period_end)}</p>
      {item.gap && <p className="mt-0.5 text-xs text-amber-800">{item.gap.replaceAll("_", " ")}</p>}
      {item.inputs.length > 0 && (
        <details className="mt-1">
          <summary className="cursor-pointer text-xs font-medium text-primary">Calculation and evidence</summary>
          <p className="my-2 text-xs">{item.formula}</p>
          <div className="space-y-2">{item.inputs.map((fact, index) => <Citation key={`${fact.revision_id}:${fact.locator}:${index}`} fact={fact} />)}</div>
        </details>
      )}
    </div>
  );
}

function StatementTables({ report }: { report: FundamentalsReport }) {
  return (
    <div className="mt-5 space-y-3">
      <h4 className="font-semibold">{report.symbol} source statements</h4>
      {(Object.keys(sections) as (keyof typeof sections)[]).map((key) => (
        <details className="rounded-lg border border-border p-4" key={key} open={key === "income" && report.statements[key].length > 0}>
          <summary className="cursor-pointer font-medium">{sections[key]} <span className="ml-2 text-xs text-muted-foreground">{report.statements[key].length} reported lines</span></summary>
          {report.statements[key].length ? (
            <div className="mt-3 space-y-2">
              {report.statements[key].map((fact) => <Citation key={`${fact.metric}:${fact.locator}`} fact={fact} />)}
            </div>
          ) : <p className="mt-3 text-sm text-muted-foreground">No verified statement for this reporting date.</p>}
        </details>
      ))}
    </div>
  );
}

export function FinancialFundamentals({ report, peer, error, peerError }: {
  report?: FundamentalsReport;
  peer?: FundamentalsReport;
  error: boolean;
  peerError: boolean;
}) {
  if (!report) return <p role="status" className="mt-5 rounded-lg border border-border p-4 text-sm">{error ? "Financial statement analysis is temporarily unavailable." : "Select a reporting period."}</p>;
  const peerRows = new Map(peer?.ratios.map((item) => [item.label, item]));
  const categories = [...new Set(report.ratios.map((item) => item.category))];
  return (
    <section className="mt-6" aria-labelledby="fundamentals-heading">
      <h3 id="fundamentals-heading" className="text-xl font-semibold">Financial statements &amp; ratios</h3>
      <p className="mt-1 text-sm text-muted-foreground">{report.symbol} · {[report.scope, report.basis].filter(Boolean).join(" ")} · {report.statement_coverage}/3 statements, {report.verified_ratio_count}/{report.ratios.length} calculated indicators{peer && ` · ${peer.symbol} (${[peer.scope, peer.basis].filter(Boolean).join(" ") || "unavailable"}) ${peer.statement_coverage}/3 statements, ${peer.verified_ratio_count}/${peer.ratios.length} calculated indicators`}</p>
      <p className="mt-2 text-xs text-muted-foreground">Returns and turnover are for their displayed period. Cash flow uses the reported duration. Operating profit and cash after net capital expenditure are labeled calculation proxies.</p>
      {peer && (report.scope !== peer.scope || report.basis !== peer.basis) && <p className="mt-3 text-sm text-amber-800">The companies use different reporting scopes or statement formats. Review their indicators independently.</p>}
      {peerError && <p className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">Peer fundamentals unavailable for the selected dates.</p>}
      <StatementTables report={report} />
      {peer && <StatementTables report={peer} />}
      {categories.map((category) => (
        <div key={category} className="mt-5 overflow-hidden rounded-lg border border-border">
          <h4 className="border-b border-border bg-muted px-4 py-3 font-semibold">{category}</h4>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead><tr className="border-b border-border text-xs text-muted-foreground"><th className="px-4 py-2">Indicator</th><th className="px-4 py-2">{report.symbol}</th>{peer && <th className="px-4 py-2">{peer.symbol}</th>}</tr></thead>
              <tbody>{report.ratios.filter((item) => item.category === category).map((item) => (
                <tr className="border-b border-border last:border-b-0 align-top" key={item.label}>
                  <th scope="row" className="max-w-48 px-4 py-3 text-sm font-medium">{item.label}</th>
                  <td className="min-w-40 px-4 py-3"><RatioValue item={item} /></td>
                  {peer && <td className="min-w-40 px-4 py-3"><RatioValue item={peerRows.get(item.label)} /></td>}
                </tr>
              ))}</tbody>
            </table>
          </div>
        </div>
      ))}
    </section>
  );
}
