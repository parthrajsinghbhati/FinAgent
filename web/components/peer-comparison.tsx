import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { CompanySearch, type Issuer } from "@/components/company-search";
import { SourceEvidence } from "@/components/source-evidence";
import {
  type PeerMetric, type PeerReport, type PeerValue, type PeriodRange,
  formatAmount, formatGrowth, formatPoints, gapLabel, metricLabel, periodLabel,
} from "@/lib/financial-history";

function CompanyValue({ value }: { value: PeerValue }) {
  return (
    <div className="space-y-1">
      <p className="whitespace-nowrap font-semibold tabular-nums">{formatAmount(value.value, value.scale ?? "")}</p>
      {value.source && (
        <p className="text-xs leading-relaxed text-muted-foreground">{value.source.scope} · {value.source.basis}</p>
      )}
      {value.gap_reason && <p className="text-xs text-amber-800">{gapLabel(value.gap_reason)}</p>}
      {(value.yoy_percent !== null || value.yoy_change_pp !== null) && (
        <p className="text-xs tabular-nums text-muted-foreground">
          YoY {value.yoy_change_pp !== null ? formatPoints(value.yoy_change_pp) : formatGrowth(value.yoy_percent)}
        </p>
      )}
      {!value.gap_reason && value.yoy_gap_reason && <p className="text-xs text-muted-foreground">YoY · {gapLabel(value.yoy_gap_reason)}</p>}
      {value.source?.source_mode === "live" && (
        <a href={value.source.official_url} target="_blank" rel="noreferrer" className="inline-flex items-center justify-end gap-1 text-xs font-medium text-primary hover:underline">
          Filing <ArrowUpRight size={12} />
        </a>
      )}
    </div>
  );
}

function PeerSources({ row, primaryName, peerName }: { row: PeerMetric; primaryName: string; peerName: string }) {
  return (
    <details className="text-sm">
      <summary className="cursor-pointer font-medium text-primary hover:underline">Calculation and sources</summary>
      <div className="mt-3 space-y-3 rounded-lg border border-border bg-card p-3">
        {row.spread !== null && (
          <div className="rounded-md bg-muted p-3 text-xs leading-relaxed">
            <p className="font-medium">Difference: {primaryName} − {peerName}</p>
            <p className="mt-1 break-all">Inputs: {row.primary.value} and {row.peer.value} ({row.spread_scale === "percentage_points" ? "percent" : row.spread_scale})</p>
            {row.growth_spread_pp !== null && (
              <p className="mt-1">YoY spread: ((primary current − primary prior year) ÷ primary prior year × 100) − ((peer current − peer prior year) ÷ peer prior year × 100). Rounded after subtraction.</p>
            )}
          </div>
        )}
        {row.spread_gap_reason && <p className="text-xs text-muted-foreground">{gapLabel(row.spread_gap_reason)}</p>}
        <div className="grid gap-2 sm:grid-cols-2">
          {[{ name: primaryName, value: row.primary }, { name: peerName, value: row.peer }].map(({ name, value }) => (
            <div className="space-y-2" key={name}>
              {value.source && <SourceEvidence title={name} fact={value.source} />}
              {!value.source && <p className="rounded-lg border border-border p-3 text-xs text-muted-foreground">{name} · {gapLabel(value.gap_reason)}</p>}
              {value.prior_year_source && <SourceEvidence title={`${name} — previous year`} fact={value.prior_year_source} />}
              {value.prior_reported && (
                <>
                  <p className="text-xs text-amber-800">The selected report's comparative differs from an earlier filing.</p>
                  <SourceEvidence title={`${name} — earlier reported value`} fact={value.prior_reported} />
                </>
              )}
            </div>
          ))}
        </div>
      </div>
    </details>
  );
}

