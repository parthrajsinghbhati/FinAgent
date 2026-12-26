import Link from "next/link";
import { MetricValue, type ValueRow } from "@/components/comparable-valuation";
import { formatAmount } from "@/lib/financial-history";

export const dcfFields = [
  { key: "forecast_growth", label: "Annual cash flow growth (%)", initial: "7", min: -30, max: 35 },
  { key: "terminal_growth", label: "Terminal growth (%)", initial: "3", min: -2, max: 6 },
  { key: "risk_free", label: "Risk-free rate (%)", initial: "6.5", min: 0, max: 25 },
  { key: "beta", label: "Beta", initial: "1", min: 0, max: 5 },
  { key: "equity_premium", label: "Equity risk premium (%)", initial: "5.5", min: 0, max: 25 },
  { key: "cost_of_debt", label: "Pre-tax cost of debt (%)", initial: "8", min: 0, max: 40 },
  { key: "tax_rate", label: "Tax rate (%)", initial: "25", min: 0, max: 50 },
] as const;

type Field = (typeof dcfFields)[number]["key"];
export type DcfOverrides = Partial<Record<Field, string>>;

type Scenario = {
  forecast: { year: number; cash_flow: string; present_value: string }[];
  terminal_value: string;
  terminal_present_value: string;
  enterprise_value: string;
  equity_value: string;
  per_share: string;
  range_low: string;
  range_high: string;
  growth_columns: string[];
  sensitivity: { wacc: string; values: (string | null)[] }[];
};

export type DcfReport = {
  symbol: string;
  period_end: string;
  price_date: string | null;
  latest_eligible_date: string;
  assumptions: Record<Field, string>;
  cost_of_equity: string;
  after_tax_cost_of_debt: string;
  wacc: string | null;
  inputs: ValueRow[];
  scenario: Scenario | null;
  assessment: { label: string; text: string }[];
  gap: string | null;
};

const rupees = (value: string | null) => formatAmount(value, "per_share");
const crore = (value: string) => formatAmount(value, "crore");

function DcfSummary({ scenario, closing, closingDate }: { scenario: Scenario; closing?: string | null; closingDate?: string | null }) {
  const low = Number(scenario.range_low);
  const high = Number(scenario.range_high);
  const estimated = Number(scenario.per_share);
  const close = closing && Number.isFinite(Number(closing)) ? Number(closing) : undefined;
  const maximum = Math.max(high, close ?? 0, 1) * 1.05;
  const position = (value: number) => `${(value / maximum) * 100}%`;
  const relation = close === undefined ? null : close < low ? "below" : close > high ? "above" : "inside";
  return (
    <section className="rounded-xl border border-border bg-muted/30 p-4 sm:p-5" aria-labelledby="dcf-summary-heading">
      <h4 id="dcf-summary-heading" className="text-lg font-semibold">How the price compares with the model</h4>
      <dl className="mt-3 grid gap-2 text-sm sm:grid-cols-3">
        <div className="rounded-lg border border-border bg-card p-3"><dt className="text-muted-foreground">Base estimate</dt><dd className="mt-1 font-semibold tabular-nums">{rupees(scenario.per_share)}</dd></div>
        <div className="rounded-lg border border-border bg-card p-3"><dt className="text-muted-foreground">Range across scenarios</dt><dd className="mt-1 font-semibold tabular-nums">{rupees(scenario.range_low)} to {rupees(scenario.range_high)}</dd></div>
        <div className="rounded-lg border border-border bg-card p-3"><dt className="text-muted-foreground">Market close {closingDate}</dt><dd className="mt-1 font-semibold tabular-nums">{rupees(closing ?? null)}</dd></div>
      </dl>
      <div aria-hidden="true" className="relative mt-5 h-2 rounded-full bg-muted">
        <div className="absolute h-2 rounded-full bg-primary/30" style={{ left: position(low), width: position(high - low) }} />
        <div className="absolute -top-1 h-4 w-0.5 bg-primary" style={{ left: position(estimated) }} />
        {close !== undefined && <div className="absolute -top-1 h-4 w-0.5 bg-foreground" style={{ left: position(close) }} />}
      </div>
      <p aria-hidden="true" className="mt-2 text-xs text-muted-foreground">Blue band · model range <span className="mx-2">|</span> Blue line · base estimate{close !== undefined && <><span className="mx-2">|</span> Dark line · market close</>}</p>
      <p className="mt-3 text-sm font-medium">{relation ? `The historical close was ${relation} the modeled range.` : "The closing price is unavailable for comparison."}</p>
      <p className="mt-1 text-sm text-muted-foreground">{relation === "below" ? "The scenario suggests a valuation cushion if the cash-flow assumptions hold." :
        relation === "above" ? "The historical price would need stronger assumptions to fit this model." :
        relation === "inside" ? "Small changes in assumptions can change how the price looks." : "Check the range against a verified closing price when one is available."} Slower cash-flow growth or a higher required return lowers the estimate.</p>
    </section>
  );
}