export function PeerComparison({ primary, selectedPeriod, query, report, error, loading = false }: {
  primary: Issuer;
  selectedPeriod: PeriodRange;
  query: string;
  report?: PeerReport;
  error: boolean;
  loading?: boolean;
}) {
  const root = `/india?q=${encodeURIComponent(query)}&issuer=${encodeURIComponent(primary.id)}`;
  const baseUrl = `${root}&quarter=${selectedPeriod.period_end}&start=${selectedPeriod.period_start}&view=peer`;

  return (
    <section className="mt-6" aria-labelledby="peer-heading">
      <h3 id="peer-heading" className="text-xl font-semibold tracking-tight">Peer comparison</h3>
      <p className="mt-1 text-sm text-muted-foreground">
        Reporting period {selectedPeriod.period_start} – {selectedPeriod.period_end}
      </p>
      <CompanySearch
        key={report?.peer.issuer_id ?? primary.id}
        initialQuery={report?.peer.nse_symbol ?? ""}
        initialResults={[]}
        peerContext={{ baseUrl, primaryIssuerId: primary.id, industry: primary.industry }}
      />
      {error && <p role="alert" className="mt-4 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">Could not load this peer comparison. Choose a different company or retry.</p>}
      {loading && <p role="status" className="mt-4 text-sm text-muted-foreground">Loading verified filings for the selected peer.</p>}
      {!report && !error && !loading && <p className="mt-4 text-sm text-muted-foreground">Select a second company to compare its results with {primary.name}.</p>}
      {report && (
        <>
          <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-background p-4">
            <div>
              <p className="font-semibold">{report.peer.name}</p>
              <p className="mt-1 text-xs text-muted-foreground">
                NSE · {report.peer.nse_symbol}
                {report.peer.industry && ` · ${report.peer.industry}`}
                {report.peer.checked_at && ` · Checked ${new Date(report.peer.checked_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST`}
              </p>
            </div>
            <Link href={baseUrl} prefetch={false} className="text-sm font-medium text-primary hover:underline">Remove peer</Link>
          </div>
          {!report.peer.has_selected_period && (
            <p role="status" className="mt-4 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
              {report.peer.name} has no verified results for the exact selected reporting dates. This comparison remains on {periodLabel(selectedPeriod)}.
            </p>
          )}
          {report.peer.intake_message && (
            <p role="status" className="mt-3 text-sm text-muted-foreground">{report.peer.intake_message}</p>
          )}
          {!!report.earlier_common_periods.length && (
            <div className="mt-4">
              <p className="text-xs font-medium text-muted-foreground">Earlier common periods</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {report.earlier_common_periods.map((period) => (
                  <Link key={period.period_end} prefetch={false}
                    href={`${root}&quarter=${period.period_end}&start=${period.period_start}&view=peer&peer=${encodeURIComponent(report.peer.issuer_id)}`}
                    className="rounded-lg border border-border px-3 py-2 text-xs hover:bg-muted">
                    {periodLabel(period)}
                  </Link>
                ))}
              </div>
            </div>
          )}
          <div className="mt-5 overflow-x-auto rounded-xl border border-border">
            <table className="w-full min-w-[710px] border-collapse text-sm">
              <thead className="bg-background text-left text-xs font-medium text-muted-foreground">
                <tr>
                  <th scope="col" className="px-4 py-3">Metric</th>
                  <th scope="col" className="px-4 py-3 text-right">{report.primary.nse_symbol} · Value and YoY</th>
                  <th scope="col" className="px-4 py-3 text-right">{report.peer.nse_symbol} · Value and YoY</th>
                  <th scope="col" className="px-4 py-3 text-right">Difference</th>
                  <th scope="col" className="px-4 py-3 text-right">YoY spread</th>
                </tr>
              </thead>
              <tbody>
                {report.rows.map((row) => (
                  <PeerTableRow key={row.metric} row={row} primaryName={report.primary.nse_symbol} peerName={report.peer.nse_symbol} />
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-3 text-xs text-muted-foreground">
            Differences are calculated as {report.primary.nse_symbol} minus {report.peer.nse_symbol}. YoY values use each company&apos;s own compatible prior-year results for {periodLabel(report.prior_year_period)}.
          </p>
        </>
      )}
    </section>
  );
}

function PeerTableRow({ row, primaryName, peerName }: { row: PeerMetric; primaryName: string; peerName: string }) {
  return (
    <>
      <tr className="border-t border-border align-top">
        <th scope="row" className="px-4 py-4 text-left font-medium">{metricLabel(row.metric)}</th>
        <td className="px-4 py-4 text-right"><CompanyValue value={row.primary} /></td>
        <td className="px-4 py-4 text-right"><CompanyValue value={row.peer} /></td>
        <td className="px-4 py-4 text-right tabular-nums">
          <p className="whitespace-nowrap font-semibold">{row.spread_scale === "percentage_points" ? formatPoints(row.spread) : formatAmount(row.spread, row.spread_scale ?? "", true)}</p>
          {row.spread_gap_reason && <p className="mt-1 text-xs text-muted-foreground">{gapLabel(row.spread_gap_reason)}</p>}
        </td>
        <td className="px-4 py-4 text-right tabular-nums">
          <p className="whitespace-nowrap font-semibold">{formatPoints(row.growth_spread_pp)}</p>
          {!row.spread_gap_reason && row.growth_spread_gap_reason && <p className="mt-1 text-xs text-muted-foreground">{gapLabel(row.growth_spread_gap_reason)}</p>}
        </td>
      </tr>
      <tr><td colSpan={5} className="px-4 pb-3"><PeerSources row={row} primaryName={primaryName} peerName={peerName} /></td></tr>
    </>
  );
}