export function IntrinsicValuation({ report, error, overrides, priceDate, query, issuer, periodStart, periodEnd, peerId, peerUrl, riskUrl }: {
  report?: DcfReport;
  error?: string;
  overrides: DcfOverrides;
  priceDate?: string;
  query: string;
  issuer: string;
  periodStart: string;
  periodEnd: string;
  peerId?: string;
  peerUrl: string;
  riskUrl: string;
}) {
  const scenario = report?.scenario;
  const cost = report && [
    ["CAPM cost of equity", report.cost_of_equity],
    ["After-tax cost of debt", report.after_tax_cost_of_debt],
    ["WACC", report.wacc],
  ] as const;
  return (
    <section className="mt-6 space-y-5" aria-labelledby="dcf-heading">
      <header>
        <h3 id="dcf-heading" className="text-xl font-semibold">Discounted cash flow</h3>
        <p className="mt-1 text-sm text-muted-foreground">
          Financials through {periodEnd}{report?.price_date && ` · historical NSE close ${report.price_date}`}
        </p>
      </header>
      {scenario && <DcfSummary scenario={scenario} closing={report?.inputs.find((row) => row.label === "Closing price")?.value} closingDate={report?.price_date} />}
      <form method="get" className="rounded-lg border border-border p-4">
        <input type="hidden" name="q" value={query} />
        <input type="hidden" name="issuer" value={issuer} />
        <input type="hidden" name="quarter" value={periodEnd} />
        <input type="hidden" name="start" value={periodStart} />
        <input type="hidden" name="view" value="dcf" />
        {peerId && <input type="hidden" name="peer" value={peerId} />}
        <fieldset>
          <legend className="font-semibold">Scenario assumptions</legend>
          <p className="mt-1 text-sm text-muted-foreground">Starting values are illustrative. Beta and the market-rate inputs are editable assumptions. The closing price must be at least 30 days old.</p>
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {dcfFields.map(({ key, label, initial, min, max }) => (
              <label key={key} className="text-xs font-medium">
                {label}
                <input type="number" name={key} min={min} max={max} step="0.0001" required
                  defaultValue={report?.assumptions[key] ?? overrides[key] ?? initial}
                  className="mt-1 block w-full rounded-md border border-border bg-background px-2 py-2 text-sm" />
              </label>
            ))}
            <label className="text-xs font-medium">Historical price date
              <input type="date" name="price_date" max={report?.latest_eligible_date}
                defaultValue={priceDate ?? report?.price_date ?? report?.latest_eligible_date}
                className="mt-1 block w-full rounded-md border border-border bg-background px-2 py-2 text-sm" />
            </label>
          </div>
        </fieldset>
        <button className="mt-4 rounded-md bg-primary px-4 py-2 text-sm font-semibold text-white">Recalculate</button>
      </form>
      {(error || report?.gap) && (
        <p role="status" className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">{error ?? report?.gap}</p>
      )}
      {cost && (
        <section aria-labelledby="discount-heading" className="rounded-lg border border-border p-4">
          <h4 id="discount-heading" className="font-semibold">Discount rate</h4>
          <dl className="mt-2 grid gap-3 text-sm sm:grid-cols-3">
            {cost.map(([label, value]) => <div key={label}><dt className="text-muted-foreground">{label}</dt><dd className="font-semibold tabular-nums">{value === null ? "—" : `${value}%`}</dd></div>)}
          </dl>
          <p className="mt-3 text-xs text-muted-foreground">CAPM adds the risk-free rate to beta times the equity risk premium. WACC weights CAPM and after-tax borrowing cost by implied market equity and reported borrowings.</p>
        </section>
      )}
      {scenario && (
        <>
          <section aria-labelledby="forecast-heading">
            <h4 id="forecast-heading" className="font-semibold">Five-year cash flow forecast</h4>
            <div className="mt-2 overflow-x-auto rounded-lg border border-border">
              <table className="w-full text-left text-sm">
                <thead className="bg-muted"><tr><th scope="col" className="p-3">Year</th><th scope="col" className="p-3">Cash flow proxy</th><th scope="col" className="p-3">Present value</th></tr></thead>
                <tbody>
                  {scenario.forecast.map(row => <tr key={row.year} className="border-t border-border"><th scope="row" className="p-3 font-medium">{row.year}</th><td className="p-3 tabular-nums">{crore(row.cash_flow)}</td><td className="p-3 tabular-nums">{crore(row.present_value)}</td></tr>)}
                  <tr className="border-t border-border"><th scope="row" className="p-3 font-medium">Terminal value</th><td className="p-3 tabular-nums">{crore(scenario.terminal_value)}</td><td className="p-3 tabular-nums">{crore(scenario.terminal_present_value)}</td></tr>
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-sm text-muted-foreground">Enterprise value {crore(scenario.enterprise_value)} · Equity value {crore(scenario.equity_value)}</p>
            <p className="mt-1 text-xs text-muted-foreground">The terminal value divides year-six cash flow by WACC less terminal growth. Equity value adjusts for cash, borrowings and minority interests. The per-share estimate is floored at zero.</p>
          </section>
          <section aria-labelledby="sensitivity-heading">
            <h4 id="sensitivity-heading" className="font-semibold">Sensitivity per share</h4>
            <div className="mt-2 overflow-x-auto rounded-lg border border-border">
              <table className="w-full text-left text-sm">
                <thead className="bg-muted"><tr><th scope="col" className="p-3">WACC</th>{scenario.growth_columns.map(g => <th scope="col" key={g} className="p-3">{g}% terminal growth</th>)}</tr></thead>
                <tbody>{scenario.sensitivity.map((row, index) => <tr key={row.wacc} className="border-t border-border">
                  <th scope="row" className="p-3 font-medium">{row.wacc}%</th>
                  {row.values.map((value, column) => <td key={scenario.growth_columns[column]} className={`p-3 tabular-nums ${index === 1 && column === 1 ? "bg-primary/15 font-semibold" : value === null ? "" : Number(value) > Number(scenario.per_share) ? "bg-primary/5" : "bg-muted/60"}`}>{rupees(value)}</td>)}
                </tr>)}</tbody>
              </table>
            </div>
            <p className="mt-2 text-xs text-muted-foreground">A cell is unavailable when WACC is zero or below, or when terminal growth is at least as high as WACC.</p>
          </section>
        </>
      )}
      {!!report?.assessment.length && (
        <section className="rounded-lg border border-border p-4" aria-labelledby="assessment-heading">
          <h4 id="assessment-heading" className="font-semibold">Research assessment</h4>
          <dl className="mt-3 space-y-3 text-sm">
            {report.assessment.filter((item) => item.label !== "Valuation context").map(item => <div key={item.label}><dt className="font-semibold">{item.label}</dt><dd className="mt-1 text-muted-foreground">{item.text}</dd></div>)}
          </dl>
          <div className="mt-3 flex flex-wrap gap-3 text-sm font-medium text-primary">
            {!peerId && <Link href={peerUrl} prefetch={false} className="hover:underline">Select a peer</Link>}
            <Link href={riskUrl} prefetch={false} className="hover:underline">View historical market risk</Link>
          </div>
        </section>
      )}
      {!!report?.inputs.length && (
        <section aria-labelledby="dcf-inputs-heading">
          <h4 id="dcf-inputs-heading" className="font-semibold">Historical inputs and sources</h4>
          <dl className="mt-2 divide-y divide-border rounded-lg border border-border">
            {report.inputs.map(row => <div key={row.label} className="grid gap-2 p-3 text-sm sm:grid-cols-2"><dt>{row.label}</dt><dd><MetricValue row={row} /></dd></div>)}
          </dl>
        </section>
      )}
    </section>
  );
}
